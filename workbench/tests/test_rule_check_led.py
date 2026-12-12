import unittest

from workbench.gds_sources import DesignInput
from workbench.rule_check_documents import SourceDocument
from workbench.rule_check_led import inspect_led


HEADER = (
    "# GDD\n## LED\n| 案例 | 编号 | 类型 | 操作 | 输入 | 数值 | 单位 | 序号 |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
)
CAPACITY = (
    "| 背包 | 上限 | 输入 | | | 10 | 件 | |\n"
    "| 背包 | 原有 | 输入 | | | 9 | 件 | |\n"
    "| 背包 | 奖励 | 输入 | | | 3 | 件 | |\n"
    "| 背包 | 开始 | 初始 | | 原有 | | | |\n"
    "| 背包 | 加奖励 | 步骤 | 加 | 奖励 | | | 1 |\n"
    "| 背包 | 容量限制 | 步骤 | 上限 | 上限 | | | 2 |\n"
    "| 背包 | 实际增加 | 步骤 | 减 | 原有 | | | 3 |\n"
    "| 背包 | 到账 | 原稿 | | | 3 | 件 | |\n"
)


def check(text):
    data = text.encode("utf-8")
    source = SourceDocument("draft", DesignInput("gdd.md", data, "utf-8", text))
    return inspect_led([source])


