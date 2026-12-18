"""Exact recorded decisions across interview consumers (ADR-0048)."""

import unittest
from unittest.mock import patch

from workbench import grill_dialogue
from workbench.tests import test_guided_grill, dialogue_fixture


class DecisionTests(unittest.TestCase):
    def test_reference_is_frozen_in_answer_receipt_and_adopted_body(self):
        respond = dialogue_fixture.response
        choices = ["先尝试一次", "先播放演示"]
        for reply, preferred, selected in [("按你推荐的方案来", 1, 1), ("按你推荐的方案来", 2, 2),
                                           ("选第二项", 1, 2), ("我选第 1 个。", 2, 1)]:
            with self.subTest(reply=reply, preferred=preferred):
                case = test_guided_grill.GuidedGrill()
                self.addCleanup(case.doCleanups)
                case.setUp()
                task = case.release("decision")["task_id"]
                with patch.object(dialogue_fixture, "response", side_effect=lambda work: respond(
                        work, question="如何教玩家操作？", answers=choices, recommended=preferred)):
                    start = case.ask(case.begin(task))
                question = start["asked"][0]["id"]
                saved = case.act(start, "answer", question_id=question, answer=reply)
                recorded = case.view(task)["asked"][0]
                self.assertEqual(recorded, saved["asked"][0])
                self.assertEqual(recorded["answer"], reply)
                self.assertEqual(recorded["selection"]["index"], selected)
                self.assertEqual(grill_dialogue.answer_record(recorded)["selection"]["text"], choices[selected-1])
                result = case.act(saved, "adopt", question_id=question, version_id=saved["source"]["id"])
                body = case.original(result["adoption"]["revision"])["markdown"]
                self.assertIn(recorded["answer_preview"], body)
                self.assertIn(reply, body)
                self.assertIn(choices[selected-1], body)
                self.assertNotIn(choices[2-selected], body)

    def test_do_not_infer_unconfirmed_options(self):
        from workbench.interview_decision import capture
        item = dict(answer_options=dict(answers=["演示", "尝试"], recommended=1), suggested_answer="演示")
        for answer in ("不接受建议", "按你推荐的方案来，但改成三次", "第二项吗？", "选第三项", "选1或2", "好", "1"):
            recorded = capture(item, answer)
            self.assertNotIn("selection", recorded)
            self.assertEqual(grill_dialogue.adoption_text(recorded), answer)
        self.assertNotIn("selection", capture({}, "选第二项"))
        item["answer_options"]["answers"][0] = "选第二项"
        self.assertEqual(capture(item, "选第二项")["selection"]["index"], 1)
