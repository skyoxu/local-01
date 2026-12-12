import unittest

from workbench.gds_sources import DesignInput
from workbench.rule_check_dbt import inspect_dbt
from workbench.rule_check_documents import SourceDocument


def check(text):
    input = DesignInput("gdd.md", text.encode("utf-8"), "utf-8", text)
    return inspect_dbt([SourceDocument("draft", input)])


HEADER = (
    "# GDD\n## DBT\n"
    "| 参数 | 作用域 | 类型 | 数值 | 单位 |\n"
    "| --- | --- | --- | --- | --- |\n"
)


class ReferenceChecks(unittest.TestCase):
    def test_compares_costs_in_scope_and_points_to_the_two_occurrences(self):
        text = HEADER + (
            "| 船票 | 雾港 | 权威 | 2 | 金币 |\n"
            "| 船票 | 雾港 | 消费 | 3 | 金币 |\n"
            "| 船票 | 钟楼 | 权威 | 3 | 金币 |\n"
            "| 船票 | 钟楼 | 消费 | 3.0 | 金币 |\n"
        )
        report = check(text)
        self.assertEqual("issue", report["status"])
        conflict, match = report["findings"]
        self.assertEqual(("雾港", "2", "3"), (conflict["scope"], conflict["expected"], conflict["actual"]))
        self.assertEqual("dbt_value_match", match["code"])
        for ref in conflict["sources"]:
            self.assertEqual(ref["excerpt"], text[ref["start"]:ref["end"]])
        self.assertEqual([5, 6], [ref["line"] for ref in conflict["sources"]])

    def test_scope_unit_or_missing_authority_remains_unresolved(self):
        for rows, code in (
            ("| Cost | Shop | authority | 2 | coins |\n| Cost | Shop | consumer | 3 | credits |\n",
             "dbt_unit_ambiguous"),
            ("| Charge | Relay | authority | 2 | mWh |\n| Charge | Relay | consumer | 2 | MWh |\n",
             "dbt_unit_ambiguous"),
            ("| Cost | Shop | consumer | 3 | coins |\n", "missing_dbt_authority"),
            ("| Cost | Shop | authority | 2 | coins |\n| Cost | | consumer | 3 | coins |\n",
             "ambiguous_dbt_scope"),
        ):
            with self.subTest(code=code):
                report = check(HEADER + rows)
                self.assertEqual("pending", report["status"])
                self.assertIn(code, [item["code"] for item in report["findings"]])

    def test_ambiguous_consumer_is_limited_to_its_declared_scope(self):
        result = check(HEADER + (
            "| Ticket | Harbor | authority | 2 | coins |\n"
            "| Ticket | Harbor | consumer | 3 | |\n"
            "| Ticket | Tower | authority | 7 | coins |\n"
            "| Ticket | Tower | consumer | 7 | coins |\n"
        ))
        tower = [item for item in result["findings"] if item.get("scope") == "tower"]
        self.assertEqual(["dbt_value_match"], [item["code"] for item in tower])
        self.assertEqual("pending", result["status"])

    def test_optional_table_edges_and_malformed_scope_keep_incompatible_proofs_separate(self):
        result = check(
            "# GDD\n## DBT\nID | Scope | Role | Value | Unit\n--- | --- | --- | --- | ---\n"
            "Ticket | Harbor | Authority | 2 | coins\nTicket | Harbor | Authority | 7\n"
            "Ticket | Tower | Authority | 5 | coins\nTicket | Tower | Consumer | 5 | coins\n"
        )
        self.assertEqual(["unresolved_dbt_entry", "ambiguous_dbt_scope", "dbt_value_match"],
                         [item["code"] for item in result["findings"]])
        self.assertEqual(["harbor", "harbor", "tower"], [item["scope"] for item in result["findings"]])
        unresolved = result["findings"][1]
        self.assertEqual([5, 6], [ref["line"] for ref in unresolved["sources"]])

    def test_native_shorthand_is_evidence_but_not_verified_authority(self):
        report = check(
            "# GDD\n## Data & Balance Tables\n### Supply\n"
            "| ID | Value |\n| --- | --- |\n| DBT-E04 | Supply clamp 0–10 |\n"
        )
        self.assertEqual("pending", report["status"])
        self.assertEqual("DBT-E04", report["table"]["rows"][0]["cells"][0])

    def test_explicit_exclusion_cannot_override_a_declared_table(self):
        self.assertEqual("not_applicable", check("# GDD\nG2: not applicable - No shared values.\n")["status"])
        self.assertEqual("pending", check(HEADER + "G2: not applicable - No shared values.\n")["status"])
