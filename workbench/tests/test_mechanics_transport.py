"""ADR-0047. Check the actual OpenCode text at the local adapter boundary, without a provider."""
from contextlib import nullcontext
import json
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import MagicMock, patch

from workbench import mechanics_patch, opencode_native as native
from workbench.mechanics import MECHANICS_ROLE, _INSTRUCTIONS, _example, playable_model
from workbench.native import NativeOutcome
from workbench.native_task import NativeTask
from workbench.paths import ProjectError
from workbench.tests.test_mechanics_patch import TEXT, fixture, source

LIMIT = 256 * 1024


def task(doc, context=None, executor="opencode"):
    return NativeTask(None, dict(role=MECHANICS_ROLE, executor=executor, session_id=None), "", Event(),
                      mechanics=doc, mechanics_feedback=context)


def dispatch(work):
    api = MagicMock()
    work.mechanics_model = {"limit":{"context":400000}}
    api.request.side_effect = NativeOutcome("paused", "synthetic_stop")
    with patch.object(native.opencode_api, "resolve", return_value=(None,{})), \
            patch.object(native, "_server", return_value=nullcontext(api)), \
            patch.object(native.opencode_research, "select_chatgpt", return_value="fixture"), \
            patch.object(native, "_ready_scope"), patch.object(work, "transition"), \
            patch.object(native, "_messages", return_value=[]), patch.object(work, "before_send"), \
            patch.object(native.opencode_receipts, "prepare") as prepare:
        try:
            native.run_opencode(work, Path("fixture"))
        except NativeOutcome as stop:
            if stop.diagnostic != "synthetic_stop":
                api.request.assert_not_called()
                prepare.assert_not_called()
                work.before_send.assert_not_called()
                raise
        api.request.assert_called_once()
        method, path, payload = api.request.call_args.args
        assert method == "POST" and path == "/api/session/fixture/prompt"
        assert prepare.call_args.args[1] == payload["text"]
        return payload["text"]