class NumericChecks(unittest.TestCase):
    def test_capacity_reward_returns_exact_steps_and_origins(self):
        text = HEADER + CAPACITY
        checked = check(text)
        self.assertEqual("issue", checked["status"])
        result = checked["findings"][0]
        self.assertEqual(("1", "3", "-2"), (result["computed"], result["claim"], result["difference"]))
        self.assertEqual(["12", "10", "1"], [step["after"] for step in result["steps"]])
        self.assertEqual("pass", check(text.replace("到账 | 原稿 | | | 3", "到账 | 原稿 | | | 1"))["status"])
        for source in result["sources"]:
            self.assertEqual(source["excerpt"], text[source["start"]:source["end"]])

    def test_missing_inputs_units_rounding_and_order(self):
        self.assertEqual("issue", check((HEADER + CAPACITY).replace("| 上限 | | | 2", "| 上限 | | | 3"))["status"])
        self.assertEqual("pending", check((HEADER + CAPACITY).replace("10 | 件", "10 | 条"))["status"])
        replacements = (
            "| 加成 | 原有 | 初始 | | | 3 | 件 | |\n"
            "| 加成 | 基础 | 步骤 | 替换 | | 2.5 | 件 | 1 |\n"
            "| 加成 | 倍增 | 步骤 | 倍率 | | 1.1 | 倍 | 2 |\n"
            "| 加成 | 取整 | 步骤 | 四舍五入 | | 0 | 倍 | 3 |\n"
            "| 加成 | 最少 | 步骤 | 下限 | | 4 | 件 | 4 |\n"
            "| 加成 | 到账 | 声称 | | | 4 | 件 | |\n"
        )
        result = check(HEADER + replacements)["findings"][0]
        self.assertEqual("pass", result["status"])
        self.assertEqual(["2.5", "2.75", "3", "4"], [step["after"] for step in result["steps"]])

    def test_ledger_uses_unique_dbt_authority_and_exact_unit(self):
        rows = (
            "## DBT\n| ID | Scope | Role | Value | Unit |\n| --- | --- | --- | --- | --- |\n"
            "| capacity | harbor | authority | 10 | 件 |\n"
            "| capacity | tower | authority | 999 | 件 |\n"
        )
        text = HEADER + CAPACITY.replace("| 上限 | 输入 | | | 10 | 件", "| 上限 | 输入 | | DBT:capacity@harbor | | 件")
        report = check(text + rows)
        outcome = report["findings"][0]
        self.assertEqual("1", outcome["computed"])
        self.assertTrue(any("capacity | harbor | authority" in ref["excerpt"] for ref in outcome["sources"]))
        self.assertFalse(any("capacity | tower | authority" in ref["excerpt"] for ref in outcome["sources"]))
        ambiguous = rows + "| capacity | harbor | authority | 11 | 件 |\n"
        self.assertEqual("pending", check(text + ambiguous)["status"])
        self.assertEqual("pending", check(text.replace("capacity@harbor", "capacity") + rows)["status"])
        self.assertEqual("pending", check(text.replace("DBT:capacity@harbor | | 件", "DBT:capacity@harbor | | 箱") + rows)["status"])

    def test_detectable_malformed_authority_blocks_only_the_linked_scoped_ledger(self):
        dbt = (
            "## DBT\nID | Scope | Role | Value | Unit\n--- | --- | --- | --- | ---\n"
            "capacity | harbor | authority | 10 | 件\ncapacity | harbor | authority | 20\n"
            "capacity | tower | authority | 11 | 件\n"
        )
        linked = CAPACITY.replace("| 上限 | 输入 | | | 10 | 件", "| 上限 | 输入 | | DBT:capacity@harbor | | 件")
        text = HEADER + linked + linked.replace("背包", "钟楼").replace("capacity@harbor", "capacity@tower") + dbt
        # Leading pipes are optional while explicit blank cells retain their columns.
        text = "\n".join(line.removeprefix("| ") for line in text.splitlines()) + "\n"
        report = check(text)
        self.assertEqual("issue", report["status"])
        by_name = {item.get("target"): item for item in report["findings"]}
        self.assertEqual("pending", by_name["背包"]["status"])
        self.assertTrue(any("capacity | harbor | authority | 20" in ref["excerpt"] for ref in by_name["背包"]["sources"]))
        self.assertEqual("2", by_name["钟楼"]["computed"])

    def test_exclusion_needs_an_explicit_reason(self):
        self.assertEqual("unknown", check("# GDD\nG4: not applicable\n")["applicability"])
        self.assertEqual("unknown", check("# GDD\nG4: 不适用：待定。\n")["applicability"])
        self.assertEqual("not_applicable", check("# GDD\nG4: 不适用：谜题不使用组合数值。\n")["status"])
        self.assertEqual("pending", check(HEADER + "G4: 不适用：谜题不使用组合数值。\n")["status"])

    def test_applicability_requires_substance_and_prefers_explicit_composition(self):
        plain = check("# Puzzle\nThe player matches symbols.\nG4: not applicable - Creator preference.\n")
        self.assertEqual(("unknown", "pending"), (plain["applicability"], plain["status"]))
        self.assertEqual("unproven_exclusion", plain["findings"][0]["code"])
        mixed = check("# Puzzle\n多个奖励先叠加，再按容量上限截断。\nG4: 不适用：谜题不使用组合数值。\n")
        self.assertEqual(("applicable", "pending"), (mixed["applicability"], mixed["status"]))
        self.assertEqual(["missing_rule_rows", "conflicting_applicability"],
                         [item["code"] for item in mixed["findings"]])
        self.assertEqual([3, 2], [ref["line"] for ref in mixed["findings"][1]["sources"]])
        no_stack = check("# Puzzle\nPlayers match symbols. Rewards never stack.\n"
                         "G4: not applicable - The puzzle has no compound numerical values.\n")
        self.assertEqual("not_applicable", no_stack["status"])
        incomplete = check("# GDD\nRewards stack and are capped; the capacity is unspecified.\n")
        self.assertEqual(("applicable", "pending"), (incomplete["applicability"], incomplete["status"]))
        conflicting_ledger = check(HEADER + CAPACITY.replace("到账 | 原稿 | | | 3", "到账 | 原稿 | | | 1") +
                                   "\nG4: not applicable\n")
        self.assertEqual("pending", conflicting_ledger["status"])
        self.assertIn("conflicting_applicability", [item["code"] for item in conflicting_ledger["findings"]])

    def test_native_supply_recomputes_the_source_example_not_its_stated_result(self):
        text = (
            "# GDD\n**Supply — SUP-R1.** Supply uses the base values in DBT-E04 and composes through MOD-06. "
            "It is an integer clamped 0–10. Camp CP1 restores 3 before modifiers.\n"
            "| ID | Trigger | Result |\n| --- | --- | --- |\n"
            "| SU4 | Gain would exceed 10 or loss would go below 0 | Clamp to 0–10. |\n"
            "| SU5 | Else | Apply exact delta. |\n"
            "## Modifier Composition\n| ID | Base | Modifiers | Order |\n| --- | --- | --- | --- |\n"
            "| MOD-06 | Supply delta | Delin camp 6/9/12 replaces CP1 base 3; Great Caravan +1 | "
            "For recovery, replace base then add Caravan and clamp 0–10. Delin rank 3 gives 12 +1 =13, clamped 10. |\n"
            "## Data & Balance Tables\n| ID | Value |\n| --- | --- |\n"
            "| DBT-E04 | Supply clamp0–10; node cost1; camp base recovery3; paid retry cost2. |\n"
        )
        result = check(text)["findings"][0]
        self.assertEqual("pass", result["status"])
        self.assertEqual("3", result["initial"])
        self.assertEqual(["12", "13", "10"], [step["after"] for step in result["steps"]])
        self.assertEqual("SU4", result["steps"][-1]["branch"])
        no_edge = "\n".join(line.removeprefix("| ").removesuffix(" |") for line in text.splitlines())
        self.assertEqual("SU4", check(no_edge)["findings"][0]["steps"][-1]["branch"])
        self.assertTrue(any("DBT-E04 | Supply" in ref["excerpt"] for ref in result["sources"]))
        self.assertEqual("pending", check(text.replace("Gain would exceed 10", "Gain would exceed 13"))["status"])
        self.assertEqual("pending", check(text.replace("Supply clamp0–10", "Supply clamp0–12"))["status"])
        self.assertEqual("pending", check(text.replace("camp base recovery3", "camp base recovery2"))["status"])
        fallback = (text.replace("0–10", "0–14").replace("exceed 10", "exceed 14")
                    .replace("clamped 10.", "clamped 13."))
        direct = check(fallback)["findings"][0]
        self.assertEqual(("pass", "SU5", "13"), (direct["status"], direct["steps"][-1]["branch"], direct["computed"]))
        self.assertEqual("issue", check(text.replace("clamped 10.", "clamped 11."))["status"])
        self.assertEqual("pending", check(text.replace("replace base then add Caravan", "add Caravan then replace base"))["status"])
