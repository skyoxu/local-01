"""Assert exact row roles and scoped overlap rules for extraction (AD-4)."""

from copy import deepcopy
import json
import unittest

from test_mechanics import GDD, SOURCE, TASK, native_result, reference
from workbench.gds_sources import DesignInput
from workbench.mechanics import MechanicSource
from workbench.native import NativeOutcome
from workbench.paths import ProjectError


def project(text, raw):
    source = MechanicSource(SOURCE, 2, DesignInput("rules.txt", text.encode(), "utf-8", text))
    return source.project(TASK, json.dumps(raw))


class RowAuthorityTests(unittest.TestCase):
    def test_overlapping_action_ranges_are_not_two_mechanisms(self):
        raw = native_result(SOURCE)
        duplicate = deepcopy(raw["mechanisms"][0]["facts"][0])
        duplicate.update(id="expanded-trigger", source_refs=[reference(3, "按 E 拾取", SOURCE)])
        raw["mechanisms"][1]["facts"].append(duplicate)
        with self.assertRaises(NativeOutcome):
            project(GDD, raw)
        raw["mechanisms"][1]["facts"].pop()
        self.assertEqual(len(project(GDD, raw)["mechanisms"]), 2)

    def test_equivalent_decimal_authority_does_not_split_one_paragraph_or_merge_distinct_scopes(self):
        first = "背包最多放 10 件"
        second = "背包最多放 １０.０ 件"
        template = native_result(SOURCE)["mechanisms"][0]["facts"][2]
        a = {**template, "source_refs": [reference(1, first, SOURCE)]}
        b = {**template, "id": "other-cap", "quantity_id": "other",
             "source_refs": [reference(2, second, SOURCE)]}
        raw = {"mechanisms": [{"id": "inventory", "title": "背包", "facts": [a, b]}],
               "quantities": [{"id": "capacity", "label": "容量"}, {"id": "other", "label": "别名"}]}
        warned = project(first + "\r\n" + second, raw)
        self.assertEqual(warned["quantity_warnings"], ["cap", "other-cap"])
        a["source_refs"][0]["line"] = 2
        b["source_refs"][0]["line"] = 5
        resolved = project("## 东仓库\r\n" + first + "\r\n\r\n## 西仓库\r\n" + second, raw)
        self.assertNotIn("quantity_warnings", resolved)
        self.assertEqual([entry["id"] for entry in resolved["quantities"]], ["capacity", "other"])
        self.assertEqual(resolved["mechanisms"][0]["facts"][1]["sources"][0]["excerpt"], second)

    def test_repeated_exact_action_in_one_scope_is_rejected_but_distinct_sections_stay_separate(self):
        line = "Press E to open the door."
        trigger = native_result(SOURCE)["mechanisms"][0]["facts"][0]
        first = {**trigger, "source_refs": [reference(2, "Press E", SOURCE)]}
        second = {**trigger, "id": "second", "source_refs": [reference(4, "Press E", SOURCE)]}
        raw = {"mechanisms": [{"id": "one", "title": "Open door", "facts": [first]},
                              {"id": "two", "title": "Open door", "facts": [second]}], "quantities": []}
        with self.assertRaises(NativeOutcome):
            project("## Hall\r\n" + line + "\r\n\r\n" + line, raw)
        second["source_refs"][0]["line"] = 5
        self.assertEqual(len(project("## West\r\n" + line + "\r\n\r\n## East\r\n" + line, raw)["mechanisms"]), 2)

    def test_duplicate_row_id_dispatch_requires_an_exact_locator(self):
        table = "| Row | Condition | Result |\r\n| --- | --- | --- |\r\n"
        text = table + "| M1 | North | Open north gate |\r\n\r\n" + table + "| M1 | South | Open south gate |"
        source = MechanicSource(SOURCE, 2, DesignInput("rules.txt", text.encode(), "utf-8", text))
        with self.assertRaisesRegex(ProjectError, "M1@3, M1@7"):
            source.prompt("M1")
        with self.assertRaises(ProjectError):
            source.prompt("M1@5")
        request = json.loads(source.prompt("M1@7").split("\n", 1)[1])
        self.assertEqual(request["input_scope"], {"kind": "table_row", "row_id": "M1", "line": 7})
        self.assertNotIn("Open north gate", json.dumps(request))

    def test_optional_border_pipes_keep_the_final_field_and_its_offset(self):
        for prefix, suffix in (("", ""), ("| ", ""), ("", " |"), ("| ", " |")):
            with self.subTest(prefix=prefix, suffix=suffix):
                text = "\r\n".join(prefix + line + suffix for line in (
                    "Row | Trigger | Result", "--- | --- | ---", "R1 | Press E | Open the gate"
                ))
                source = MechanicSource(SOURCE, 2, DesignInput("rules.txt", text.encode(), "utf-8", text))
                first, second = native_result(SOURCE)["mechanisms"][0]["facts"][:2]
                first["source_refs"] = [reference(3, "Press E", SOURCE)]
                second["source_refs"] = [reference(3, "Open the gate", SOURCE)]
                raw = {"mechanisms": [{"id": "R1", "title": "Gate", "facts": [first, second]}], "quantities": []}
                result = source.project(TASK, json.dumps(raw), "R1")
                citation = result["mechanisms"][0]["facts"][1]["sources"][0]
                self.assertEqual(text[citation["start"]:citation["end"]], "Open the gate")
                second["kind"] = "feedback"
                with self.assertRaises(NativeOutcome):
                    source.project(TASK, json.dumps(raw), "R1")

    def test_plain_text_explicit_scope_separates_repeated_operations(self):
        trigger = native_result(SOURCE)["mechanisms"][0]["facts"][0]
        first = {**trigger, "source_refs": [reference(2, "按 E", SOURCE)]}
        second = {**trigger, "id": "second", "source_refs": [reference(5, "按 E", SOURCE)]}
        raw = {"mechanisms": [{"id": "one", "title": "开门", "facts": [first]},
                              {"id": "two", "title": "开门", "facts": [second]}], "quantities": []}
        text = "仅适用于东仓库。\r\n按 E 打开入口。\r\n\r\n仅适用于西仓库。\r\n按 E 打开入口。"
        self.assertEqual(len(project(text, raw)["mechanisms"]), 2)
        with self.assertRaises(NativeOutcome):
            project(text.replace("西仓库", "东仓库"), raw)

    def test_plain_text_mode_captions_distinguish_explicit_scopes(self):
        trigger = native_result(SOURCE)["mechanisms"][0]["facts"][0]
        first = {**trigger, "source_refs": [reference(2, "按 E", SOURCE)]}
        second = {**trigger, "id": "second", "source_refs": [reference(6, "按 E", SOURCE)]}
        raw = {"mechanisms": [{"id": "one", "title": "开门", "facts": [first]},
                              {"id": "two", "title": "开门", "facts": [second]}], "quantities": []}
        for one, other, same in (
            ("Combat mode", "Exploration mode", "Mode: Combat"),
            ("战斗模式", "探索模式", "模式：战斗"),
        ):
            with self.subTest(caption=one):
                text = f"{one}\r\n按 E 打开入口。\r\n\r\n{other}\r\n\r\n按 E 打开入口。"
                self.assertEqual(len(project(text, raw)["mechanisms"]), 2)
                with self.assertRaises(NativeOutcome):
                    project(text.replace(other, same), raw)
