"""ADR-0051. Verify UX prompt and final receipt continuity independently of native memory."""

import json
import unittest
from hashlib import sha256

from workbench import ux_progress as ux, question_groups as groups
from workbench.gds_registry import GDSRegistry
from workbench.gds_workflow import WorkflowRun, checkpoint
from workbench.tests.test_gds_execution import native_text


class UXHistoryTests(unittest.TestCase):
    task = dict(workspace_id="w", project_id="p", task_id="test", operation_id="op",
                base_revision=0, gds={"source_id": None})

    def run_for(self, saved):
        return WorkflowRun(*GDSRegistry().load("gds-ux"), ux.MODE, "UX", (), saved, 2)

    def turn(self, saved, reply, step, question):
        saved = dict(saved, pending_reply=reply)
        output = native_text("awaiting_answer", step, question=question)["text"]
        _, point, _ = self.run_for(saved).parse_result(dict(self.task, operation_id=sha256(question.encode()).hexdigest()), reply, output)
        return json.loads(json.dumps(point, sort_keys=True))

    def trace(self, first):
        point = checkpoint("test", "start", "actions", "How to play?")
        for reply, step, question in [
            (first, "actions", "Outside target?"), ("Cancel", "hierarchy", "Which info?"),
            ("Energy", "hierarchy", "Show charges?"), ("Digits", "states", "Success?"),
            ("Bright", "states", "Failure?"), ("Dim", "states", "Idle?"), ("Normal", "feedback", "Sound?"),
        ]:
            point = self.turn(point, reply, step, question)
        self.assertEqual(len(point["creative_context"]), 6)
        point["pending_reply"] = "Silent"
        run = self.run_for(point)
        self.assertIn(first, run.prompt(self.task, "Silent"))
        _, data, _ = run.parse_result(self.task, "Silent", native_text("completed", "feedback", artifacts=run.filenames)["text"])
        return data["ux_decisions"]

    def test_full_trace_distinguishes_different_actions_after_seven_turns(self):
        a, b = self.trace("Drag to play"), self.trace("Click to play")
        self.assertNotEqual(a["actions"], b["actions"])
        self.assertEqual([a[k] for k in ux.STEPS[1:]], [b[k] for k in ux.STEPS[1:]])

    def test_early_draft_and_deferral_preserve_known_detail_only(self):
        first = checkpoint("test", "start", "actions", "How?")
        first["discussion_context"] = {"kind": "update", "text": "How to cast?｜Drag｜Click"}
        point = self.turn(first, "Drag", "actions", "Outside target?")
        draft = dict(point, pending_reply=groups.command(ux.MODE))
        receipt = ux.receipt(draft)
        self.assertTrue(receipt["actions"])
        self.assertIsNone(receipt["hierarchy"])
        self.assertEqual(ux.receipt(draft), receipt)
        self.assertEqual(point["ux_history"]["actions"], [{"question": "How to cast?", "answer": "Drag"}])
        for answer in [groups.NEXT, "Not sure"]:
            moved = self.turn(point, answer, "hierarchy", groups.DEFER + "Which info?")
            self.assertEqual(moved["ux_history"], point["ux_history"])
            self.assertIsNone(moved["ux_answers"]["actions"])
            self.assertEqual(ux.receipt(dict(moved, pending_reply=groups.command(ux.MODE))), receipt)
        clarified = self.turn(point, "continue", "actions", "Cancel on release?")
        self.assertEqual(clarified["ux_history"], point["ux_history"])

    def test_legacy_decisions_remain_verifiable(self):
        saved = checkpoint("test", "old", "hierarchy", "Which info?")
        saved.update(ux_answers={"actions": "Drag"}, pending_reply=groups.command(ux.MODE))
        self.assertEqual(ux.receipt(saved)["actions"], sha256(b"Drag").hexdigest())
