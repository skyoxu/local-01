"""ADR-0031/35/46. Focused interview, paired project and synthetic model responses."""
import json
from unittest import TestCase

from workbench import artifact_catalog, delivery_preflight, interviews, save_evidence
from workbench.paths import ProjectError
from workbench.tests import test_delivery_repair as fixture


def adapter(original, prompts):
    def reply(work, *args):
        if work.interview:
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            prompts.append(work.model_prompt)
            question, = work.interview["candidates"]
            options = ["盐币足够时才允许翻牌。", "允许本次赊欠盐币。"] if work.interview["round"] == 1 else [
                "盐币不足时显示所缺数量。", "允许返回码头。"]
            from workbench.tests.dialogue_fixture import response
            return response(work, answers=options, finish=work.interview["round"] == 3,
                            question="何时扣盐币？" if work.interview["round"] == 1 else "盐币不足时怎么办？")
        if "Apply the supplied creator decisions" in work.model_prompt:
            prompts.append(work.model_prompt)
        return original(work, *args)
    return reply


class FocusTests(TestCase):
    def setUp(self):
        fixture.RepairTests.setUp(self)
        self.prompts = []
        service = self.server.execution
        service.adapters["opencode"] = adapter(service.adapters["opencode"], self.prompts)
        with self.server.project_index().project_observation("Harbor", self.root["project_id"]) as (db, _, _, key):
            rows = save_evidence.rows(db, (self.server.workspace.id, key))
        result = next(j["result_id"] for j in rows if j["kind"] == "mechanics")
        self.focus = dict(version_id=self.root["version_id"], sha256=self.root["sha256"], result_id=result,
                          group="flip", fact="overflow", kind="exception", line=12)

    def read(self, **changes):
        return self.post(interviews.ROUTE, stage_task="mechanic", focus=dict(self.focus, **changes))

    def act(self, s, action, **fields):
        return self.post(interviews.ROUTE, stage_task="mechanic", focus=self.focus, action=action,
                         operation_id=action+str(s["version"]), interview_id=s["id"], revision=s["project_revision"],
                         version=s["version"], **fields)

    def ask(self, s):
        self.post(interviews.NEXT_ROUTE, operation_id="ask"+str(s["version"]), interview_id=s["id"],
                  base_revision=s["project_revision"], version=s["version"])
        fixture.until(lambda: not self.server.execution.running)
        record = self.read()
        self.assertIsNone(record["in_flight"])
        return record, record["asked"][-1]

    def test_single_option_and_early_finish_are_not_clearance(self):
        from workbench.tests.dialogue_fixture import response
        def reply(work, *_):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            self.prompts.append(work.model_prompt)
            return response(work, answers=["扣款后翻牌"], finish=bool(work.interview["decisions"]))
        self.server.execution.adapters["opencode"] = reply
        active = self.act(self.read(), "accept", version_id=self.root["version_id"])
        asked, first = self.ask(active)
        self.assertEqual(first["answer_options"], dict(answers=["扣款后翻牌"], recommended=1))
        answered = self.act(asked, "answer", question_id=first["id"], answer="只在支付后翻牌")
        done, _ = self.ask(answered)
        self.assertIn("只在支付后翻牌", self.prompts[1])
        self.assertEqual((done["status"], len(done["asked"])), ("completed", 1))
        self.assertEqual(self.read(), done)
        self.assertEqual(len(self.prompts), 2)
        self.assertNotIn("adoption", done)

    def test_scope_and_choices(self):
        for change in (dict(group="clue"), dict(fact="pay"), dict(line=14), dict(line=True),
                       dict(result_id="0"*64), dict(sha256="0"*64), dict(version_id="0"*64)):
            with self.assertRaises(ProjectError):
                self.read(**change)
        original = self.post(artifact_catalog.LIST_ROUTE)["artifacts"]
        offer = self.read()
        self.assertEqual(offer["offer"]["context"]["dependencies"][0]["id"], "pay")
        active = self.act(offer, "accept", version_id=self.root["version_id"])
        asked, first = self.ask(active)
        self.assertEqual(first["answer_options"]["recommended"], 1)
        self.assertIn("先支付盐币", self.prompts[0])
        self.assertNotIn("Collect a clue", self.prompts[0])
        self.assertEqual(self.read(fact="pay", kind="trigger")["status"], "offered")
        paused = self.act(asked, "pause")
        self.assertEqual(self.read()["status"], "paused")
        resumed = self.act(paused, "resume")
        replied = self.act(resumed, "answer", question_id=first["id"], answer="先扣款再揭晓")
        second, follow = self.ask(replied)
        self.assertIn("先扣款再揭晓", self.prompts[1])
        final = self.act(second, "answer", question_id=follow["id"], answer="不够时提示差额")
        final, _ = self.ask(final)
        self.assertEqual(len(final["asked"]), 2)
        self.assertEqual(final["status"], "completed")
        self.assertIn("已明确", final["stop_reason"])
        with self.assertRaises(ProjectError):
            self.act(final, "adopt", question_id=follow["id"], version_id=self.root["version_id"])
        def preview(s, line=12, action="suggest"):
            return self.post(delivery_preflight.ROUTE, operation_id="preview", version_id=self.focus["version_id"],
                             sha256=self.focus["sha256"], line=line, action=action, budget=True,
                             issue="mechanic-interview:"+s["id"]+":"+str(s["version"]))
        with self.assertRaises(ProjectError):
            preview(replied)
        with self.assertRaises(ProjectError):
            preview(final, 14)
        self.assertEqual(preview(final)["phase"], "writing")
        fixture.until(lambda: not self.server.execution.running)
        self.assertTrue(preview(final, action="suggest_status")["replacement"])
        self.assertIn("先扣款再揭晓", self.prompts[3])
        self.assertIn("不够时提示差额", self.prompts[3])
        self.assertEqual(self.post(artifact_catalog.LIST_ROUTE)["artifacts"], original)

    def test_shorthand_refers_to_the_recommendation_in_both_model_inputs(self):
        # ADR-0048. The second option is recommended. The raw reply must not be rewritten.
        from workbench.tests.dialogue_fixture import response
        original = self.server.execution.adapters["opencode"]
        options = ["Allow one credit", "Cancel and show the missing amount"]

        def reply(work, *args):
            if not work.interview:
                return original(work, *args)
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            self.prompts.append(work.model_prompt)
            return response(work, question="What if there is too little salt?", answers=options,
                            recommended=2, finish=bool(work.interview["decisions"]))

        self.server.execution.adapters["opencode"] = reply
        active = self.act(self.read(), "accept", version_id=self.root["version_id"])
        asked, question = self.ask(active)
        answered = self.act(asked, "answer", question_id=question["id"], answer="同意建议")
        done, _ = self.ask(answered)
        self.assertEqual(done["asked"][0]["answer"], "同意建议")
        self.post(delivery_preflight.ROUTE, operation_id="shorthand-preview", version_id=self.focus["version_id"],
                  sha256=self.focus["sha256"], line=12, action="suggest", budget=True,
                  issue="mechanic-interview:"+done["id"]+":"+str(done["version"]))
        fixture.until(lambda: not self.server.execution.running)
        self.assertEqual(len(self.prompts), 3)
        history = json.loads(self.prompts[1].rsplit("\n", 1)[1])[0]["prior_decisions"]
        preview = json.loads(self.prompts[2].rsplit("\n", 1)[1])["issue"]["decisions"]
        for record in (history[0], preview[0]):
            self.assertEqual(record["answer"], "同意建议")
            self.assertEqual(record["suggested_answer"], options[1])
            self.assertEqual(record["answer_options"], dict(answers=options, recommended=2))
