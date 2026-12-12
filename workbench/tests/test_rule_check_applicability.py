import unittest

from workbench.gds_sources import DesignInput
from workbench.rule_check_dbt import inspect_dbt
from workbench.rule_check_documents import SourceDocument
from workbench.rule_check_led import inspect_led
from workbench.rule_check_rt import inspect_rt


_CHECKS = {"G2": inspect_dbt, "G3": inspect_rt, "G4": inspect_led}
_REASON = {
    "G2": "The puzzle has no shared values.",
    "G3": "The puzzle has no ordered branches.",
    "G4": "The puzzle has no compound numerical values.",
}
_RULE = {
    "G2": "商店和补给共享价格参数，权威取值待补。",
    "G3": "依据持有量走条件分支，条件待补。",
    "G4": "多个奖励先叠加，再按容量上限截断。",
}
_TABLE = {
    "G2": (
        "## DBT\nID | Scope | Role | Value | Unit\n--- | --- | --- | --- | ---\n"
        "fare | harbor | authority | 2 | coins\n"
    ),
    "G3": (
        "## RT\nRoute | ID | Role | Condition | Action | State | Expected\n--- | --- | --- | --- | --- | --- | ---\n"
        "Bag | open | branch | x >= 0 | Open | | |\nBag | closed | branch | x < 0 | Close | | |\n"
        "Bag | s1 | scenario | | | x=0 | open\nBag | s2 | scenario | | | x=-1 | closed\n"
    ),
    "G4": (
        "## LED\nCalculation | ID | Role | Operation | Operand | Value | Unit\n--- | --- | --- | --- | --- | --- | ---\n"
        "Reward | begin | start | | | 2 | coins\nReward | add | step | add | | 1 | coins\n"
        "Reward | reported | claim | | | 3 | coins\n"
    ),
}


def check(layer, text):
    document = SourceDocument("scope", DesignInput("gdd.md", text.encode("utf-8"), "utf-8", text))
    return _CHECKS[layer]([document])


class RuleApplicabilityTests(unittest.TestCase):
    def test_credible_exclusions_and_unknown_rationale_are_distinct(self):
        for layer, reason in _REASON.items():
            with self.subTest(layer=layer):
                skipped = check(layer, f"# Puzzle\nMatch symbols.\n{layer}: not applicable - {reason}\n")
                self.assertEqual(("excluded", "not_applicable"), (skipped["applicability"], skipped["status"]))
                self.assertEqual(3, skipped["findings"][0]["sources"][0]["line"])
                uncertain = check(layer, f"# Puzzle\nMatch symbols.\n{layer}: not applicable - Personal preference.\n")
                self.assertEqual(("unknown", "pending"), (uncertain["applicability"], uncertain["status"]))
                self.assertEqual("unproven_exclusion", uncertain["findings"][0]["code"])

    def test_known_dependencies_with_missing_rules_cannot_be_excluded(self):
        for layer, example in _RULE.items():
            with self.subTest(layer=layer):
                report = check(layer, f"# Game\n{example}\n{layer}: not applicable - {_REASON[layer]}\n")
                self.assertEqual(("applicable", "pending"), (report["applicability"], report["status"]))
                self.assertEqual(["missing_rule_rows", "conflicting_applicability"],
                                 [item["code"] for item in report["findings"]])
                self.assertEqual([3, 2], [ref["line"] for ref in report["findings"][-1]["sources"]])

    def test_exclusion_that_admits_the_dependency_also_stays_applicable(self):
        report = check("G4", "# Game\nG4: 不适用：不使用组合数值，但奖励和积分将相乘。\n")
        self.assertEqual(("applicable", "pending"), (report["applicability"], report["status"]))
        self.assertEqual("conflicting_applicability", report["findings"][-1]["code"])

    def test_bare_conjunction_does_not_hide_numeric_composition(self):
        for text in (
            "# Game\nG4: 不适用：没有组合数值且奖励会叠加。\n",
            "# Game\n没有组合数值且奖励会叠加。\nG4: 不适用：没有组合数值。\n",
        ):
            with self.subTest(text=text):
                report = check("G4", text)
                self.assertEqual(("applicable", "pending"), (report["applicability"], report["status"]))
                self.assertEqual("conflicting_applicability", report["findings"][-1]["code"])

    def test_complete_rule_evidence_cannot_make_a_conflicting_exclusion_green(self):
        for layer, body in _TABLE.items():
            with self.subTest(layer=layer):
                original = "# Game\n" + body
                self.assertEqual("pass", check(layer, original)["status"])
                contradicted = check(layer, original + f"\n{layer}: not applicable - {_REASON[layer]}\n")
                self.assertEqual(("applicable", "pending"), (contradicted["applicability"], contradicted["status"]))
                self.assertEqual("conflicting_applicability", contradicted["findings"][-1]["code"])
