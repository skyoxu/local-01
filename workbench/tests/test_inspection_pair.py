"""ADR-0046. Shared parameter identity, preserved provenance and scoped local prechecks."""
from pathlib import Path
from unittest import TestCase

from workbench.gds_sources import DesignInput
from workbench.inspection_pair import proposal
from workbench.inspection_preview import assess
from workbench.tests.test_rule_check_dbt import HEADER, check


GDD = HEADER + (
    "| DBT-01 敌方攻击伤害（关卡设计框架） | 普通战 1 | 权威 | 4 | 点 |\n"
    "| DBT-02 敌方攻击伤害（目标体验中的意图预告） | 普通战 1 | 消费 | 4 | 点 |\n"
)


def assess_gdd(text, line, replacement, stage=None, span=1):
    doc = DesignInput("gdd.md", text.encode(), "utf-8", text)
    return assess(Path.cwd(), {"id":"sample"}, [doc], line, replacement, stage, span=span)


class PairTests(TestCase):
    def test_old_draft_only_changes_in_preview(self):
        self.assertEqual(check(GDD)["status"], "pending")
        for text in (GDD, GDD.replace("\n", "\r\n")):
            patch = proposal(text, 6)
            self.assertIn("DBT-01 关卡设计框架", patch)
            self.assertIn("DBT-02 目标体验中的意图预告", patch)
            preview = assess_gdd(text, 3, patch, "G2", 4)
            self.assertEqual(preview["layers"]["G2"], "pass")
            self.assertEqual(preview["issues"], [])
            self.assertEqual(check(text)["status"], "pending")

    def test_never_merge_ambiguous_or_conflicting_rows(self):
        for original, changed in (("敌方攻击伤害","敌方伤害"), ("普通战 1","普通战 2"),
                                  ("消费 | 4","消费 | 5"), ("消费 | 4 | 点","消费 | 4 | 枚")):
            self.assertIsNone(proposal(GDD.replace(original, changed, 1), 6))
        for suffix in ("DBT-01", "| another | row |", "DBT-02"):
            self.assertIsNone(proposal(GDD+suffix, 6))

    def test_invalid_preview_does_not_hide_a_mismatch(self):
        row = GDD.splitlines()[-1]
        for bad in (row+" ", "Removed", row.replace("消费", "权威")):
            self.assertTrue(assess_gdd(GDD, 6, bad)["issues"])
        unpaired = "## DBT\n" + "\n".join(proposal(GDD,6).splitlines()[:-1])
        self.assertEqual(assess_gdd("# Game\nRules", 0, unpaired, "G2")["issues"][0]["code"], "unverified_pair")

    def test_mismatched_values_are_advisory_but_keep_both_rows(self):
        migrated = "## DBT\n" + proposal(GDD, 6)
        row = migrated.splitlines()[-1].replace("消费 | 4","消费 | 5")
        result = assess_gdd(migrated,len(migrated.splitlines()),row)
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["layers"]["G2"],"warning")

    def test_different_source_notes_do_not_mask_value_or_unit_conflicts(self):
        migrated = "## DBT\n" + proposal(GDD, 6)
        self.assertEqual(check(migrated)["status"], "pass")
        self.assertEqual(check(migrated.replace("消费 | 4", "消费 | 5"))["status"], "issue")
        self.assertEqual(check(migrated.replace("消费 | 4 | 点", "消费 | 4 | 枚"))["status"], "pending")
