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


    def test_changed_question_rejects_stale_and_mismatched_cards_without_consuming_the_draft(self):
        from unittest.mock import Mock
        from workbench import conversation_state
        from workbench.paths import ProjectError
        from workbench.tests.test_conversation_state import draft, view

        case = test_guided_grill.GuidedGrill()
        self.addCleanup(case.doCleanups)
        case.setUp()
        task = case.release("changed-card")["task_id"]
        state = case.ask(case.begin(task))
        q = state["asked"][0]
        point = q["id"]
        item = draft("选第二项", [], "child", task, point)
        handler = Mock()
        handler.server.project_index.return_value = case.index

        def load(**fields):
            handler._json_object.return_value = dict(case.scope(case.harbor), thread_id="", root_id="root", **fields)
            return conversation_state.request(handler)

        card = dict(point=point, sequence=7, title="Which action?", answers=["Turn", "Wait"], preferred=1)
        guard = dict(thread_id="", revision=1, child=task, checkpoint=point)
        feedback = dict(sequence=7, kind="update", text="Which action?｜【建议】Turn｜Wait", point=point)

        def submit(snapshot):
            return case.act(state, "answer", answer=item["text"], operation_id="bind-card", question_id=point,
                            question_view=snapshot, view_guard=guard)

        with patch("workbench.operation_access.participation") as access, \
                patch("workbench.project_chat_context._has_references", return_value=True), \
                patch("workbench.child_bridge.last_feedback", return_value=feedback):
            access.return_value.subject = "creator"
            load(revision=0, view=view(selected=task, panel="child", drafts=[item]))
            for stale in (dict(sequence=6), dict(point="other"), dict(preferred=2), dict(preferred=True),
                          dict(title="Other"), dict(answers=["Wait", "Turn"])):
                with self.assertRaisesRegex(ProjectError, "displayed question"):
                    submit(dict(card, **stale))
                self.assertEqual(case.view(task)["asked"], [q])
                self.assertEqual(load()["view"]["drafts"], [item])
            receipt = submit(card)
            question = receipt["asked"][0]
            self.assertEqual(question["selection"]["text"], "Wait")
            self.assertEqual(question["suggested_answer"], "Turn")
            self.assertEqual(question["decision"], card["title"])
            self.assertEqual(question["sources"], q["sources"])
            self.assertEqual(load()["view"]["drafts"], [])
            self.assertEqual(submit(card), receipt)
            with self.assertRaisesRegex(ProjectError, "already belongs"):
                submit(dict(card, sequence=8))