class TransportBudget(TestCase):
    def check_payload(self, work):
        text = dispatch(work)
        self.assertTrue(text.endswith(json.dumps(work.output_schema, ensure_ascii=False)))
        self.assertLessEqual(len(text.encode()), LIMIT)
        return text

    def test_short_list_reserves_schema_before_adding_indexes(self):
        lines = [f"- run {n}, if x=4 move north." for n in range(1178)]
        text = self.check_payload(task(source("\n".join(lines)+"\n")))
        self.assertEqual([r[1] for r in json.loads(text.split("\n")[1])["lines"]], lines)

    def test_complete_correction_preserves_source_and_candidate_ahead_of_index(self):
        doc = source(TEXT+"\n"+"y"*119000)
        context = dict(errors=["x"], candidate="Y"*1500)
        text = self.check_payload(task(doc,context))
        self.assertIn(context["candidate"], text)
        self.assertIn("y"*119000, text)

    def test_patch_keeps_the_full_target_and_uses_the_patch_schema(self):
        doc = source(TEXT+"\n"+"y"*118000)
        raw = fixture()
        draw = raw["mechanisms"][0]["facts"][1]
        draw.update(depends_on=["draw"],detail="Q"*10000)
        plan = mechanics_patch.diagnose(doc,json.dumps(raw))
        work = task(doc,dict(errors=["cycle"],patch=plan))
        self.assertEqual(work.output_schema,mechanics_patch.SCHEMA)
        text = self.check_payload(work)
        self.assertIn(draw["detail"], text)
        self.assertIn("每回合", text)

    def test_missing_index_forbids_shorthand_even_for_guessable_keys(self):
        from workbench.mechanics_fragments import fragments, restrict
        doc = source("test\n"*7000)
        work = task(doc)
        prompt = work.model_prompt
        self.assertNotIn("Optional fragments", prompt)
        self.assertNotIn("fragments", json.loads(prompt.split("\n")[1]))
        self.assertNotIn('"ref"', json.dumps(work.output_schema))
        key = next(fragments(doc, [(1,"test")]))[1]
        raw = json.dumps(dict(facts=[dict(source_refs=[dict(line=1,ref=key)])]))
        self.assertNotIn(key, restrict(prompt, raw))
        self.assertIn('"ref"', json.dumps(task(source("test")).output_schema))

    def test_reconnect_requires_the_issued_index_and_matching_receipt(self):
        from hashlib import sha256
        from workbench.mechanics_fragments import recover_result
        from workbench.opencode_receipts import Pending
        prompt = task(source("line")).model_prompt
        receipt = Pending(sha256(prompt.encode()).hexdigest())
        key = json.loads(prompt.split("\n")[1])["fragments"][0][1]
        text = json.dumps(dict(facts=[dict(source_refs=[dict(line=1,ref=key)])]))
        result = dict(text=text,messages=[dict(type="user",content=[dict(type="text",text=prompt)])])
        self.assertEqual(recover_result(result, receipt)["text"], text)
        self.assertNotIn(key,recover_result(result,Pending("other"))["text"])
        self.assertNotIn(key,recover_result(dict(text=text),receipt)["text"])
        self.assertEqual(recover_result(dict(text="{}"),receipt)["text"],"{}")

    def test_narrow_patch_accepts_only_this_turns_line_key_and_part(self):
        from hashlib import sha256
        from workbench.mechanics_fragments import fragments, recover_result, restrict
        from workbench.opencode_receipts import Pending
        from workbench.tests.test_mechanics import TASK
        from workbench.tests.test_mechanics_feedback import fact

        doc = source("Choose reward; earn coins.\nHidden outcome.\n" + "x"*110000)
        raw = dict(mechanisms=[dict(id="reward", title="Reward", facts=[
            fact("choose", "trigger", 1, "Choose"), fact("effect", "result", 1, "missing")])], quantities=[])
        plan = mechanics_patch.diagnose(doc, json.dumps(raw))
        work = task(doc, dict(errors=["bad source"], patch=plan))
        work.mechanics_limit = 32000
        prompt = work.model_prompt
        sent, = json.loads(prompt.split("\n")[1])["fragments"]
        line, key, parts = sent
        self.assertEqual((line, len(parts)), (1, 2))
        other = next(fragments(doc, [(2, "Hidden outcome.")]))[1]
        self.assertNotIn(other, prompt)
        receipt = Pending(sha256(prompt.encode()).hexdigest())
        for ref, valid in [(dict(line=2, ref=other), False), (dict(line=1, ref=other), False),
                           (dict(line=2, ref=key), False), (dict(line=1, ref=key, part=3), False),
                           (dict(line=1, ref=key, part=2), True)]:
            with self.subTest(ref=ref):
                fix = dict(raw["mechanisms"][0]["facts"][1], source_refs=[ref])
                text = json.dumps(dict(facts=[fix], quantities=[]))
                filtered = restrict(prompt, text)
                replay = recover_result(dict(text=text, messages=[dict(type="user", text=prompt)]), receipt)
                self.assertEqual(filtered, replay["text"])
                merged = mechanics_patch.merge(doc, plan, filtered)
                if valid:
                    self.assertEqual(text, filtered)
                    self.assertEqual(doc.project(TASK, merged)["record_count"], 2)
                else:
                    self.assertNotIn(ref["ref"], filtered)
                    with self.assertRaises(NativeOutcome):
                        doc.project(TASK, merged)
                    self.assertEqual(list(mechanics_patch.diagnose(doc, merged)["issues"]), ["effect"])

    def test_any_extra_text_is_checked_before_the_prompt_intent(self):
        work = task(source("a"))
        work.replacement_memory = {"data": "测"*90000}
        with self.assertRaises(NativeOutcome) as failure:
            dispatch(work)
        self.assertEqual(failure.exception.diagnostic, "mechanics_input_too_large")

    def test_exact_boundary_and_codex_separate_schema(self):
        work = task(source("x"))
        data = dict(example=_example(),selection=work.mechanics.metadata,focus=None,
                    input_scope={"kind":"complete_gdd"},lines=[[1,""]])
        base = _INSTRUCTIONS+playable_model.PROMPT+"\n"+json.dumps(data,ensure_ascii=False,separators=(",",":"))
        suffix = dispatch(work)[len(work.model_prompt):]
        length = LIMIT-len((base+suffix).encode())
        # The reserved indexed schema shrinks when only literal quotes fit.
        boundary = self.check_payload(task(source("x"*length)))
        self.assertLess(len(boundary.encode()), LIMIT)
        self.assertNotIn('"ref"', boundary.split("response schema.")[-1])
        with self.assertRaisesRegex(ProjectError,"256 KiB"):
            _ = task(source("x"*(length+1))).model_prompt
        codex = task(source("x"*(LIMIT-len(base.encode()))),executor="codex")
        self.assertEqual(len(codex.model_prompt.encode()), LIMIT)
