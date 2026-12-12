"""Check grounded identity of ordinary GDD decisions (E04.2, ADR-0031)."""

from uuid import uuid4

from workbench.gds_sources import DesignInput
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interview_meaning import paragraphs
from workbench.interviews import request
from workbench.rule_check_documents import SourceDocument
from workbench.tests.interview_fixtures import InterviewCase


class PlainDecisionTests(InterviewCase):
    def fixture_draft(self, name, text, *, topic="G3", **focus):
        project = self.index.create(name)["project"]
        scope = {"name": name, "project_id": project["id"]}
        self.index.submit_intake(name, project["id"], IntakeSubmission(
            "plain", 0, IntakeContent.txt("draft.txt", text.encode()),
        ))
        state = request(self.index, scope)
        request(self.index, {**scope, **focus, "action": "start", "source_id": state["sources"][0]["id"],
                             "topic": topic, "operation_id": uuid4().hex, "version": state["version"],
                             "revision": state["revision"]})
        return scope

    def test_known_cost_in_one_mechanic_does_not_hide_other_mechanics(self):
        text = """# Design

## Game mechanics
### Vault reward
跳过奖励有代价。代价为 2 枚金币。

### Dock reward
跳过奖励有代价。

### Ferry reward
跳过奖励有代价。
"""
        scope = self.fixture_draft("Mechanics", text)
        batch = self.run_next(scope)["interview"]
        self.assertEqual([item["reward"]["entity"] for item in batch["asked"]], ["Dock reward", "Ferry reward"])
        self.assertEqual(len({item["meaning_id"] for item in batch["asked"]}), 2)
        answered = self.mutate(scope, "answer", question_id=batch["asked"][0]["id"], answer="Show the dock cost before choosing.")
        self.assertEqual([item["reward"]["entity"] for item in answered["interview"]["unresolved"]], ["Ferry reward"])
        self.mutate(scope, "end")
        self.new_interview(scope)
        second = self.run_next(scope)["interview"]
        self.assertEqual([item["reward"]["entity"] for item in second["asked"]], ["Ferry reward"])
        self.assertEqual(second["counts"], [1, 0, 0])

    def test_known_disclosure_only_leaves_its_value_open(self):
        for name, rule, expectation in (
            ("Exact", "已经确定显示确切金额，但金额待定。", "exact cost"),
            ("Range", "选择前已决定展示代价区间，区间数值待定。", "minimum and maximum"),
        ):
            text = "# Design\n\n## Game mechanics\n### Dock reward\n跳过奖励有代价。\n" + rule + "\n"
            scope = self.fixture_draft(name, text, mechanic="Dock reward")
            question = self.run_next(scope)["interview"]["asked"][0]
            self.assertEqual(question["code"], "reward_skip_amount")
            self.assertIn(expectation, question["decision"])
            self.assertNotIn("exact amount or a range", question["decision"])
            self.assertIn(rule, [ref["excerpt"] for ref in question["sources"]])

    def test_equivalent_cost_wording_reuses_prior_answer_but_a_condition_does_not(self):
        original = "# Draft\n\n## Game mechanics\n### Gate reward\n跳过奖励有代价。\n"
        scope = self.fixture_draft("Wording", original)
        asking = self.run_next(scope)["interview"]
        question = asking["asked"][0]
        self.mutate(scope, "answer", question_id=question["id"], answer="Reveal the amount in advance.")
        self.replace_source(scope, original.replace("跳过奖励有代价", "跳过奖励需要付出代价"))
        self.new_interview(scope)
        self.assertEqual(self.run_next(scope, expected="completed")["interview"]["counts"], [0, 0, 0])
        self.replace_source(scope, original.replace("跳过奖励有代价", "第二次跳过奖励需要付出代价"))
        self.new_interview(scope)
        changed = self.run_next(scope)["interview"]["asked"][0]
        self.assertNotEqual(changed["meaning_id"], question["meaning_id"])
        prior = request(self.index, {**scope, "history_id": asking["id"]})
        self.assertEqual(prior["interview"]["asked"][0]["sources"][0]["excerpt"], "跳过奖励有代价。")

    def test_pillar_heading_maps_to_the_same_body_across_markdown_blanks(self):
        text = "# Draft\n\n## Design pillars\n### Predictable risk\n\nPlayers see the cost before committing.\n"
        document = SourceDocument("scope", DesignInput("plain.txt", text.encode(), "utf-8", text))
        self.assertEqual(paragraphs(document, [{"line": 4}]), paragraphs(document, [{"line": 6}]))
        self.assertTrue(paragraphs(document, [{"line": 4}]))
