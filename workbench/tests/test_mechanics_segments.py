"""Exercise the real envelope planner and native send boundaries without paid calls."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from workbench import mechanics_segments as plan, mechanics_native as transport, opencode_native as native
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests.evidence_service import EvidenceService
from workbench.tests.test_mechanics import TASK
from workbench.tests.test_mechanics_feedback import fact
from workbench.tests.test_mechanics_transport import task, source


def reply(prompt):
    i, text = json.loads(prompt.split("\n")[1])["lines"][0]
    first = fact("choose", "trigger", i, text[:6])
    second = fact("effect", "result", i, text[6:12], "choose")
    return json.dumps(dict(mechanisms=[dict(id="action",title="选择",facts=[first,second])],quantities=[]))


class Segments(TestCase):
    def setUp(self):
        self.source = source("".join(f"- ChooseOption {i} " + "本次结算"*1300 + "\n" for i in range(4)))
        self.parts = plan.split(self.source, 26000)
        self.assertGreater(len(self.parts), 1)

    def test_limits_and_coverage(self):
        self.assertEqual(plan.capacity({"limit":{"context":400000}}),262144)
        self.assertEqual(plan.capacity({"limit":{"context":400000,"input":55000}},{"contextWindow":60000}),40904)
        self.assertEqual(plan.capacity({"limit":{"context":400000}},{"maxInputTokens":42000}),37904)
        self.assertTrue(all(len(p.encode()) <= 26000 for p in self.parts))
        rows = [r for p in self.parts for r in json.loads(p.split("\n")[1])["lines"]]
        self.assertEqual(rows, [[i,s] for i,s in enumerate(self.source.document.text.splitlines(),1)])
        large = source(self.source.document.text*6)
        plan.validate(large,"","opencode")
        self.assertGreater(len(plan.prepare(task(large),262144)),1)
        with self.assertRaises(ProjectError):
            plan.validate(source("x"*262144),"","opencode")
        with self.assertRaises(NativeOutcome):
            plan.prepare(task(self.source), 8000)

    def test_no_missing_duplicate_or_foreign_segment(self):
        replies = list(map(reply, self.parts))
        result = self.source.project(TASK,plan.combine(self.parts,replies)["text"])
        for i, group in enumerate(result["mechanisms"],1):
            first, second = group["facts"]
            self.assertEqual(second["depends_on"], [first["id"]])
            self.assertEqual(first["sources"][0]["line"],i)
        with self.assertRaises(NativeOutcome):
            plan.combine(self.parts,replies[:-1])
        with self.assertRaises(NativeOutcome):
            plan.combine(self.parts[::-1],replies)
        replies[1] = replies[0]
        with self.assertRaises(NativeOutcome):
            self.source.project(TASK,plan.combine(self.parts,replies)["text"])

    def test_bad_reference_is_repairable_without_losing_other_segments(self):
        from workbench import mechanics_patch, mechanics_preview
        good = list(map(reply, self.parts))
        complete = json.loads(plan.combine(self.parts, good)["text"])
        replacement = complete["mechanisms"][-1]["facts"][-1]
        for defect in (dict(depends_on=["choose option"]), dict(quantity_id="cost value")):
            with self.subTest(defect=defect):
                last = json.loads(good[-1])
                last["mechanisms"][0]["facts"][1].update(defect)
                text = plan.combine(self.parts, [*good[:-1], json.dumps(last)])["text"]
                with self.assertRaises(NativeOutcome):
                    self.source.project(TASK, text)
                view = mechanics_preview.preview(self.source, text)
                self.assertEqual([i["number"] for i in view["verified"]], list(range(1,8)))
                self.assertEqual([i["number"] for i in view["excluded"]], [8])
                repair = mechanics_patch.diagnose(self.source, text)
                self.assertEqual(list(repair["issues"]), [replacement["id"]])
                delta = json.dumps(dict(facts=[replacement], quantities=[]))
                merged = mechanics_patch.merge(self.source, repair, delta)
                self.assertEqual(json.loads(merged), complete)
                self.assertEqual(self.source.project(TASK, merged)["record_count"], 8)

    def test_bad_reference_still_isolates_dependents(self):
        from workbench.mechanics_preview import preview
        replies = list(map(reply, self.parts))
        last = json.loads(replies[-1])
        last["mechanisms"][0]["facts"][0]["depends_on"] = ["wrong id"]
        text = plan.combine(self.parts, [*replies[:-1], json.dumps(last)])["text"]
        self.assertEqual([r["number"] for r in preview(self.source, text)["excluded"]], [7,8])

    def test_opencode_new_sessions_and_receipts_no_partial_publication(self):
        work = task(self.source)
        work.task["operation_id"] = "a"*32
        work.bound_model = {}
        work.before_send = MagicMock()
        work.mechanics_limit = 40000
        api = MagicMock()
        api.request.side_effect = lambda method, path, body: dict(id="prompt",sessionID=path.split("/")[3])
        with TemporaryDirectory() as directory, patch.object(native,"_ready_scope",return_value=None), \
                patch.object(native,"_messages",return_value=[]), \
                patch.object(native.opencode_research,"select_chatgpt",side_effect=["b","c","d"]), \
                patch.object(native,"_verified_result",side_effect=lambda w,r,*a:r), \
                patch.object(native,"_await_result",side_effect=[dict(text=reply(p)) for p in self.parts]):
            data = transport.opencode(work,Path(directory),api,"a",None,self.parts)
            self.assertEqual(work.before_send.call_count,len(self.parts))
            self.assertEqual(len(list(Path(directory).glob("*.ack.json"))),len(self.parts))
            self.assertEqual(self.source.project(TASK,data["text"])["record_count"],len(self.parts)*2)

    def test_segmented_retry_requires_verified_unsent_empty_session(self):
        from contextlib import nullcontext
        work = MagicMock()
        work.workflow = None
        work.mechanics = self.source
        work.task = dict(session_id="old", run=dict(generation=1, dispatch_state="not_sent"))
        api = MagicMock()
        with TemporaryDirectory() as tmp, patch.object(native, "_selected_skill",return_value=None), \
                patch.object(native.opencode_api,"resolve",return_value=(None,{})), \
                patch.object(native,"_server",return_value=nullcontext(api)), \
                patch.object(native,"_native_session",return_value="old"), \
                patch.object(native.opencode_research,"select_chatgpt",return_value="old"), \
                patch.object(native,"_ready_scope",return_value=None), \
                patch.object(plan,"capacity",return_value=40000), patch.object(plan,"prepare",return_value=self.parts), \
                patch.object(transport,"opencode",return_value="sent") as dispatch:
            api.request.return_value = []
            self.assertEqual(native.run_opencode(work,Path(tmp)), "sent")
            api.request.return_value = [{"id":"prior"}]
            with self.assertRaises(native.NativeOutcome):
                native.run_opencode(work, Path(tmp))
            api.request.return_value = []
            work.task["run"]["dispatch_state"] = "uncertain"
            with self.assertRaises(native.NativeOutcome):
                native.run_opencode(work, Path(tmp))
            dispatch.assert_called_once()

    def test_codex_stop_does_not_send_next_segment(self):
        work = task(self.source)
        work.task["operation_id"] = "a"*32
        work.transition = MagicMock()
        calls = []
        def invoke(part,_):
            calls.append(part.artifact_key)
            part.transition("session_ready",session_id="one")
            work.stop.set()
            return dict(text=reply(part.model_prompt),thread_id="one")
        with self.assertRaises(NativeOutcome):
            transport.codex(work,None,self.parts,invoke)
        self.assertEqual(len(calls),1)


class SegmentService(EvidenceService, TestCase):
    def respond(self, work, directory):
        from workbench.tests.pillar_fixtures import insufficient
        work.transition("session_ready", session_id="ses_"+work.task["task_id"])
        if work.pillars:
            work.before_send(running=True)
            return {"text":json.dumps(insufficient())}
        parts = plan.prepare(work, 30000)
        replies = []
        for part in parts:
            work.before_send(running=True)
            self.sent.append(part)
            data = json.loads(reply(part))
            for item in data["mechanisms"][0]["facts"]:
                item["source_refs"][0]["source_id"] = work.mechanics.source_id
            replies.append(json.dumps(data))
        return plan.combine(parts,replies)

    def test_same_receipt_and_whole_validation_after_all_dispatches(self):
        self.save("".join(f"- ChooseOption {i} " + "本次结算"*900 + "\n" for i in range(4)))
        jobs = self.wait_for(lambda j: len(j)==3 and all(i["state"]=="completed" for i in j))
        self.assertGreater(len(self.sent),1)
        self.assertEqual(jobs[1]["dispatches"],1)
        self.assertEqual(self.report(jobs[1])["save_evidence"]["mechanics"]["verified_fact_count"],len(self.sent)*2)
