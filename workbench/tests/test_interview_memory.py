"""Verify durable interview answers and distinct decision semantics (E04.2, ADR-0031)."""

from threading import Event
import time
from uuid import uuid4

from workbench.execution import PARENT_RESULT_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interview_meaning import add as add_meaning, same_meaning
from workbench.interviews import NEXT_ROUTE, request
from workbench.paths import ProjectError
from workbench.pillars import PILLAR_ROUTE
from workbench.projects import ProjectIndex
from workbench.tests.interview_fixtures import InterviewCase, design
from workbench.tests.pillar_fixtures import PILLAR, fixture_result


class InterviewMemoryTests(InterviewCase):
    def test_partial_second_round_and_semantic_rebind_keep_identity_and_quota(self):
        scope = self.setup_interview("Rebind", 19)
        first = self.run_next(scope)
        self.answer_batch(scope, first)
        self.fixture_limit = 4
        second = self.answer_batch(scope, self.run_next(scope))
        identity = second["interview"]["id"]
        self.assertEqual((second["interview"]["round"], second["interview"]["remaining"]), (2, 2))
        self.mutate(scope, "pause")
        self.index = ProjectIndex(self.index.workspace, self.index.workspace_id)
        self.mutate(scope, "resume")
        current = request(self.index, scope)
        self.assertEqual(current["interview"]["id"], identity)
        self.assertEqual(current["interview"]["counts"], [6, 4, 0])
        self.fixture_limit = None
        self.answer_batch(scope, self.run_next(scope))
        text = design(19).replace("# Inventory GDD", "# A renamed design").replace("Confirm reward 0", "Keep overflow 0")
        newer = self.replace_source(scope, text)
        self.assertFalse(request(self.index, scope)["current_source"])
        rebound = self.mutate(scope, "rebind", source_id=newer)["interview"]
        self.assertEqual(rebound["id"], identity)
        self.assertEqual(rebound["counts"], [6, 6, 0])
        third = self.run_next(scope)["interview"]
        self.assertEqual(third["round"], 3)
        self.assertIn("review-0", " ".join(question["subject"] for question in third["asked"][-6:]))
        self.assertEqual(len({question["id"] for question in third["asked"]}), 18)
        history = request(self.index, {**scope, "history_id": identity})
        self.assertEqual(history["interview"]["counts"], [6, 6, 6])
        self.assertEqual(history["interview"]["asked"][0]["sources"][0]["source_revision"], 1)
        self.assertEqual(history["interview"]["asked"][-1]["sources"][0]["source_revision"], 2)


    def test_cumulative_answers_survive_new_interviews_and_an_unrelated_title_edit(self):
        scope = self.setup_interview("Long", 108)
        for session in range(6):
            if session:
                self.new_interview(scope)
            for _ in range(3):
                self.answer_batch(scope, self.run_next(scope))
            self.run_next(scope, expected="completed")
        page = request(self.index, {**scope, "before": None})
        self.assertEqual(len(page["history"]), 6)
        histories = [request(self.index, {**scope, "history_id": entry["id"]})["interview"] for entry in page["history"]]
        accepted = [item for record in histories for item in record["asked"] if item["status"] == "answered"]
        self.assertEqual(len({item["candidate_id"] for item in accepted}), 108)
        self.replace_source(scope, design(108).replace("# Inventory GDD", "# Changed title only"))
        self.new_interview(scope)
        self.assertEqual(self.run_next(scope, expected="completed")["interview"]["counts"], [0, 0, 0])
        self.replace_source(scope, design(108).replace("Confirm reward 0", "Keep overflow 0"))
        self.new_interview(scope)
        changed = self.run_next(scope)
        self.assertEqual(len(changed["interview"]["asked"]), 1)
        self.assertNotEqual(changed["interview"]["asked"][0]["candidate_id"], accepted[-18]["candidate_id"])


    def test_attachment_change_invalidates_a_pending_question_until_rechecked(self):
        project = self.index.create("Attachment")["project"]
        scope = {"name": "Attachment", "project_id": project["id"]}
        draft = b"# Design\n\nRead [the current procedure](rules.txt).\n"
        self.index.submit_intake(scope["name"], scope["project_id"], IntakeSubmission(
            "draft", 0, IntakeContent.txt("draft.txt", draft),
        ))
        state = request(self.index, scope)
        source_id = state["sources"][0]["id"]
        request(self.index, {**scope, "action": "start", "topic": "G1", "source_id": source_id,
                             "operation_id": "start", "version": state["version"], "revision": state["revision"]})
        pending = self.run_next(scope)
        attachment = self.index.workspace / scope["name"] / "rules.txt"
        attachment.write_text("Confirmed procedure.", encoding="utf-8")
        with self.assertRaises(ProjectError) as caught:
            self.save_answer(scope, pending)
        self.assertEqual(caught.exception.code, "interview_source_changed")
        history = self.mutate(scope, "rebind", source_id=source_id)["interview"]
        self.assertEqual(history["asked"][0]["status"], "historical")
        self.assertEqual(history["counts"], [1, 0, 0])
        self.assertEqual(self.run_next(scope, expected="completed")["interview"]["unresolved"], [])


    def test_late_result_is_historical_after_pause_and_project_scope_does_not_leak(self):
        scope = self.setup_interview("Late", 1)
        other = self.setup_interview("Other", 1)
        self.fixture_release = Event()
        self.addCleanup(self.fixture_release.set)
        self.runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        self.assertTrue(self.fixture_started.wait(5))
        paused = self.mutate(scope, "pause")
        self.fixture_release.set()
        identity = paused["interview"]["id"]
        for _ in range(200):
            history = request(self.index, {**scope, "history_id": identity})
            if history["historical_results"]:
                break
            time.sleep(0.02)
        self.assertEqual(history["historical_results"][0]["status"], "historical")
        self.assertEqual(history["interview"]["counts"], [0, 0, 0])
        result = self.runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {
            **scope, "task_id": history["historical_results"][0]["task_id"],
        })
        self.assertFalse(result["history"][0]["current_revision"])
        with self.assertRaises(ProjectError) as caught:
            request(self.index, {**other, "history_id": identity})
        self.assertEqual(caught.exception.code, "unknown_interview")


    def test_same_citation_cannot_merge_distinct_mechanic_entities_or_typed_results(self):
        original = {"topic": "G3", "code": "mechanic_exception", "subject": "Reward checkout",
                    "sources": [{"excerpt": "Show the result after confirmation."}]}
        first = add_meaning(original.copy(), material={"mechanic": "buy", "kind": "result", "effect": "three coins"})
        second = add_meaning(original.copy(), material={"mechanic": "sell", "kind": "result", "effect": "three coins"})
        changed = add_meaning(original.copy(), material={"mechanic": "buy", "kind": "result", "effect": "four coins"})
        self.assertFalse(same_meaning(first, second))
        self.assertFalse(same_meaning(first, changed))
        self.assertFalse(same_meaning(first, add_meaning({**original, "subject": "Claim reward"})))


    def test_equivalent_rule_wording_is_reused_but_changed_numeric_condition_is_rechecked(self):
        scope = self.setup_interview("Paraphrase", 1)
        original = self.run_next(scope)["interview"]
        self.mutate(scope, "answer", question_id=original["asked"][0]["id"], answer="Retain the original outcome.")
        text = design(1).replace("Store reward", "Save the reward").replace("capacity >= 0", "capacity ≥ 0.0")
        self.replace_source(scope, text)
        self.new_interview(scope)
        self.assertEqual(self.run_next(scope, expected="completed")["interview"]["counts"], [0, 0, 0])
        self.replace_source(scope, text.replace("capacity = 0", "capacity = 2"))
        self.new_interview(scope)
        changed = self.run_next(scope)["interview"]
        self.assertNotEqual(changed["asked"][0]["meaning_id"], original["asked"][0]["meaning_id"])
        history = request(self.index, {**scope, "history_id": original["id"]})["interview"]
        self.assertIn("Store reward", history["asked"][0]["sources"][0]["excerpt"])


    def test_spine_same_paragraph_with_a_different_excerpt_does_not_reask(self):
        scope, state, source, name = self.reviewed_spine()

        def start(current):
            return request(self.index, {**scope, "action": "start", "topic": "spine-fit", "pillar": name,
                                        "source_id": source, "operation_id": uuid4().hex,
                                        "version": current["version"], "revision": current["revision"]})

        start(state)
        first = self.run_next(scope)["interview"]
        self.mutate(scope, "answer", question_id=first["asked"][0]["id"], answer="Preview the risk before choosing.")

        def alternative():
            result = fixture_result()
            refs = result["mechanic_fit"]["findings"][0]["references"]
            refs[0].update(line=8, quote="结算之前能看到盐币上限")
            refs[1]["quote"] = "翻牌后才揭示本次代价"
            result["design_test"]["mechanic_reference"]["quote"] = refs[1]["quote"]
            return result

        self.pillar_fixture = alternative
        review = self.runtime.dispatch(PILLAR_ROUTE, self.index, {
            **scope, "operation_id": "another-review", "base_revision": 1, "source_id": source,
        })
        for _ in range(200):
            row = self.runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**scope, "task_id": review["task_id"]})
            if row["status"] == "completed":
                break
            time.sleep(0.02)
        self.assertEqual(row["status"], "completed")
        start(request(self.index, scope))
        empty = self.run_next(scope, expected="completed")["interview"]
        self.assertEqual(empty["counts"], [0, 0, 0])
        self.assertEqual(self.calls, [("opencode", 1)])
        prior = request(self.index, {**scope, "history_id": first["id"]})["interview"]
        self.assertEqual(prior["asked"][0]["sources"][0]["excerpt"], PILLAR)


    def test_same_reward_decision_is_reused_across_selected_topics(self):
        project = self.index.create("Reward")["project"]
        scope = {"name": "Reward", "project_id": project["id"]}
        text = "# Draft\n\n## Design pillars\n### 风险可预判\n作决定前预判风险。\n## Game mechanics\n跳过奖励有代价。\n"
        self.index.submit_intake("Reward", project["id"], IntakeSubmission(
            "draft", 0, IntakeContent.txt("plain.txt", text.encode()),
        ))
        current = self.new_interview(scope)
        first = self.run_next(scope)["interview"]
        self.mutate(scope, "answer", question_id=first["asked"][0]["id"], answer="Display the exact cost first.")
        revised = self.replace_source(scope, text.replace("跳过奖励有代价", "放弃奖励会产生代价"))
        current = request(self.index, scope)
        request(self.index, {**scope, "action": "start", "topic": "spine-fit", "pillar": "风险可预判",
                             "source_id": revised, "operation_id": "spine-fit", "version": current["version"],
                             "revision": current["revision"]})
        self.assertEqual(self.run_next(scope, expected="completed")["interview"]["counts"], [0, 0, 0])
