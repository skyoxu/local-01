"""Check genuine pinned GDD companion structure and file-only evidence (AD-4)."""

import json
import unittest

from workbench.gds_registry import GDSRegistry
from workbench.gds_sources import DesignInput
from workbench.gds_validation import CHECKLIST, REPORT, validation_report
from workbench.gds_workflow import WorkflowRun
from workbench.native import NativeOutcome


TASK = {"workspace_id": "workspace", "project_id": "project", "task_id": "task",
        "operation_id": "attempt", "base_revision": 1, "gds": {"source_id": "immutable"}}
CHECKS = b"- **Q-1. Information density.** The GDD is specific.\n- **G-1. Genre compliance.** Confirm scope.\n"
TEXT = "# Test\r\nWin after three ships arrive.\r\n"


def run(workflow_id="gds-gdd", mode="validate"):
    return WorkflowRun(GDSRegistry.require(workflow_id), {CHECKLIST: CHECKS}, mode,
                       "Administrative request: suggest invented mechanics.", (DesignInput("gdd.md", TEXT.encode(),
                       "utf-8", TEXT),), {"step": "SKILL.md", "question": "", "choices": []}, 1)


class ValidationTests(unittest.TestCase):
    def test_native_findings_render_a_verified_report_and_preserve_source(self):
        workflow = run()
        sources = workflow.evidence_sources(TASK, "Add an unconfirmed fact.")
        self.assertEqual([source["kind"] for source in sources], ["design_file"])
        ref = {"source_id": sources[0]["source_id"], "line": 2, "quote": "Win after three ships arrive."}
        details = {"synthesis": "The selected draft has a concrete win condition.",
                   "findings": [{"id": "Q-1", "status": "pass", "severity": "low", "location": ref,
                                 "note": "The explicit win condition names the required number of ships.",
                                 "suggested_fix": ""}]}
        output = {"state": "completed", "step": "SKILL.md", "question": "", "choices": [], "artifacts": [], "records": [],
                  "validation": details}
        _, result, artifacts = workflow.parse_result(TASK, "Check", json.dumps(output))
        self.assertEqual(artifacts[0][0], REPORT)
        self.assertIn("### [PASS] Q-1 — Information density _(severity: low)_", artifacts[0][1])
        self.assertIn("1 pass · 0 warn", artifacts[0][1])
        self.assertIn("**Grade:** Incomplete", artifacts[0][1])
        self.assertIn("1 of 2 checklist items assessed. Unassessed: G-1.", artifacts[0][1])
        all_findings = [*details["findings"], {**details["findings"][0], "id": "G-1", "status": "n/a"}]
        complete, _ = validation_report(CHECKS.decode(), sources, {**details, "findings": all_findings})
        self.assertIn("2 of 2 checklist items assessed.", complete)
        self.assertIn("**Grade:** Excellent", complete)
        location = result["validation_findings"][0]["location"]
        self.assertEqual(TEXT[location["start"]:location["end"]], ref["quote"])
        for invalid in ({"id": "Q-99"}, {"status": "yes"}, {"severity": "serious"},
                        {"location": {**ref, "line": 3}}, {"location": {**ref, "source_id": "foreign"}}):
            with self.subTest(invalid=invalid), self.assertRaises((ValueError, KeyError)):
                finding = {**details["findings"][0], **invalid}
                validation_report(CHECKS.decode(), sources, {**details, "findings": [finding]})
        for invalid in ({"artifacts": [{"name": REPORT, "markdown": "# Looks fine"}]},
                        {"validation": {"synthesis": "Looks fine", "findings": []}}):
            with self.subTest(invalid=invalid), self.assertRaises(NativeOutcome):
                workflow.parse_result(TASK, "Check", json.dumps({**output, **invalid}))

    def test_prd_cannot_cite_administrative_intent(self):
        workflow = run("gds-prd", "create")
        sources = workflow.evidence_sources(TASK, "Invent a number.")
        self.assertEqual([item["name"] for item in sources], ["gdd.md"])
        output = {"state": "completed", "step": "SKILL.md", "question": "", "choices": [],
                  "artifacts": [{"name": "prd.md", "markdown": "# Draft"}],
                  "records": [{"topic": "resource", "finding": "confirmed", "decision": "retain",
                               "source_refs": [{"source_id": "administrative", "line": 1, "quote": "Invent a number."}]}]}
        with self.assertRaises(NativeOutcome):
            workflow.parse_result(TASK, "Invent a number.", json.dumps(output))
