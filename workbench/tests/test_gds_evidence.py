"""Verify GDS file-level citations while keeping ordinary executor records compatible (AD-4)."""

from dataclasses import replace
from hashlib import sha256
import unittest

from workbench.design_projection import delegation_history, gds_evidence_result, gds_evidence_sources
from workbench.gds_registry import GDSRegistry
from workbench.gds_sources import DesignInput
from workbench.gds_workflow import WorkflowRun


TASK = {"workspace_id": "workspace", "project_id": "project", "task_id": "task",
        "operation_id": "attempt", "base_revision": 4, "gds": {"source_id": "selected-snapshot"}}
EPIC = "# Epics\r\nThe tide cap is seven charges.\r\n"
CLASSIFICATION = {"topic": "resource", "finding": "confirmed", "decision": "retain"}


class GDSEvidenceTests(unittest.TestCase):
    def test_sidecar_uses_its_own_hash_and_local_offsets(self):
        documents = (DesignInput("gdd.md", b"Different design.", "utf-8", "Different design."),
                     DesignInput("epics.md", EPIC.encode(), "utf-8", EPIC))
        sources = gds_evidence_sources(TASK, documents, "Validate this design.")
        cite = {"source_id": sources[1]["source_id"], "line": 2, "quote": "tide cap is seven"}
        result = gds_evidence_result(TASK, sources, [{**CLASSIFICATION, "source_refs": [cite]}])
        ref = result["records"][0]["sources"][0]
        self.assertEqual((ref["name"], ref["line"], ref["sha256"]),
                         ("epics.md", 2, sha256(EPIC.encode()).hexdigest()))
        self.assertEqual(EPIC[ref["start"]:ref["end"]], cite["quote"])
        main = delegation_history([("task", result)])[0]["records"][0]["sources"][0]
        self.assertEqual((main["start"], main["end"]), (ref["start"], ref["end"]))
        self.assertNotIn("excerpt", main)
        for invalid in ({"line": 1}, {"source_id": sources[0]["source_id"]},
                        {"source_id": "other-project"}, {"quote": "six charges"}):
            with self.subTest(invalid=invalid), self.assertRaises((KeyError, ValueError)):
                gds_evidence_result(TASK, sources, [{**CLASSIFICATION, "source_refs": [{**cite, **invalid}]}])

    def test_saved_mode_choice_is_control_input(self):
        workflow = GDSRegistry.require("gds-gdd")
        run = WorkflowRun(workflow, {}, "interactive", "The tide cap is seven.", (),
                          {"step": "discovery", "question": "Choose a mode.", "choices": ["Express", "Facilitative"]}, 2)
        self.assertEqual([source["kind"] for source in run.evidence_sources(TASK, "Express")], ["creator_input"])
        free_response = replace(run, saved_checkpoint={"step": "discovery", "question": "Cap?", "choices": []})
        self.assertEqual([source["kind"] for source in free_response.evidence_sources(TASK, "The cap is seven.")],
                         ["creator_input", "creator_answer"])
