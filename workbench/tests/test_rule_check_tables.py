import unittest

from workbench.gds_sources import DesignInput
from workbench.rule_check_dbt import inspect_dbt
from workbench.rule_check_documents import SourceDocument
from workbench.rule_check_led import inspect_led
from workbench.rule_check_required import matching_tables
from workbench.rule_check_rt import inspect_rt


class RuleTableBoundaries(unittest.TestCase):
    def test_declared_piped_header_and_data_need_no_markdown_divider(self):
        for inspect, title, header, rows, expected in (
            (inspect_dbt, "DBT", "ID | Scope | Role | Value | Unit", [
                "fare | harbor | authority | 2 | coins",
                "fare | harbor | consumer | 2 | coins",
            ], "dbt_value_match"),
            (inspect_rt, "RT", "Route | ID | Role | Condition | Action | State | Expected", [
                "bag | left | branch | x < 0 | Left | | |",
                "bag | right | branch | x ≥ 0 | Right | | |",
                "bag | low | scenario | | | x=-1 | left",
                "bag | high | scenario | | | x=0 | right",
            ], "rt_branch_match"),
            (inspect_led, "LED", "Calculation | ID | Role | Operation | Operand | Value | Unit", [
                "reward | start | start | | | 2 | coins",
                "reward | add | step | add | | 1 | coins",
                "reward | claim | claim | | | 3 | coins",
            ], "led_result_match"),
        ):
            with self.subTest(layer=title):
                text = "\n".join([f"## {title}", header, *rows, ""])
                document = SourceDocument("draft", DesignInput("rules.txt", text.encode("utf-8"), "utf-8", text))
                self.assertEqual([3], list(matching_tables(document, title)))
                report = inspect([document])
                self.assertEqual("pass", report["status"])
                projected = report["table"]["rows"]
                self.assertEqual(rows, [item["source"]["excerpt"] for item in projected])
                self.assertEqual(list(range(3, 3 + len(rows))), [item["source"]["line"] for item in projected])
                verified = next(item for item in report["findings"] if item["code"] == expected)
                for source in verified["sources"]:
                    self.assertEqual(source["excerpt"], text[source["start"]:source["end"]])

    def test_unmarked_pipe_prose_is_not_a_declared_rule_table(self):
        text = "# Design notes\nID | Scope | Role | Value | Unit\nDBT-cost | harbor | authority | 2 | coins\n"
        document = SourceDocument("draft", DesignInput("rules.txt", text.encode("utf-8"), "utf-8", text))
        report = inspect_dbt([document])
        self.assertEqual("pending", report["status"])
        self.assertEqual([], report["table"]["rows"])
