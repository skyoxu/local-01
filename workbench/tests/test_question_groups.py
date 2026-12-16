"""ADR-0042. Real parser, controlled model responses and no synthetic creator votes."""

import unittest

from workbench import question_groups as groups, ux_progress
from workbench.gds_registry import GDSRegistry
from workbench.gds_workflow import WorkflowRun, checkpoint
from workbench.tests.test_gds_execution import native_text
from workbench.tests.test_guide_brief import envelope, DATA


class GroupTests(unittest.TestCase):
    def run_for(self, mode, saved):
        name = {"guided": "gds-create-game-brief", "guided-ux": "gds-ux", "interactive": "gds-gdd"}[mode]
        return WorkflowRun(GDSRegistry.require(name), {}, mode, "draft", (), saved, 2)

    def test_rotate_without_votes_and_offer_review_at_two_remaining(self):
        blank = dict.fromkeys(DATA, "")
        point = checkpoint("t", "start", "players", "Who?", metadata={"brief": blank})
        for i, step in enumerate(("loop", "scope")):
            point["pending_reply"] = groups.NEXT
            run = self.run_for("guided", point)
            task = dict(task_id="t", operation_id=str(i))
            state, point, files = run.parse_result(task, groups.NEXT, envelope("players", blank, "Same?"))
            self.assertEqual((state, point["step"], files), ("awaiting_answer", step, ()))
            self.assertEqual(point["id"], checkpoint("t", str(i), step)["id"])
            self.assertEqual(point["brief"], blank)
            self.assertEqual(groups.plan("guided", point)["remaining"], 3-i)
        point["pending_reply"] = groups.command("guided")
        run = self.run_for("guided", point)
        status, preview, files = run.parse_result(task, point["pending_reply"], envelope("brief-review", DATA))
        self.assertTrue(preview["review_preview"])
        self.assertEqual((status, files), ("awaiting_answer", ()))

    def test_options_belong_to_displayed_step_and_do_not_authorize_choices(self):
        blank = dict.fromkeys(DATA, "")
        saved = checkpoint("t", "first", "players", "Who?", metadata={"brief": blank, "pending_reply": groups.NEXT})
        run = self.run_for("guided", saved)
        self.assertIn("answer_options", run.schema(groups.NEXT)["required"])
        options = [dict(step="players", answers=["Adults", "Teens"], recommended=1),
                   dict(step="loop", answers=["Rotate", "Push", "Pull"], recommended=3)]
        def parse(items):
            return run.parse_result(dict(task_id="t", operation_id="move"), groups.NEXT,
                envelope("players", blank, "Who?", answer_options=items))[1]
        current = parse(options)
        self.assertEqual(current["step"], "loop")
        self.assertEqual(current["answer_options"], dict(answers=["Rotate","Push","Pull"], recommended=3))
        self.assertFalse(current["choices"])
        for invalid in ([options[0]], options * 2, [dict(options[1], recommended=0)],
                        [dict(options[1], answers=["A", " a "], recommended=1)], None):
            self.assertNotIn("answer_options", parse(invalid))

    def test_uncertain_free_text_rotates_without_recording_a_decision(self):
        for mode, current, following in [("guided", "players", "loop"), ("guided-ux", "actions", "hierarchy"),
                                         ("interactive", "pillars", "core-loop")]:
            saved = checkpoint("t", "prev", current, "Which?")
            saved.update(pending_reply="I am not sure", working_mode="facilitative", reviewed_steps=[])
            question = groups.DEFER + "Next decision?"
            if mode == "guided":
                saved["brief"] = dict.fromkeys(DATA, "")
                output = envelope(following, dict(saved["brief"], players="I am not sure"), question)
            else:
                output = native_text("awaiting_answer", following, question=question)["text"]
            run = self.run_for(mode, saved)
            _, new, _ = run.parse_result(dict(task_id="t", operation_id="now"), saved["pending_reply"], output)
            self.assertEqual(new["deferred_from"], saved["id"])
            self.assertEqual(new["step"], following)
            self.assertNotIn(groups.DEFER, new["question"])
            if mode == "guided":
                self.assertEqual(new["brief"], saved["brief"])
            elif mode == "guided-ux":
                self.assertIsNone(new["ux_answers"]["actions"])
            else:
                self.assertIn("pillars", new["deferred_groups"])

    def test_partial_material_can_be_sufficient_and_blocked_is_an_optional_question(self):
        run = self.run_for("guided", checkpoint("t", "start", "players"))
        state, point, _ = run.parse_result(dict(task_id="t",operation_id="first"), "draft",
            envelope("loop", dict.fromkeys(DATA, ""), "可以起草：Try a variation?", state="blocked"))
        self.assertEqual((state, point["question"]), ("awaiting_answer", "Try a variation?"))
        self.assertTrue(groups.plan("guided", point)["sufficient"])

    def test_ux_sufficiency_survives_descriptive_label_and_late_groups_rotate(self):
        task = dict(task_id="t", operation_id="first")
        start = checkpoint("t", "start", "actions")
        run = self.run_for("guided-ux", start)
        _, ready, _ = run.parse_result(task, "start", native_text("awaiting_answer", "actions",
            question="可以起草：What would you change?")["text"])
        self.assertTrue(groups.plan("guided-ux", ready)["sufficient"])
        self.assertNotIn("可以起草：", ready["question"])
        self.assertIn("核心操作", ready["question"])
        point = checkpoint("t", "last", "feedback", "Final question?",
                           metadata={"ux_answers": dict.fromkeys(ux_progress.STEPS[:3]), "asked_groups": list(ux_progress.STEPS[:3])})
        prompts = set()
        for index in range(3):
            point["pending_reply"] = groups.NEXT
            run = self.run_for("guided-ux", point)
            _, point, _ = run.parse_result(dict(task, operation_id=str(index)), groups.NEXT,
                native_text("awaiting_answer", "feedback", question="Same?")["text"])
            prompts.add(point["question"])
            self.assertEqual(groups.plan("guided-ux", point)["remaining"], 1)
        self.assertEqual(len(prompts), 3)

    def test_deferring_last_group_never_auto_publishes(self):
        for mode, stage in [("interactive", "genre"), ("guided-ux", "feedback")]:
            point = checkpoint("t", "start", stage, "Question?")
            point.update(working_mode="facilitative", reviewed_steps=list(groups.GROUPS["interactive"][:-1]),
                         pending_reply=groups.NEXT)
            self.assertIsNone(self.run_for(mode, point).completion_step(groups.NEXT))

    def test_explicit_drafting_does_not_invent_decisions(self):
        for mode, stage, final in [("interactive", "pillars", "finalize"), ("guided-ux", "actions", "actions")]:
            point = checkpoint("t", "start", stage, "Question?")
            if mode == "interactive":
                point.update(working_mode="facilitative", reviewed_steps=[])
            run = self.run_for(mode, point)
            self.assertIsNone(run.completion_step("ordinary chat"))
            point["pending_reply"] = groups.command(mode)
            self.assertEqual(run.completion_step(point["pending_reply"]), final)
            output = native_text("completed", final, artifacts=run.filenames)["text"]
            status, result, files = run.parse_result(dict(task_id="t", operation_id="draft", base_revision=0,
                                                          workspace_id="w", project_id="p", gds={"source_id": None}),
                                                     point["pending_reply"], output)
            self.assertEqual(status, "completed")
            self.assertTrue(files)
            if mode == "interactive":
                self.assertEqual(result["deferred_groups"], list(groups.GROUPS[mode]))
            else:
                self.assertEqual(result["ux_decisions"], dict.fromkeys(ux_progress.STEPS))
