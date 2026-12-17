import tempfile
import unittest
from pathlib import Path

from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.rule_checks import run, view
from workbench.tests.test_rule_check_led import CAPACITY, HEADER


_DBT = (
    "## DBT\n| ID | Scope | Role | Value | Unit |\n| --- | --- | --- | --- | --- |\n"
    "| fare | harbor | authority | 2 | coins |\n| fare | harbor | consumer | 2 | coins |\n"
    "| fare | tower | authority | 4 | coins |\n| fare | tower | consumer | 4 | coins |\n"
)
_RT = "## Verification\nG3: not applicable - This page has no ordered branches.\n"
_TEXT = HEADER + CAPACITY.replace("到账 | 原稿 | | | 3", "到账 | 原稿 | | | 1") + _DBT + _RT


class CheckLineageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.index = ProjectIndex(Path(directory.name), "workspace")
        self.name = "Project"
        self.id = self.index.create(self.name)["project"]["id"]
        self.scope = ("workspace", self.id)
        self.source = self.submit("initial", _TEXT, 0)["design_inputs"][-1]

    def submit(self, operation, text, base, *, filename="design.txt", parent=None):
        content = IntakeContent.txt(filename, text.encode("utf-8"))
        submission = IntakeSubmission(operation, base, content, parent)
        return self.index.submit_intake(self.name, self.id, submission, include_design_inputs=True)

    def params(self, source):
        return {"name": self.name, "project_id": self.id, "source_id": source["id"],
                "source_revision": source["revision"]}

    def check(self, source, operation, base):
        request = {**self.params(source), "operation_id": operation, "base_revision": base}
        return run(self.index, self.scope, request)

    def test_refresh_executes_all_inspectors_again_without_issuing_another_receipt(self):
        # ADR-0032. A repeated observation runs every rule against the selected original.
        from contextlib import ExitStack
        from unittest.mock import patch
        from workbench import rule_checks
        original = self.check(self.source, "check", 1)
        with ExitStack() as stack:
            checks = [stack.enter_context(patch.object(rule_checks, key, wraps=getattr(rule_checks, key)))
                      for key in ("inspect_structure", "inspect_dbt", "inspect_rt", "inspect_led")]
            for expected in (1, 2):
                result = view(self.index, self.scope, self.params(self.source))
                self.assertEqual([expected] * 4, [check.call_count for check in checks])
                self.assertEqual([original["result_id"]], [r["result_id"] for r in result["history"]])
                self.assertEqual(original["layers"], result["layers"])

    def test_selective_recheck_carries_unrelated_layer_and_preserves_original_receipt(self):
        original = self.check(self.source, "check", 1)
        self.assertEqual({"passed": 3, "applicable": 3, "unknown": 0}, original["counts"])
        new_text = _TEXT.replace("10 | 件", "11 | 件")
        successor = self.submit("edit", new_text, 1, parent=self.source["id"], filename="edited.txt")["design_inputs"][-1]
        after = view(self.index, self.scope, self.params(successor))
        self.assertEqual(["pass", "pass", "not_applicable", "stale"],
                         [after["layers"][key]["status"] for key in ("G1", "G2", "G3", "G4")])
        self.assertEqual(2, after["counts"]["passed"])
        self.assertEqual(original["result_id"], after["layers"]["G2"]["evidence_origin"]["result_id"])
        sources = after["layers"]["G2"]["findings"][0]["sources"]
        self.assertTrue(all(ref["name"] == "edited.txt" for ref in sources))
        self.assertTrue(all(new_text[ref["start"]:ref["end"]] == ref["excerpt"] for ref in sources))
        self.assertEqual(2, after["project_revision"])
        self.assertEqual(2, after["source"]["revision"])
        archived = view(self.index, self.scope, self.params(self.source))
        self.assertEqual("historical", archived["source_status"])
        self.assertEqual(0, archived["counts"]["passed"])
        self.assertEqual([original], archived["history"])
        self.assertEqual(original, self.check(self.source, "check", 1))
        self.assertEqual("issue", self.check(successor, "recheck", 2)["layers"]["G4"]["status"])

    def test_changed_scope_retains_independent_finding_without_layer_green(self):
        self.check(self.source, "check", 1)
        successor = self.submit("edit", _TEXT.replace("fare | harbor | consumer | 2", "fare | harbor | consumer | 3"),
                                1, parent=self.source["id"])["design_inputs"][-1]
        evidence = view(self.index, self.scope, self.params(successor))
        self.assertEqual("stale", evidence["layers"]["G2"]["status"])
        findings = {item["scope"]: item for item in evidence["layers"]["G2"]["findings"]}
        self.assertEqual("pass", findings["tower"]["status"])
        self.assertIsNotNone(findings["tower"]["evidence_origin"])
        self.assertEqual("issue", findings["harbor"]["status"])
        self.assertEqual(2, evidence["counts"]["passed"])

    def test_dbt_edit_invalidates_exact_calculation_and_preserves_other_scopes(self):
        rules = _TEXT.replace("| 上限 | 输入 | | | 10 | 件", "| 上限 | 输入 | | DBT:limit@harbor | | 件")
        rules = rules.replace("| fare | harbor | authority", "| limit | harbor | authority | 10 | 件 |\n| fare | harbor | authority")
        source = self.submit("linked", rules, 1)["design_inputs"][-1]
        initial = self.check(source, "check-linked", 2)
        self.assertEqual("pass", initial["layers"]["G4"]["status"])
        updated = rules.replace("| limit | harbor | authority | 10", "| limit | harbor | authority | 11")
        source = self.submit("change-authority", updated, 2, parent=source["id"])["design_inputs"][-1]
        result = view(self.index, self.scope, self.params(source))
        self.assertEqual("stale", result["layers"]["G2"]["status"])
        self.assertEqual("stale", result["layers"]["G4"]["status"])
        self.assertTrue(any(item.get("scope") == "tower" and item["status"] == "pass"
                            for item in result["layers"]["G2"]["findings"]))
        actual = self.check(source, "recheck-linked", 3)
        self.assertEqual("2", actual["layers"]["G4"]["findings"][0]["computed"])

    def test_historical_and_wrong_project_sources_cannot_publish_new_current_checks(self):
        self.check(self.source, "check", 1)
        successor = self.submit("edit", _TEXT, 1)["design_inputs"][-1]
        other = self.index.create("Other")["project"]["id"]
        with self.assertRaisesRegex(ProjectError, "current GDD"):
            self.check(self.source, "fresh", 2)
        with self.assertRaisesRegex(ProjectError, "this project"):
            body = {**self.params(successor), "name": "Other", "project_id": other,
                    "operation_id": "wrong", "base_revision": 0}
            run(self.index, ("workspace", other), body)
        with self.assertRaisesRegex(ProjectError, "belongs to another check"):
            self.check(successor, "check", 2)
        archived = view(self.index, self.scope, self.params(self.source))
        self.assertEqual(1, len(archived["history"]))

    def test_newly_applicable_layer_changes_the_denominator_before_recheck(self):
        self.check(self.source, "check", 1)
        successor = self.submit("edit", _TEXT.replace(_RT, "## RT\n"), 1, parent=self.source["id"])["design_inputs"][-1]
        evidence = view(self.index, self.scope, self.params(successor))
        self.assertEqual("stale", evidence["layers"]["G3"]["status"])
        self.assertEqual("applicable", evidence["layers"]["G3"]["applicability"])
        self.assertEqual({"passed": 3, "applicable": 4, "unknown": 0}, evidence["counts"])

    def test_same_name_same_bytes_without_a_parent_need_independent_checks(self):
        previous = self.check(self.source, "original", 1)
        self.assertEqual(previous["counts"]["passed"], 3)
        new = self.submit("independent", _TEXT, 1)["design_inputs"][-1]
        evidence = view(self.index, self.scope, self.params(new))
        self.assertEqual(evidence["counts"]["passed"], 0)
        self.assertEqual(evidence["history"], [])
        self.assertEqual({layer["status"] for layer in evidence["layers"].values()}, {"pending"})
        self.assertEqual(self.check(self.source, "original", 1), previous)
        self.assertEqual(view(self.index, self.scope, self.params(self.source))["history"], [previous])
        self.assertEqual(self.check(new, "fresh", 2)["counts"]["passed"], 3)

    def test_additional_chat_changes_project_revision_but_not_gdd_revision(self):
        self.check(self.source, "check", 1)
        submission = IntakeSubmission("note", 1, IntakeContent.chat("Project note."))
        self.index.submit_intake(self.name, self.id, submission)
        evidence = view(self.index, self.scope, self.params(self.source))
        self.assertEqual((2, 1, 3), (evidence["project_revision"], evidence["source"]["revision"],
                                     evidence["counts"]["passed"]))
