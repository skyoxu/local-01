"""Verify exact mechanics source alignment and rule fields (AD-1, AD-4, ADR-0032)."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from test_mechanics import GDD, SOURCE, TASK, native_result, reference
from workbench.gds_sources import DesignInput
from workbench.mechanics import MechanicSource
from workbench.native import NativeOutcome
from workbench.paths import ProjectError


class MechanicsProjectionTests(unittest.TestCase):
    @staticmethod
    def source(text=GDD):
        original = text.encode("utf-16")
        return MechanicSource(SOURCE, 2, DesignInput("loot.txt", original, "utf-16-le", text))

    def test_explicit_alignment_in_original_code_points_and_quantity_identity(self):
        source = self.source()
        projection = source.project(TASK, json.dumps(native_result(SOURCE)))
        self.assertEqual([item["id"] for item in projection["mechanisms"]], ["loot", "map"])
        facts = {item["id"]: item for item in projection["mechanisms"][0]["facts"]}
        trigger = facts["trigger"]["sources"][0]
        self.assertEqual(trigger["start"], GDD.index("按 E"))
        self.assertEqual((trigger["line"], trigger["paragraph"], trigger["revision"]), (3, 2, 2))
        self.assertEqual(trigger["line_text"], "𠮷按 E 拾取战利品。")
        self.assertEqual((trigger["sha256"], trigger["offset_unit"]),
                         (sha256(source.document.original).hexdigest(), "unicode_code_point"))
        for fact in facts.values():
            for ref in fact["sources"]:
                self.assertEqual(GDD[ref["start"]:ref["end"]], ref["excerpt"])
        self.assertEqual(facts["cap"]["quantity_id"], facts["feedback"]["quantity_id"])
        self.assertEqual(facts["overflow"]["status"], "open")
        self.assertEqual(facts["overflow"]["sources"], [])
        self.assertEqual(facts["early"]["status"], "inferred")
        self.assertEqual(projection["records"], [])

    def test_han_aliases_are_stable_preserve_labels_and_require_exact_references(self):
        raw = native_result(SOURCE)
        group = raw["mechanisms"][0]
        group["id"] = "拾取"
        group["facts"][2]["id"] = "物品上限"
        group["facts"][3]["depends_on"] = ["物品上限"]
        raw["quantities"][0]["id"] = "背包容量"
        for item in group["facts"]:
            if item["quantity_id"]:
                item["quantity_id"] = "背包容量"
        result = self.source().project(TASK, json.dumps(raw))
        self.assertEqual(result, self.source().project(TASK, json.dumps(raw)))
        quantity, = result["quantities"]
        self.assertEqual(quantity["label"], "背包容量")
        self.assertTrue(quantity["id"].startswith("qty_"))
        facts = result["mechanisms"][0]["facts"]
        self.assertEqual(facts[3]["depends_on"], [facts[2]["id"]])
        self.assertEqual(facts[2]["quantity_id"], quantity["id"])
        for bad in ("无此参数", quantity["id"], "capacity"):
            group["facts"][2]["quantity_id"] = bad
            with self.assertRaises(NativeOutcome):
                self.source().project(TASK, json.dumps(raw))

    def test_ambiguous_invented_foreign_wrong_line_or_unverified_facts_are_rejected(self):
        raw = native_result(SOURCE)
        changes = (
            {"quote": "按 F"}, {"line": 1}, {"line": True}, {"source_id": "b" * 64}, {"start": 2},
        )
        for fields in changes:
            with self.subTest(fields=fields), self.assertRaises(NativeOutcome) as raised:
                changed = deepcopy(raw)
                changed["mechanisms"][0]["facts"][0]["source_refs"][0].update(fields)
                self.source().project(TASK, json.dumps(changed))
            self.assertEqual(raised.exception.diagnostic, "invalid_mechanics_result")
        for changed in ({"detail": {"untrusted": "Invented detail"}}, {"depends_on": ["missing"]}, {"depends_on": ["trigger"]},
                        {"quantity_id": "unknown"}, {"source_refs": []}):
            with self.subTest(changed=changed), self.assertRaises(NativeOutcome):
                broken = deepcopy(raw)
                broken["mechanisms"][0]["facts"][0].update(changed)
                self.source().project(TASK, json.dumps(broken))
        with self.assertRaises(NativeOutcome):
            self.source(GDD.replace("按 E", "按 E 或按 E")).project(TASK, json.dumps(raw))
        with self.assertRaises(NativeOutcome):
            self.source().project(TASK, '{"mechanisms":[],"mechanisms":[],"quantities":[]}')
        with self.assertRaisesRegex(ProjectError, "128 KiB"):
            self.source("x" * (129 * 1024)).prompt("")

    def test_inferred_amount_needs_a_matching_cited_claim(self):
        raw = native_result(SOURCE)
        facts = raw["mechanisms"][0]["facts"]
        facts[-1]["source_refs"] = facts[2]["source_refs"]
        for claim in ("冷却为 10 秒", "等待十秒", "背包最多放十二件", "Delay 10 seconds", "上限两百",
                      "等待一秒", "增加半小时", "消耗三枚金币", "限制为五", "等待陆回合", "下一步扣除两点"):
            with self.subTest(claim=claim):
                facts[-1]["detail"] = claim
                fact = self.source().project(TASK, json.dumps(raw))["mechanisms"][0]["facts"][-1]
                self.assertEqual(fact["status"], "open")
                self.assertNotIn(claim, fact["detail"])
        facts[-1]["detail"] = "背包最多放 10 件"
        fact = self.source().project(TASK, json.dumps(raw))["mechanisms"][0]["facts"][-1]
        self.assertEqual(fact["status"], "inferred")

    def test_words_containing_numeral_characters_do_not_become_open_amounts(self):
        raw = native_result(SOURCE)
        for phrase in ("参与", "陆地", "下一步", "可能需要参与陆地的下一步探索", "可能需要先登陸港口"):
            with self.subTest(phrase=phrase):
                raw["mechanisms"][0]["facts"][-1]["detail"] = phrase
                fact = self.source().project(TASK, json.dumps(raw))["mechanisms"][0]["facts"][-1]
                self.assertEqual((fact["status"], fact["detail"]), ("inferred", phrase))

    def test_generated_open_details_require_a_question_ending(self):
        raw = native_result(SOURCE)
        overflow = next(fact for fact in raw["mechanisms"][0]["facts"] if fact["id"] == "overflow")
        source = self.source()
        for detail in ("销毁多出的战利品。", "要销毁吗？销毁。", "？"):
            with self.subTest(detail=detail), self.assertRaises(NativeOutcome):
                overflow["detail"] = detail
                source.project(TASK, json.dumps(raw))
        for detail in ("多出的战利品怎么处理？", "What happens to the extra loot? ", "ما مصير العناصر الزائدة؟"):
            with self.subTest(detail=detail):
                overflow["detail"] = detail
                result = source.project(TASK, json.dumps(raw))
                self.assertEqual(result["mechanisms"][0]["facts"][4]["detail"], detail)

    def test_rule_row_is_retained_with_individual_quotes(self):
        text = ("Rules\r\n| Row | Condition | Single Result |\r\n|---|---|---|\r\n"
                "| M1 | TITLE, Start is selected, and RT-NAV N4 | Execute RT-INIT |\r\n")
        source = self.source(text)
        item = native_result(SOURCE)["mechanisms"][0]
        item.update(id="M1", facts=item["facts"][:2])
        item["facts"][0]["source_refs"] = [reference(4, "RT-NAV N4", SOURCE)]
        item["facts"][1]["source_refs"] = [reference(4, "Execute RT-INIT", SOURCE)]
        item["facts"].append({**item["facts"][0], "id": "mode-state", "kind": "condition",
                              "source_refs": [reference(4, quote, SOURCE) for quote in ("TITLE", "Start is selected")]})
        result = source.project(TASK, json.dumps({"mechanisms": [item], "quantities": []}), "M1")
        self.assertEqual(result["mechanisms"][0]["id"], "M1")
        self.assertEqual(result["input_scope"], {"kind": "table_row", "row_id": "M1", "line": 4})
        self.assertEqual(result["mechanisms"][0]["facts"][1]["sources"][0]["excerpt"], "Execute RT-INIT")
        for field, refs in (
            (0, [reference(2, "Condition", SOURCE)]),
            (0, [reference(4, "Start is selected", SOURCE)]),
            (0, [reference(4, "M1", SOURCE)]),
            (1, [reference(4, "RT-INIT", SOURCE)]),
            (1, [reference(4, "RT-NAV N4", SOURCE)]),
            (1, [reference(4, "Execute RT-INIT", SOURCE), reference(2, "Single Result", SOURCE)]),
            (2, [reference(4, quote, SOURCE) for quote in ("TITLE", "Start is selected", "RT-NAV N4")]),
        ):
            with self.subTest(field=field, refs=refs), self.assertRaises(NativeOutcome):
                mutation = deepcopy(item)
                mutation["facts"][field]["source_refs"] = refs
                source.project(TASK, json.dumps({"mechanisms": [mutation], "quantities": []}), "M1")
        for field, kind in ((0, "condition"), (1, "feedback")):
            mutation = deepcopy(item)
            mutation["facts"][field]["kind"] = kind
            with self.assertRaises(NativeOutcome):
                source.project(TASK, json.dumps({"mechanisms": [mutation], "quantities": []}), "M1")

    def test_duplicate_action_is_rejected_but_competing_quantities_are_advisory(self):
        raw = native_result(SOURCE)
        duplicate = deepcopy(raw["mechanisms"][0]["facts"][0])
        duplicate["id"] = "second-trigger"
        raw["mechanisms"][1]["facts"].append(duplicate)
        with self.assertRaises(NativeOutcome):
            self.source().project(TASK, json.dumps(raw))
        raw = native_result(SOURCE)
        authority = deepcopy(raw["mechanisms"][0]["facts"][2])
        authority.update(id="renamed-cap", quantity_id="second-cap")
        authority["source_refs"] = [reference(5, "10 件", SOURCE)]
        raw["quantities"].append({"id": "second-cap", "label": "储物格容量"})
        raw["mechanisms"][0]["facts"].append(authority)
        result = self.source().project(TASK, json.dumps(raw))
        self.assertEqual(result["quantity_warnings"], ["cap", "renamed-cap"])
        self.assertEqual(len(result["quantities"]), 2)
