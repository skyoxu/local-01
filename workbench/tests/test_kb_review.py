"""ADR-0053. Contrast with the line, never with a convention or a model guess."""

from unittest import TestCase

from workbench.kb_review import actions, review, review_many


def reference(item):
    return dict(id=item["id"], status="batch", snapshot_id="fixed", items=[
        dict(id=part["id"], status="multiple", truncated=True, candidates=[
            dict(key="inventory.destroy_excess@0.1.0", title="销毁", comparison="different_effect",
                 question="untrusted", difference="untrusted", score=9999)])
        for part in item["items"]])


class Contrast(TestCase):
    def test_refusal_does_not_imply_destruction(self):
        line = "背包满时不入包。"
        result = review(line, reference)
        row, = result["items"]
        self.assertEqual(row["text"], line[:-1])
        self.assertEqual((row["status"], row["truncated"]), ("multiple", True))
        self.assertIn("销毁", row["difference"])
        self.assertIn("去向", row["question"])
        self.assertEqual(row["findings"], [])
        self.assertNotIn("untrusted", row["suggestion"])
        self.assertNotIn("销毁", row["suggestion"])
        self.assertIn("？", row["suggestion"])
        self.assertEqual(result["snapshot_id"], "fixed")

    def test_scope_and_negation(self):
        for line in ("背包满时不入包并销毁多余物品", "背包满时不入包，不销毁",
                     "背包满时不入包；改为寄存", "背包满时不入包，发送至邮箱",
                     "背包满时，多余奖励不入包，并销毁多余奖励"):
            row = review(line, reference)["items"][0]
            self.assertNotIn("去向", row["question"])
            self.assertEqual(row["findings"], [])

    def test_block_timing_and_cited_exception(self):
        result = review("格挡可以抵消伤害", reference)["items"][0]
        self.assertIn("何时", result["question"])
        self.assertNotIn("清零", result["suggestion"])
        for line in ("格挡跨回合保留", "格挡可以抵消伤害；格挡跨回合保留。",
                     "格挡不会在回合结束时清除", "格挡可以抵消伤害，并保留到下回合"):
            result = review(line, reference)["items"][0]
            self.assertNotIn("何时", result["question"])
            self.assertEqual(result["findings"], [])
        self.assertEqual(review("格挡跨回合保留？", reference)["items"][0]["findings"], [])

    def test_only_literal_coverage_gaps_with_original(self):
        excerpt = "格挡可以抵消伤害"
        line = excerpt + "；格挡跨回合保留。"
        rows = review(line, reference, excerpt)["items"]
        finding, = rows[1]["findings"]
        self.assertEqual(finding["kind"], "omission")
        self.assertEqual(finding["quote"], "格挡跨回合保留")
        self.assertEqual(rows[0]["findings"], [])
        self.assertFalse(any(x["findings"] for x in review(line, reference, line)["items"]))
        for text in ("格挡可以抵消伤害；格挡跨回合保留？", "格挡可以抵消伤害；不保证格挡跨回合保留"):
            self.assertFalse(any(x["findings"] for x in review(text, reference, excerpt)["items"]))

    def test_clipped_negation_requires_a_direct_quote(self):
        line = "多余奖励不得入包"
        row, = review(line, reference, "入包")["items"]
        self.assertEqual(row["findings"][0]["kind"], "conflict")
        self.assertEqual(row["findings"][0]["quote"], line)
        for citation in (line, "多余奖励", ""):
            self.assertEqual(review(line, reference, citation)["items"][0]["findings"], [])

    def test_distinct_actions_keep_indices_and_identical_repetitions(self):
        line = "背包满时，多余奖励不入包，并显示提示；格挡抵消伤害。"
        inputs = []
        def read(data):
            inputs.append(data)
            return reference(data)
        rows = review_many([(line, ""), ("格挡抵消伤害", "")], read)["items"]
        self.assertEqual([r["text"] for r in rows], ["背包满时，多余奖励不入包", "显示提示",
                                                    "格挡抵消伤害", "格挡抵消伤害"])
        self.assertEqual([r["row"] for r in rows], [0, 0, 0, 1])
        self.assertEqual(len(inputs), 1)
        self.assertEqual(len({r["id"] for r in rows}), 4)
        self.assertEqual(actions("Gain 2.5 gold and draw a card."), ["Gain 2.5 gold", "draw a card"])
        self.assertEqual(actions("支付盐币并翻牌"), ["支付盐币", "翻牌"])

    def test_innovative_rules_and_partial_failure(self):
        def read(item):
            result = reference(item)
            result["items"][0].update(status="zero_hit", candidates=[], truncated=False)
            result["items"][1] = dict(id=item["items"][1]["id"], status="invalid_request")
            return result
        rows = review("雾光可沿梦线折返；坠入记忆", read)["items"]
        self.assertEqual([r["status"] for r in rows], ["zero_hit", "invalid_request"])
        self.assertFalse(any(r["findings"] or r["suggestion"] for r in rows))
        self.assertEqual(rows[0]["text"], "雾光可沿梦线折返")

    def test_bilingual_negation_and_condition_clipping(self):
        for line, fragment, signal in [
            ("The player cannot double jump.", "double jump", "negation"),
            ("Do not spend energy while stunned.", "spend energy", "negation"),
            ("If there are no seeds, close the field.", "close the field", "scope"),
            ("Spawn a door only when the timer ends.", "Spawn a door", "scope"),
            ("玩家不可复制钥匙。", "复制钥匙", "negation"),
            ("当河面冻结时，角色可滑行。", "角色可滑行", "scope"),
            ("除非看守离开，否则不能取走地图。", "取走地图", "negation"),
        ]:
            row, = review(line, reference, fragment)["items"]
            finding, = row["findings"]
            self.assertEqual((finding["signal"], finding["basis"]), (signal, "source"))
            self.assertIn(finding["quote"], line)
            self.assertEqual(finding["excerpt"], fragment)
            self.assertEqual(review(line, reference, line)["items"][0]["findings"], [])

    def test_repeated_text_and_fully_cited_condition_are_not_errors(self):
        for line, fragment in [
            ("If it rains, move left.", "If it rains,\nmove left"),
            ("Draw a card when ready.", "Draw a card when ready"),
            ("A button moves the player.", "moves the player"),
            ("Cannot move left or move left.", "move left"),
            ("Can I not move left?", "move left"),
            ("Hold a knot here.", "here"),
            ("When full, take a coin.", "take a coin\nanother line"),
        ]:
            self.assertFalse(any(row["findings"] for row in review(line, reference, fragment)["items"]))

    def test_related_hits_do_not_force_interviews(self):
        def related(item):
            result = reference(item)
            row, = result["items"]
            row["candidates"][0]["comparison"] = "related"
            return result
        for lookup, origin in [(related, "none"), (reference, "candidate")]:
            row, = review("Move the stone", lookup)["items"]
            self.assertEqual(row["origin"], origin)
            self.assertEqual(bool(row["question"]), origin != "none")
            self.assertFalse(row["findings"])
        self.assertEqual(review("格挡抵消伤害", related)["items"][0]["origin"], "source")

    def test_action_split_keeps_attached_qualifiers(self):
        for line, signal in [("奖励不再销毁多余奖励", "negation"), ("当背包已满，销毁多余奖励", "scope")]:
            with self.subTest(line=line):
                self.assertEqual(actions(line), [line])
                row, = review(line, reference, "销毁多余奖励")["items"]
                self.assertEqual(row["findings"][0]["signal"], signal)
                self.assertEqual(row["findings"][0]["quote"], line)
                self.assertEqual(review(line, reference, line)["items"][0]["findings"], [])
        self.assertEqual(actions("支付盐币再翻牌"), ["支付盐币", "翻牌"])
        self.assertEqual(actions("当库存为空，显示提示，播放音效"), ["当库存为空，显示提示", "播放音效"])

    def test_unrelated_effects_do_not_answer_questions(self):
        for line, prompt in [("格挡可以抵消伤害；回合结束时清除中毒", "何时"),
                             ("背包满时不入包；格挡跨回合保留", "去向"),
                             ("格挡可以抵消伤害，回合结束时清除中毒", "何时"),
                             ("背包满时不入包；销毁陷阱", "去向")]:
            self.assertIn(prompt, review(line, reference)["items"][0]["question"], line)
        for line in ("格挡可以抵消伤害；回合结束时清除格挡", "格挡可以抵消伤害；回合结束时清除"):
            self.assertNotIn("何时", review(line, reference)["items"][0]["question"])

    def test_union_of_unique_excerpts_does_not_bridge_gaps_or_repeated_tokens(self):
        line = "格挡跨回合保留"
        for detail in ("格挡\n跨回合保留", "回合保留\n格挡跨回合", "格挡\n跨回合\n保留"):
            self.assertEqual(review(line, reference, detail)["items"][0]["findings"], [])
        for detail in ("格挡\n保留", "格挡\n格挡\n保留"):
            self.assertEqual(review(line, reference, detail)["items"][0]["findings"][0]["signal"], "effect")
        rows = review(line + "；保留", reference, "格挡跨回合\n保留")["items"]
        self.assertEqual(rows[0]["findings"][0]["signal"], "effect")
        self.assertFalse(any(r["findings"] for r in review(line+"；"+line, reference, "格挡")["items"]))
        self.assertEqual(review("当背包已满，销毁多余奖励", reference,
                                "当背包\n已满\n销毁多余奖励")["items"][0]["findings"], [])

    def test_bounds_and_protocol(self):
        for line in ("", " ", "a"*1025, "flip;"*33):
            self.assertEqual(review(line, lambda _: self.fail())["status"], "invalid_request")
        self.assertEqual(review("flip", lambda _: dict(status="timeout")), dict(status="timeout"))
        def wrong(item):
            result = reference(item)
            result["items"].reverse()
            return result
        self.assertEqual(review("flip;pay", wrong)["status"], "invalid_result")
