"""Story 11.1 branch dispatch and publication against exact selected delivery inputs."""

import unittest

from workbench import artifact_lineage, artifact_revisions, delivery_selection, project_options
from workbench.design_projection import gds_evidence_result, gds_evidence_sources
from workbench.tests.test_delivery_match import DeliveryFixture
from workbench.tests.test_gds_execution import SyntheticRegistry
from workbench.tests.test_handoff_combination import UX, DIRECTION


class DeliveryBranches(DeliveryFixture, unittest.TestCase):
    def change(self, n, action, **fields):
        return self.instance.request("POST", delivery_selection.CHANGE, dict(
            self.address, generation=n, action=action, operation_id=f"change-{n}", **fields))

    def test_complete_ux_pair_opens_diagnostics_before_evidence_is_sufficient(self):
        # AD-11, ADR-0031/35. Preparation does not grant clearance or launch a comparison.
        from unittest.mock import patch
        from workbench.tests.gds_publication_fixture import link_brief
        self.source = self.edit(self.gdd.removesuffix(DIRECTION))
        self.root_id = next(i["version_id"] for i in self.catalog() if i.get("design_id") == self.source["id"])
        link_brief(self.store, self.source)
        self.save_mechanics(pending=True)

        def pending():
            view = self.instance.request("POST", delivery_selection.READ, self.address)
            return next(r["pending_stage"] for r in view["roots"] if r["version_id"] == self.root_id)

        self.assertEqual(pending(), "direction")
        incomplete = (UX[0], ("EXPERIENCE.md", "# Overview\nNo confirmed response yet.\n"))
        with patch("workbench.tests.test_handoff_combination.UX", incomplete):
            group = self.save_ux()
        self.assertIsNone(pending())
        with patch.object(self.server.execution, "_schedule", side_effect=AssertionError):
            view = self.change(0, "prepare", version_id=self.root_id)
        self.assertFalse(view["eligible"])
        self.assertFalse(view["owner"]["can_confirm"])
        self.assertFalse(view["owner"]["can_export"])
        self.assertFalse(view["preflight"].get("review_id"))
        self.assertNotIn("ux", view["pins"])
        self.assertIn("insufficient_direction", {g["actual"] for g in view["gaps"]})
        self.assertNotIn("mechanic_fact_pending", {g["actual"] for g in view["gaps"]})
        self.assertEqual(view["prototype"]["analysis"]["pending"], ["guess","overflow"])
        self.assertTrue({"G2", "G3", "G4"} <= {g["location"] for g in view["gaps"]})
        self.change(1, "directory")
        self.damage(group)
        self.assertEqual(pending(), "direction")

    def test_first_match_diagnoses_missing_member_but_never_offers_the_group(self):
        from unittest.mock import patch
        from workbench import guide_inputs
        from workbench.gds_workflow import WorkflowRequest
        from workbench.paths import ProjectError

        self.source = self.edit(self.gdd.removesuffix(DIRECTION))
        self.root_id = next(i["version_id"] for i in self.catalog() if i.get("design_id") == self.source["id"])
        self.ready()
        group = self.save_ux()
        self.damage(group)
        self.change(0, "root", version_id=self.root_id)
        view = self.change(1, "match")
        self.assertFalse(view["eligible"])
        self.assertNotIn("ux", view["pins"])
        self.assertEqual(view["options"]["ux"], [])
        self.assertFalse(any(f["group_id"] == group for f in view["files"]))
        issue, = [g for g in view["gaps"] if g["actual"] == "missing_members"]
        self.assertEqual((issue["expected"], issue["files"], issue["action"]), (group, ["EXPERIENCE.md"], "prepare_ux"))
        fields = dict(draft=self.root_id, delivery_brief=view["pins"]["brief"]["id"])
        selected = guide_inputs.selection(dict(design_selection=fields), "design")
        context = {}
        with self.index.project_observation(**self.address) as (db, *_):
            guide_inputs.prepare(db, self.store.scope, {"text": "核对视觉与交互"}, context, False, selected)
            self.assertEqual(context["guide"]["draft"]["version_id"], self.root_id)
        self.change(2, "clear", kind="brief")
        with self.index.project_observation(**self.address) as (db, *_), patch(
                "workbench.project_chat_context.read", return_value=context), self.assertRaises(ProjectError) as error:
            request = WorkflowRequest("gds-ux", "create", self.source["id"])
            guide_inputs.delegated_brief(db, self.store.scope, "pending", request)
        self.assertEqual(error.exception.code, "design_draft_changed")

    def test_selected_brief_reaches_both_branch_inputs_and_frozen_results(self):
        self.ready()
        previous = self.save_ux()
        root = next(i for i in self.catalog() if i["version_id"] == self.root_id)
        first = next(i for i in self.catalog() if i["native_name"] == "brief.md")
        text = "# Secondary harbor brief with a blue signal"
        second = artifact_revisions.save(self.store, dict(self.address, operation_id="alternate", markdown=text,
            **artifact_revisions._ref(first)))["artifact"]
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="confirm-alternate", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(second)))
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                 operation_id="enable", generation=0))
        self.change(0, "root", version_id=self.root_id)
        selected = self.change(1, "select", kind="brief", id=second["version_id"])
        self.assertEqual(selected["options"]["ux"], [])
        pending = []
        for workflow in ("gds-ux", "gds-create-narrative"):
            store, task = self.start(workflow, workflow, workflow_id=workflow, prompt="Draft")
            pending.append(task)
        # Another delivery choice must not retarget an already issued branch.
        self.change(2, "select", kind="brief", id=first["version_id"])
        for task in pending:
            run = store.load_workflow(task, SyntheticRegistry())
            self.assertEqual(run.saved_checkpoint["branch_input"]["brief"]["version_id"], second["version_id"])
            self.assertEqual(run.selected_brief, text)
            refs = gds_evidence_sources(task, run.documents, None)
            files = [{k: ref[k] for k in ("source_id", "name", "sha256")} for ref in refs]
            result = {**gds_evidence_result(task, refs, []), "workflow_step": "SKILL.md",
                      "selected_source": {"id": self.source["id"], "files": files}}
            materials = (("narrative-design.md", "# A keeper signals the harbor."),)
            if run.workflow.id == "gds-ux":
                materials = UX
                result["invocation"] = dict(entry_point="local01-gds-adapter", executor="codex", workflow="gds-ux",
                                            proof="codex_native_rollout", skill_sha256="a" * 64)
            store.complete(task, result, materials)
        original = self.change(3, "match")
        self.assertEqual([i["id"] for i in original["options"]["ux"]], [previous])
        self.assertFalse(original["options"]["narrative"])
        self.change(4, "select", kind="brief", id=second["version_id"])
        actual = self.change(5, "match")
        self.assertTrue(actual["eligible"], actual["gaps"])
        for kind in ("ux", "narrative"):
            option, = actual["options"][kind]
            self.assertEqual(option["brief"], second["version_id"])
            self.assertNotEqual(option["id"], previous)
