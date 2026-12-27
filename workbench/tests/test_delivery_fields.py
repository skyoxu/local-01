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

    def test_mode_in_body_lists_and_tables_preserves_network_and_count(self):
        rows = ["游玩方式：固定 1 人", "- 固定 1 人", "游玩模式：仅支持 1 人",
                "连线：无需网络", "| 玩法模式 | 固定 1 人 |", "仅 1 人游玩。"]
        text = "\n".join(rows + ["~~~", "固定 9 人", "~~~", "https://example.org/1人"])
        self.assertEqual(review._excerpts(text, "brief.md"), dict(enumerate(rows, 1)))
        issues = []
        review._excerpts("游玩方式：待定\nCore loop: Rotate.", issues=issues, ref={})
        self.assertEqual([item["location"] for item in issues], ["content/1"])

    def test_markdown_is_only_normalized_for_matching(self):
        rows = ["- 固定 **1** 人", "固定 __1__ 人", "固定 *1* 人", "固定 `1` 人",
                "| A | 固定 **1** 人 |", "固定 [1](https://example.org) 人"]
        text = "\n".join(rows + ["~~~", "固定 **9** 人", "~~~", "[note](https://example.org/1人)"])
        self.assertEqual(review._excerpts(text, "brief.md"), dict(enumerate(rows, 1)))

    def test_research_preserves_game_specific_text_without_sending_observations(self):
        fact = "调查样本中，80% 的玩家使用手机。"
        for decision in ("本作限定单人离线。", "本作仅支持离线模式。", "本作仅支持离线单人模式。",
                         "本作倾向于无网络也能完成。", "Our game is offline only."):
            with self.subTest(decision=decision):
                self.assertEqual(review._excerpts(fact + "\n" + decision, "domain-research.md"), {2: decision})
        self.assertEqual(review._excerpts(fact + "\n偏爱单人离线的玩家约占 30%。", "domain-research.md"), {})

    def test_report_section_keeps_the_values_but_not_examples_or_sources(self):
        for title in ("设计要求：", "## **设计要求**", "### Design constraints"):
            body = ["# Survey", "调查样本中，80% 的玩家使用手机。", title, "",
                    "- 游玩人数：**1** 人", "- 连线：无需网络", "- 开局仅有一艘船",
                    "~~~", "必须联网", "~~~", "## Sources", "See [port](https://example.com)."]
            self.assertEqual(review._excerpts("\n".join(body), "domain-research.md"),
                             {n: body[n-1] for n in (3, 5, 6, 7)})
        for raw in ("设计要求：\n- 游玩人数：待定", "## 设计要求\n## Sources\nSee [port](https://example.com).",
                    "设计要求：\nSee [port](https://example.com).",
                    "## 设计要求\n| 模式 | 人数 |\n| --- | --- |\n| A | 待定 |"):
            issues = []
            review._excerpts(raw, "domain-research.md", issues=issues, ref={})
            self.assertTrue(any(i["actual"] == "missing_design_value" for i in issues))

    def test_decision_section_scope_and_visible_comment_text(self):
        report = "domain-research.md"
        for decision in ("### 联机方式：单人离线", "### Players: 1", "### 连线:无需网络", "### 游玩人数 = 1 人"):
            lines = ["## 设计要求", "开局一艘船。", decision, "## 来源", "### 联机方式：联网双人"]
            issues = []
            self.assertEqual(review._excerpts("\n".join(lines), report, issues=issues, ref={}),
                             {1:lines[0], 2:lines[1], 3:decision})
            self.assertEqual(issues, [])
            self.assertEqual(review._excerpts("\n".join([lines[0],decision]), report, issues=issues, ref={})[2], decision)
            self.assertEqual(issues, [])
        lines = ["## 设计要求", "开局一艘船。", "", "游玩人数：1 人", "连线：无需网络", "## Sources", "人数：10 人"]
        self.assertEqual(review._excerpts("\n".join(lines), report), {i:lines[i-1] for i in (1,2,4,5)})
        issues = []
        review._excerpts("## 设计要求\n### 联机方式\n单人离线", issues=issues, ref={})
        self.assertEqual(issues, [])
        self.assertEqual(review._excerpts("游玩方式：固定1人 <!-- hidden -->"), {1:"游玩方式：固定1人"})
        self.assertEqual(review._excerpts("<!-- 固定2人 -->\n<!-- hidden\n-->连线：无需网络"), {3:"连线：无需网络"})

    def test_source_link_does_not_end_a_markdown_decision_section(self):
        for link in ("[调研来源](https://example.org)", "来源：https://example.org", "https://example.org"):
            body = ["## 设计要求", "开局一艘船。", link, "", "游玩人数：1 人", "## Sources", "游玩人数：2 人"]
            issues = []
            self.assertEqual(review._excerpts("\n".join(body), "domain-research.md", issues=issues, ref={}),
                             {n:body[n-1] for n in (1,2,5)})
            self.assertEqual(issues, [])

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

    def test_fixed_player_count_survives_filter_and_blocks_conflicting_match(self):
        brief = "核心循环：翻牌、选择航线、探索\n游玩方式：固定 1 人\n- 固定 1 人\n连线：无需网络\n"
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", brief):
            self.selected_tree()
        with patch.object(review, "RULE", "cross-file-6"):
            self.assertEqual(self.run_review("old")["status"], "passed")
        self.assertEqual(self.get()["preflight"]["covered"], 0)

        def compare(rows, payload):
            for row in rows:
                pair = payload["pairs"][row["pair"]]
                if pair["focus"] != "brief/gdd":
                    continue
                hits = {}
                for side in ("left", "right"):
                    src = payload["sources"][pair[side]]
                    target = "游玩方式：固定 1 人" if src["type"] == "brief.md" else "必须联网双人匹配。"
                    for i, value in src["lines"].items():
                        if value == target:
                            hits[side] = int(i)
                if len(hits) == 2:
                    row.update(hits, finding="conflict", decision="Player count")

        self.provider = lambda work: answer(work, change=compare)
        result = self.run_review("now")
        self.assertEqual(result["status"], "conflict")
        finding, = [f for f in result["findings"] if f["finding"] == "conflict"]
        self.assertEqual({finding[s]["excerpt"] for s in ("left", "right")},
                         {"游玩方式：固定 1 人", "必须联网双人匹配。"})
        self.assertFalse(self.get()["owner"]["can_confirm"])

    def test_emphasis_preserves_original_citation_and_expires_rule_eight(self):
        decision = "- 固定 **1** 人"
        brief = "核心循环：翻牌、选择航线、探索\n" + decision + "\n"
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", brief):
            self.selected_tree()
        with patch.object(review, "RULE", "cross-file-8"):
            self.assertEqual(self.run_review("legacy")["status"], "passed")
        self.assertEqual(self.get()["preflight"]["covered"], 0)

        def compare(rows, payload):
            for row in rows:
                pair = payload["pairs"][row["pair"]]
                if pair["focus"] != "brief/gdd":
                    continue
                for side in ("left", "right"):
                    source = payload["sources"][pair[side]]
                    quote = decision if source["type"] == "brief.md" else "必须联网双人匹配。"
                    row[side] = next(int(n) for n, text in source["lines"].items() if text == quote)
                row.update(finding="conflict", decision="Player count")

        self.provider = lambda work: answer(work, change=compare)
        result = self.run_review("current")
        self.assertEqual(result["status"], "conflict")
        finding, = [f for f in result["findings"] if f["finding"] == "conflict"]
        self.assertIn((3, decision), [(finding[s]["line"], finding[s]["excerpt"]) for s in ("left", "right")])
        self.assertFalse(self.get()["owner"]["can_confirm"])

    def test_blank_table_blocks_without_dispatch(self):
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", "Core loop: Rotate.\n| 人数 | 未知 |\n"):
            self.selected_tree()
        result = self.run_review("blank")
        self.assertEqual(result["reason"], "local")
        self.assertTrue(any(i["actual"] == "missing_design_value" for i in result["issues"]))
        self.assertFalse(self.calls)
