"""Exercise E03.2 origins for pinned GDS and ordinary Markdown (AD-4, ADR-0011)."""

import unittest

from workbench.markdown_blocks import narrative_lines
from workbench.pillar_evidence import source_entries


class PillarSourceEntriesTests(unittest.TestCase):
    def test_numbered_pillars_and_boundaries(self):
        for heading in ("3. 设计支柱", "3.1 核心设计支柱", "三、核心玩法支柱", "第四章 游戏支柱",
                        "2. **Game Pillars**", "Core Design Pillars"):
            with self.subTest(heading=heading):
                entries = source_entries(["## " + heading, "- **Risk**: Know the cost.",
                                          "  - Test: Can players predict it?", "- **Recovery**: Retry.",
                                          "## 4. 核心体验", "Safety.", "## 5. 核心机制", "- Pay a token."])
                self.assertEqual([r.identifier for r in entries.values()],
                                 ["pillar:2", "pillar:2", "pillar:4", "premise:6", "mechanic:8"])
        self.assertFalse(source_entries(["## 设计支柱评审", "No pillars yet.", "## 支柱候选", "- Idea"]))
        self.assertFalse(source_entries(["~~~md", "## 3. 设计支柱", "- Not real.", "~~~"]))

    def test_nested_list_details_cannot_become_peer_pillars(self):
        lines = [
            "## Game Pillars",
            "1. **Costs can be predicted.**",
            "   - Consider an optional visible price.",
            "      1. Consider an exact cap.",
            "   ### Pillar explanation",
            "   More on the cap.",
            "",
            "   Further detail belongs to this entry.",
            "2. **Discovery remains rewarding.**",
            "   - Details about the clue.",
            "",
            "Editorial notes describe what the team wrote.",
            "Additional notes after the list.",
        ]
        evidence = source_entries(lines)
        self.assertEqual({evidence[line].identifier for line in range(2, 9) if line != 7}, {"pillar:2"})
        self.assertEqual({evidence[line].identifier for line in (9, 10)}, {"pillar:9"})
        self.assertTrue({12, 13}.isdisjoint(evidence))

    def test_explicit_goal_sections_are_premises_and_not_pillar_adoptions(self):
        # ADR-0044. Only titled sections with body evidence can supply a premise.
        from workbench.pillar_evidence import substantive_roles
        for title in ("概要与目标", "游戏概述与目标", "Overview and Goals", "目标体验（Target Experience）",
                      "目标体验", "Target Player Experience"):
            with self.subTest(title=title):
                header = "## " + title + "\n"
                body = "玩家依据风向判断何时驶离港口。"
                self.assertEqual(substantive_roles(header + body), {"premise"})
                for empty in ("", "## 目标受众\n成人。", "~~~\n" + body + "\n~~~", "<!-- " + body + " -->"):
                    self.assertFalse(substantive_roles(header + empty))
        for title in ("目标受众", "项目概要", "概要与目标（Mechanics）", "策划备注", "目标体验测试记录"):
            self.assertNotIn("premise", substantive_roles("## " + title + "\n一般信息。"))

    def test_native_gds_headings_and_plain_sections_keep_roles_local(self):
        lines = [
            "## Executive Summary",
            "### Core Concept",
            "A lighthouse puzzle with a single beacon.",
            "### Target Audience",
            "Casual PC players.",
            "### Project Goals",
            "Help new players weigh each signal.",
            "### Core Gameplay Loop",
            "Spend one charge to signal a ship.",
            "### Win/Loss Conditions",
            "- Win at three rescues.",
            "- Lose at five missed signals.",
            "### Controls and Input",
            "Keyboard binding is an open question.",
            "设计目标：让投入可预测。",
            "世界设定：雾港下方有钟楼。",
            "此段描述港口的旧历史。",
            "支柱",
            "玩家应在确认前看见代价。",
        ]
        evidence = source_entries(lines)
        self.assertEqual({line: evidence[line].kind for line in (3, 7, 9, 11, 12, 15, 19)},
                         {3: "premise", 7: "premise", 9: "mechanic", 11: "mechanic", 12: "mechanic",
                          15: "premise", 19: "pillar"})
        self.assertNotEqual(evidence[11], evidence[12])
        self.assertTrue({5, 14, 16, 17}.isdisjoint(evidence))

    def test_explicit_pillar_owns_its_markdown_subheading(self):
        lines = [
            "## Game Pillars",
            "### Pillar one",
            "The player can predict the cost.",
            "#### Pillar examples",
            "The dialog shows the maximum.",
            "### Pillar two",
            "The player can discover shortcuts.",
        ]
        evidence = source_entries(lines)
        self.assertEqual(evidence[3], evidence[5])
        self.assertNotEqual(evidence[5], evidence[7])

    def test_fences_require_a_valid_closing_run(self):
        for token in ("\x60", "~"):
            with self.subTest(token=token):
                lines = [
                    "## Game Pillars",
                    "1. The player can predict the cost.",
                    token * 4 + "text",
                    token * 3,
                    "### Pillar Example",
                    "This example must never become evidence.",
                    token * 5 + " trailing commentary",
                    "### Pillar Example Two",
                    "This example also remains inside the fence.",
                    token * 5 + "   ",
                    "2. The player explores with visible clues.",
                ]
                evidence = source_entries(lines)
                self.assertEqual(set(evidence), {2, 11})
                self.assertNotEqual(evidence[2].identifier, evidence[11].identifier)

    def test_indented_code_and_list_continuation_have_distinct_boundaries(self):
        lines = [
            "## Game Pillars",
            "    A top-level code example.",
            "1. The player can predict the cost.",
            "   The maximum is visible.",
            "",
            "       This list-relative code example is excluded.",
            "   Continue the same pillar in original prose.",
            "2. The player explores with visible clues.",
        ]
        evidence = source_entries(lines)
        self.assertTrue({2, 6}.isdisjoint(evidence))
        self.assertEqual({evidence[line].identifier for line in (3, 4, 7)}, {"pillar:3"})
        self.assertEqual(evidence[8].identifier, "pillar:8")

    def test_inline_mechanic_labels_keep_body_offsets_and_headings_do_not_qualify(self):
        lines = [
            "## Mechanics",
            "翻牌机制：玩家翻牌后看到代价。",
            "预览机制",
            "### 选择机制",
            "扣款机制：",
            "",
            "### Flip mechanic: Reveal the exact cost.",
        ]
        evidence = source_entries(lines)
        self.assertEqual(set(evidence), {2, 7})
        for number, text in ((2, "玩家翻牌后看到代价。"), (7, "Reveal the exact cost.")):
            self.assertEqual(evidence[number].kind, "mechanic")
            self.assertEqual(lines[number - 1][evidence[number].body_start:], text)

    def test_quoted_fences_and_multiline_comments_leave_original_prose(self):
        for quote in ("> ", "> > "):
            with self.subTest(quote=quote):
                lines = [
                    "## Mechanics",
                    quote + "````example <!--",
                    quote + "```",
                    quote + "Pay a fictional cost in this example.",
                    quote + "````",
                    quote + "The player can preview the cost.",
                    "<!-- Withdrawn draft",
                    "The player loses an imaginary reward.",
                    "--> <!-- A second cancelled example",
                    "The player can confirm the imaginary reward.",
                    "-->",
                    "The player confirms the actual cost.",
                ]
                evidence = source_entries(lines)
                self.assertEqual(set(evidence), {6, 12})
                self.assertEqual(dict(narrative_lines(lines))[6], quote + "The player can preview the cost.")

    def test_unclosed_quoted_fence_ends_with_the_quote(self):
        lines = ["## Mechanics", "> ~~~example", "> No rule here.", "Only the actual confirmed action qualifies."]
        self.assertEqual(set(source_entries(lines)), {4})

    def test_unknown_list_labels_need_actual_body_text(self):
        lines = [
            "## Mechanics",
            "- **Trigger:**",
            "- Trigger:",
            "- **Trigger**:",
            "- **Trigger:** Pay one salt coin.",
            "- Signal: Open the route map.",
            "Use a clock to time the voyage: three minutes are available.",
        ]
        evidence = source_entries(lines)
        self.assertEqual(set(evidence), {5, 6, 7})
        for number, body in ((5, "Pay one salt coin."), (6, "Open the route map."), (7, lines[6])):
            self.assertEqual(lines[number - 1][evidence[number].body_start:], body)
