"""Decision coverage through the preflight input and receipt (AD-11, ADR-0031/32)."""

import json
import unittest
from unittest.mock import patch

from workbench import delivery_preflight as review
from workbench.tests.test_delivery_preflight import ServiceFixture, answer


class FieldTests(unittest.TestCase):
    def test_original_rows_without_research_or_example_leakage(self):
        rows = ["人数：1 人", "- **连接方式**: LAN", "1. 参与人数 = 2 人",
                "| 人数 | 1 人 |", "| 连接方式 | LAN |", "## 人数：2 人"]
        body = "\n".join(rows + ["~~~", "人数：9 人", "~~~", "Notes"])
        self.assertEqual(review._excerpts(body, "brief.md"), dict(enumerate(rows, 1)))
        self.assertEqual(review._excerpts(body, "domain-research.md"), {})

    def test_player_aliases_and_mode_headings_keep_original_lines(self):
        for label in ("支持人数", "游玩人数", "游戏人数", "最大游玩人数", "Supported players"):
            with self.subTest(label=label):
                lines = [f"{label}：1 人", f"## {label}", "2 人", f"| {label} | 3 人 |",
                         "## 单人离线模式", "## Online co-op", "## 2 人模式"]
                body = "\n".join(lines)
                self.assertEqual(review._excerpts(body), dict(enumerate(lines, 1)))
                self.assertEqual(review._excerpts(body, "domain-research.md"), {})
                issues = []
                review._excerpts(f"{label}：待定\nCore loop: Rotate.", issues=issues, ref={})
                self.assertEqual([i["location"] for i in issues], ["content/1"])

    def test_heading_with_a_colon_keeps_short_values(self):
        issues = []
        self.assertEqual(review._excerpts("## 人数：\n1 人", issues=issues, ref={}), {1: "## 人数：", 2: "1 人"})
        self.assertEqual(issues, [])

    def test_column_headers_keep_short_values_and_coordinates(self):
        text = "| 模式 | 人数 | 连接方式 |\n| --- | --- | --- |\n| A | 1 人 | LAN |\n| B | 2 人 | WAN |"
        self.assertEqual(review._excerpts(text), {i: text.splitlines()[i-1] for i in (1, 3, 4)})

    def test_unknown_values_do_not_borrow_unrelated_lines(self):
        for text, line in [("人数：待定", 1), ("* **人数：**", 1), ("| 连接方式 | |", 1),
                           ("## 人数\n连接方式：LAN", 1), ("人数: https://example.org", 1),
                           ("| 模式 | 人数 |\n|---|---|\n|Test|TBD|", 3)]:
            with self.subTest(text=text):
                issues = []
                review._excerpts(text + "\nCore loop: Rotate.", issues=issues, ref={})
                self.assertIn(f"content/{line}", [i["location"] for i in issues])


class FieldReceiptTests(ServiceFixture, unittest.TestCase):
    gdd = ServiceFixture.gdd + "必须联网双人匹配。\r\n"

    def test_inline_constraint_reaches_both_citations_and_expires_previous_rules(self):
        brief = "核心循环：翻牌、选择航线、探索\n游玩人数：1 人\n连接方式：LAN\n"
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", brief):
            self.selected_tree()
        with patch.object(review, "RULE", "cross-file-5"):
            self.assertEqual(self.run_review("before")["status"], "passed")
        self.assertEqual(self.get()["preflight"]["covered"], 0)

        def compare(rows, payload):
            for row in rows:
                pair = payload["pairs"][row["pair"]]
                if pair["focus"] != "brief/gdd":
                    continue
                for side in ("left", "right"):
                    source = payload["sources"][pair[side]]
                    quote = "游玩人数：1 人" if source["type"] == "brief.md" else "必须联网双人匹配。"
                    row[side] = next(int(i) for i, val in source["lines"].items() if val == quote)
                row.update(finding="conflict", decision="Player count")

        self.provider = lambda work: answer(work, change=compare)
        result = self.run_review("after")
        payload = json.loads(self.calls[-1].model_prompt.split("\n", 1)[1])
        source, = [s for s in payload["sources"].values() if s["type"] == "brief.md"]
        self.assertEqual(source["lines"]["4"], "连接方式：LAN")
        self.assertEqual(result["status"], "conflict")
        finding, = [i for i in result["findings"] if i["finding"] == "conflict"]
        self.assertEqual({finding[s]["excerpt"] for s in ("left", "right")}, {"游玩人数：1 人", "必须联网双人匹配。"})
        self.assertFalse(self.get()["owner"]["can_confirm"])

    def test_blank_table_blocks_without_dispatch(self):
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", "Core loop: Rotate.\n| 人数 | 未知 |\n"):
            self.selected_tree()
        result = self.run_review("blank")
        self.assertEqual(result["reason"], "local")
        self.assertTrue(any(i["actual"] == "missing_design_value" for i in result["issues"]))
        self.assertFalse(self.calls)
