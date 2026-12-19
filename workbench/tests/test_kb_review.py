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
                     "背包满时不入包；改为寄存", "背包满时不入包，发送至邮箱"):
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

    def test_bounds_and_protocol(self):
        for line in ("", " ", "a"*1025, "flip;"*33):
            self.assertEqual(review(line, lambda _: self.fail())["status"], "invalid_request")
        self.assertEqual(review("flip", lambda _: dict(status="timeout")), dict(status="timeout"))
        def wrong(item):
            result = reference(item)
            result["items"].reverse()
            return result
        self.assertEqual(review("flip;pay", wrong)["status"], "invalid_result")
