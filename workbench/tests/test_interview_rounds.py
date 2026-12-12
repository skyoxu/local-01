"""Verify scoped interview questions, evidence and quotas (E04.2, ADR-0031)."""

import time

from workbench.execution import PARENT_RESULT_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interview_decisions import selection
from workbench.interviews import NEXT_ROUTE, request
from workbench.mechanics import MECHANICS_ROUTE
from workbench.paths import ProjectError
from workbench.tests.interview_fixtures import InterviewCase, design
from workbench.tests.pillar_fixtures import CURIOSITY, MECHANIC, PILLAR, fixture_result
from workbench.tests.test_mechanics import GDD as MECHANICS_GDD


class InterviewRoundsTests(InterviewCase):
    def test_6_per_round_and_18_total_from_actual_rule_findings(self):
        scope = self.setup_interview("Nineteen", 19)
        self.index.set_executor(scope["name"], scope["project_id"], "codex")
        for number in range(1, 4):
            current = self.run_next(scope)
            self.assertEqual(current["interview"]["round"], number)
            self.assertEqual(sum(question["status"] == "awaiting_answer" for question in current["interview"]["asked"]), 6)
            for _ in range(6):
                self.save_answer(scope, current)
                current = request(self.index, scope)
        final = self.run_next(scope, expected="completed")["interview"]
        self.assertEqual(final["counts"], [6, 6, 6])
        self.assertEqual(len(final["unresolved"]), 1)
        self.assertEqual(len({question["id"] for question in final["asked"]}), 18)
        self.assertEqual(self.calls, [("opencode", 6)] * 3)


    def test_empty_rounds_and_out_of_scope_reply(self):
        bad = self.setup_interview("Invalid", 1)
        self.reply_invalid = True
        rejected = self.run_next(bad, expected="invalid_result")["interview"]
        self.assertEqual(rejected["asked"], [])
        self.assertEqual(rejected["counts"], [0, 0, 0])
        self.reply_invalid = False
        self.save_answer(bad, self.run_next(bad))
        self.assertEqual(self.run_next(bad, expected="completed")["interview"]["counts"], [1, 0, 0])
        zero = self.setup_interview("Zero", 0)
        self.assertEqual(self.run_next(zero, expected="completed")["interview"]["counts"], [0, 0, 0])
        missing = self.setup_interview("Missing", 1, topic="spine-fit")
        fields = self.next_fields(missing)
        self.assertEqual(self.runtime.dispatch(NEXT_ROUTE, self.index, fields)["status"], "evidence_required")
        self.assertEqual(request(self.index, missing)["interview"]["missing_evidence"], ["spine-fit"])
        self.assertEqual(len(self.calls), 2)


    def test_single_pillar_does_not_use_a_multi_pillar_finding(self):
        def finding():
            result = fixture_result()
            result["individual_validation"]["findings"][0]["references"].append(
                {"kind": "pillar", "line": 10, "quote": CURIOSITY},
            )
            return result

        self.pillar_fixture = finding
        scope, state, source, name = self.reviewed_spine()
        request(self.index, {**scope, "action": "start", "topic": "spine-pillar", "pillar": name,
                             "source_id": source, "operation_id": "start",
                             "version": state["version"], "revision": state["revision"]})
        result = self.runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        self.assertEqual(result["status"], "rules_unresolved")
        self.assertEqual(request(self.index, scope)["interview"]["counts"], [0, 0, 0])
        self.assertEqual(self.calls, [])


    def test_spine_fit_uses_the_selected_pillar_and_verified_mechanic(self):
        scope, state, source, name = self.reviewed_spine()
        selected = [{"kind": "spine-pillar", "pillar": name}, {"kind": "spine-fit", "pillar": name}]
        request(self.index, {**scope, "action": "start", "scope": selected, "source_id": source,
                             "operation_id": "start", "version": state["version"], "revision": state["revision"]})
        first = self.run_next(scope)
        first_question = first["interview"]["asked"][0]
        self.assertEqual(first_question["topic"], "spine-pillar")
        creator_decision = "Publish the price range before the player makes a commitment."
        self.mutate(scope, "answer", question_id=first_question["id"], answer=creator_decision)
        current = self.run_next(scope)
        self.assertEqual(current["interview"]["round"], 2)
        self.assertIn(creator_decision, self.prompts[-1])
        self.assertNotIn(creator_decision, self.prompts[0])
        question = current["interview"]["asked"][-1]
        self.assertEqual(question["topic"], "spine-fit")
        self.assertEqual([ref["excerpt"] for ref in question["sources"]], [PILLAR, MECHANIC])
        self.assertIn(name, question["decision"])
        self.assertNotIn(fixture_result()["design_test"]["first_option"], question["choices"])


    def test_end_preserves_grounded_decisions_without_native_dispatch(self):
        scope = self.setup_interview("Editor", 2)
        state = request(self.index, scope)
        ended = request(self.index, {**scope, "action": "end", "interview_id": state["interview"]["id"],
                                    "operation_id": "end", "version": state["version"], "revision": state["revision"]})
        self.assertEqual(len(ended["interview"]["unresolved"]), 2)
        self.assertEqual(self.calls, [])


    def test_ordinary_gdd_with_reward_cost_uses_its_rule_and_pillar(self):
        def start(name, rule):
            project = self.index.create(name)["project"]
            scope = {"name": name, "project_id": project["id"]}
            text = "# Draft\n\n## Design pillars\n### 风险可预判\n作决定前预判风险。\n## Game mechanics\n" + rule + "\n"
            self.index.submit_intake(name, project["id"], IntakeSubmission(
                "draft", 0, IntakeContent.txt("plain.txt", text.encode()),
            ))
            state = request(self.index, scope)
            request(self.index, {**scope, "action": "start", "source_id": state["sources"][0]["id"],
                                 "scope": [{"kind": "G3"}, {"kind": "spine-fit", "pillar": "风险可预判"}],
                                 "operation_id": "start", "version": state["version"], "revision": state["revision"]})
            return scope

        open_choice = start("Plain", "跳过奖励有代价")
        batch = self.run_next(open_choice)
        self.assertEqual(len(batch["interview"]["asked"]), 1)
        question = batch["interview"]["asked"][0]
        self.assertEqual(question["topic"], "spine-fit")
        self.assertEqual([source["excerpt"] for source in question["sources"]], ["跳过奖励有代价", "作决定前预判风险。"])
        self.assertIn("exact cost", question["suggested_answer"])
        self.save_answer(open_choice, batch)
        resolved = request(self.index, open_choice)["interview"]
        self.assertEqual((resolved["status"], resolved["counts"]), ("completed", [1, 0, 0]))
        for name, text in (
            ("Fixed", "跳过奖励的代价为 2 枚金币。"),
            ("Effect", "跳过奖励有代价：失去下次行动机会。"),
            ("Following", "跳过奖励有代价。\n代价为 2 枚金币。"),
        ):
            self.assertEqual(self.run_next(start(name, text), expected="completed")["interview"]["counts"], [0, 0, 0])


    def test_verified_mechanics_supply_open_decisions_without_rule_tables(self):
        project = self.index.create("Loot")["project"]
        scope = {"name": "Loot", "project_id": project["id"]}
        self.index.submit_intake("Loot", project["id"], IntakeSubmission(
            "draft", 0, IntakeContent.txt("plain.txt", MECHANICS_GDD.encode()),
        ))
        state = request(self.index, scope)
        source_id = state["sources"][0]["id"]
        extraction = self.runtime.dispatch(MECHANICS_ROUTE, self.index, {
            **scope, "operation_id": "extract", "base_revision": 1, "source_id": source_id,
        })
        for _ in range(200):
            outcome = self.runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**scope, "task_id": extraction["task_id"]})
            if outcome["status"] == "completed":
                break
            time.sleep(0.02)
        self.assertEqual(outcome["status"], "completed")
        request(self.index, {**scope, "action": "start", "topic": "G3", "mechanic": "loot", "source_id": source_id,
                             "operation_id": "start", "version": state["version"], "revision": state["revision"]})
        batch = self.run_next(scope)
        question = batch["interview"]["asked"][0]
        self.assertEqual(question["code"], "mechanic_exception")
        self.assertEqual(question["sources"][0]["excerpt"], "储物格满时显示提示")
        self.assertNotIn("可能需要先到岸边", self.prompts[-1])


    def test_empty_native_batch_needs_an_exact_saved_dependency_decision(self):
        scope, state, source, name = self.reviewed_spine()
        selection = [{"kind": "spine-pillar", "pillar": name}, {"kind": "spine-fit", "pillar": name}]
        request(self.index, {**scope, "action": "start", "scope": selection, "source_id": source,
                             "operation_id": "start", "version": state["version"], "revision": state["revision"]})
        self.reply_empty = True
        rejected = self.run_next(scope, expected="invalid_result")["interview"]
        self.assertEqual(rejected["counts"], [0, 0, 0])
        self.reply_empty = False
        first = self.run_next(scope)
        exact = "Keep the pillar and adjust the mechanic at the cited decision."
        self.mutate(scope, "answer", question_id=first["interview"]["asked"][0]["id"], answer=exact)
        self.reply_empty = True
        rejected = self.run_next(scope, expected="invalid_result")["interview"]
        self.assertEqual(rejected["counts"], [1, 0, 0])
        self.assertEqual(rejected["resolved"], [])
        self.reply_empty = False
        pending = self.run_next(scope)["interview"]
        self.assertEqual(pending["asked"][-1]["topic"], "spine-fit")
        self.assertEqual(pending["counts"], [1, 1, 0])

    def test_explicitly_scoped_option_can_prove_a_related_zero_question(self):
        scope, state, source, name = self.reviewed_spine()
        request(self.index, {**scope, "action": "start", "source_id": source,
                             "scope": [{"kind": "spine-pillar", "pillar": name}, {"kind": "spine-fit", "pillar": name}],
                             "operation_id": "start", "version": state["version"], "revision": state["revision"]})
        first = self.run_next(scope)["interview"]
        related = next(item for item in first["unresolved"] if item["topic"] == "spine-fit")
        choice = related["choices"][0]
        explicit = selection(related, choice)
        self.mutate(scope, "answer", question_id=first["asked"][0]["id"],
                    answer="Preserve the stated pillar.", related=[explicit])
        self.reply_empty = True
        closed = self.run_next(scope, expected="completed")["interview"]
        self.assertEqual(closed["counts"], [1, 0, 0])
        self.assertEqual(closed["resolved"][0]["answer"], choice)
        self.assertEqual(closed["resolved"][0]["status"], "resolved_from_answer")


    def test_next_waits_for_current_answer_and_old_windows_conflict(self):
        scope = self.setup_interview("Wait", 2)
        current = self.run_next(scope)
        with self.assertRaises(ProjectError) as caught:
            self.runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        self.assertEqual(caught.exception.code, "interview_answer_required")
        self.save_answer(scope, current)
        with self.assertRaises(ProjectError) as caught:
            self.runtime.dispatch(NEXT_ROUTE, self.index, {**self.next_fields(scope), "version": current["version"]})
        self.assertEqual(caught.exception.code, "interview_changed")
