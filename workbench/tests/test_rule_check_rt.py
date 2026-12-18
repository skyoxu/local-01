import unittest

from workbench.gds_sources import DesignInput
from workbench.rule_check_documents import SourceDocument
from workbench.rule_check_rt import inspect_rt


HEADER = (
    "# GDD\n## RT\n"
    "| 流程 | 编号 | 类型 | 条件 | 动作 | 初始状态 | 预期分支 |\n"
    "| --- | --- | --- | --- | --- | --- | --- |\n"
)


def check(rows):
    text = HEADER + "\n".join(rows) + "\n"
    document = SourceDocument("draft", DesignInput("gdd.md", text.encode(), "utf-8", text))
    return inspect_rt([document])


class BehaviorChecks(unittest.TestCase):
    def test_full_bag_is_shadowed_and_fallback_is_replayed(self):
        report = check([
            "| 背包 | collect | 分支 | 剩余容量 ≥ 0 | 收取 | | |",
            "| 背包 | full | 分支 | 剩余容量 = 0 | 提示已满 | | |",
            "| 背包 | reject | 兜底 | 否则 | 拒绝 | | |",
            "| 背包 | full-test | 场景 | | | 剩余容量=0 | full |",
            "| 背包 | fallback-test | 场景 | | | 剩余容量=-1 | reject |",
        ])
        findings = {item["code"]: item for item in report["findings"]}
        self.assertEqual("issue", report["status"])
        self.assertEqual(("full", "collect"), (findings["rt_branch_shadowed"]["target"],
                                              findings["rt_branch_shadowed"]["matched"]))
        self.assertEqual([5, 6], [ref["line"] for ref in findings["rt_branch_shadowed"]["sources"]])
        self.assertEqual("0", findings["unexpected_rt_branch"]["state"]["剩余容量"])
        self.assertEqual("收取", findings["unexpected_rt_branch"]["action"])
        self.assertTrue(findings["rt_fallback_match"]["fallback"])

    def test_discrete_alternatives_preserve_branch_identity_and_exclude_gaps(self):
        rows = [
            "| 战斗 | win | 分支 | 生命=0，且场次=1 或 3 | 奖励 | | |",
            "| 战斗 | end | 分支 | 生命=0，且场次=2 | 通关 | | |",
            "| 战斗 | more | 兜底 | 否则 | 继续 | | |",
            "| 战斗 | a | 场景 | | | 生命=0，场次=1 | win |",
            "| 战斗 | b | 场景 | | | 生命=0，场次=3 | win |",
            "| 战斗 | c | 场景 | | | 生命=0，场次=2 | end |",
            "| 战斗 | d | 场景 | | | 生命=1，场次=3 | more |",
        ]
        self.assertEqual(check(rows)["status"], "pass")
        for condition in ("生命=0 或 场次=3", "生命>1 或 3", "生命=0 且 场次=1 或 未定"):
            with self.subTest(condition=condition):
                self.assertEqual(check([rows[0].replace("生命=0，且场次=1 或 3", condition)])["status"], "pending")
        shadow = check([*rows[:1], rows[1].replace("场次=2", "场次=3"), *rows[2:]])
        self.assertIn("rt_branch_shadowed", [f["code"] for f in shadow["findings"]])

    def test_direct_match_and_default_use_initial_inputs(self):
        report = check([
            "| 背包 | full | 分支 | 剩余容量 = 0 | 提示已满 | | |",
            "| 背包 | reject | 兜底 | 否则 | 拒绝 | | |",
            "| 背包 | full-test | 场景 | | | 剩余容量=0 | full |",
            "| 背包 | fallback-test | 场景 | | | 剩余容量=-1 | reject |",
        ])
        self.assertEqual("pass", report["status"])
        self.assertEqual(["rt_branch_match", "rt_fallback_match"], [item["code"] for item in report["findings"]])

    def test_adjacent_intervals_prove_the_default_unreachable_without_simulation(self):
        cases = [
            "| 背包 | less | 分支 | x < 0 | Less | | |",
            "| 背包 | more | 分支 | x ≥ 0 | More | | |",
            "| 背包 | reject | 兜底 | 否则 | Reject | | |",
            "| 背包 | negative | 场景 | | | x=-1 | less |",
            "| 背包 | boundary | 场景 | | | x=0 | more |",
        ]
        passed = check([item.removeprefix("| ") for item in cases])
        self.assertEqual("pass", passed["status"])
        proof = next(item for item in passed["findings"] if item["code"] == "rt_fallback_unreachable")
        self.assertEqual(["less", "more"], proof["coverage"])
        self.assertEqual([5, 6, 7], [ref["line"] for ref in proof["sources"]])
        gap = [item.replace("x ≥ 0", "x > 0").replace("x=0", "x=1") for item in cases]
        unproved = check(gap)
        self.assertEqual("pending", unproved["status"])
        self.assertIn("rt_fallback_not_verified", [item["code"] for item in unproved["findings"]])
        split_fields = [item.replace("x ≥ 0", "y ≥ 0").replace("x=0", "x=0 && y=0") for item in cases]
        mixed = check(split_fields)
        self.assertEqual("pending", mixed["status"])
        self.assertNotIn("rt_fallback_unreachable", [item["code"] for item in mixed["findings"]])

    def test_finite_domain_union_and_shadowed_branch_preserve_exact_endpoints(self):
        cases = [
            "| 背包 | domain | 数值域 | x ≥ 0 && x ≤ 10 | | | |",
            "| 背包 | left | 分支 | x ≥ 0 && x < 5 | Left | | |",
            "| 背包 | right | 分支 | x ≥ 5 && x ≤ 10 | Right | | |",
            "| 背包 | left-test | 场景 | | | x=0 | left |",
            "| 背包 | right-test | 场景 | | | x=10 | right |",
        ]
        bounded = check(cases)
        self.assertEqual("pass", bounded["status"])
        proof = next(item for item in bounded["findings"] if item["code"] == "rt_no_unmatched_state")
        self.assertEqual(["left", "right"], proof["coverage"])
        self.assertEqual([5, 6, 7], [ref["line"] for ref in proof["sources"]])
        cases.insert(3, "| 背包 | protected | 分支 | x ≥ 3 && x < 6 | Deferred | | |")
        blocked = check(cases)
        result = next(item for item in blocked["findings"] if item["code"] == "rt_branch_shadowed")
        self.assertEqual("issue", blocked["status"])
        self.assertEqual(("protected", ["left", "right"]), (result["target"], result["coverage"]))
        self.assertEqual([5, 6, 7, 8], [ref["line"] for ref in result["sources"]])

    def test_missing_initial_value_does_not_skip_to_default(self):
        report = check([
            "| 背包 | full | 分支 | 剩余容量 = 0 | 提示已满 | | |",
            "| 背包 | reject | 兜底 | 否则 | 拒绝 | | |",
            "| 背包 | incomplete | 场景 | | | 奖励=3 | reject |",
        ])
        replay = report["findings"][0]
        self.assertEqual("pending", report["status"])
        self.assertEqual("unresolved_rt_initial_state", replay["code"])
        self.assertEqual("unknown", replay["path"][0]["status"])
        self.assertNotIn("matched", replay)

    def test_unknown_guard_cannot_be_skipped(self):
        report = check([
            "| 背包 | unknown | 分支 | when it feels right | 收取 | | |",
            "| 背包 | reject | 兜底 | 否则 | 拒绝 | | |",
            "| 背包 | incomplete | 场景 | | | 剩余容量=0 | reject |",
        ])
        self.assertEqual("pending", report["status"])
        self.assertEqual(["unresolved_rt_entry"], [item["code"] for item in report["findings"]])
