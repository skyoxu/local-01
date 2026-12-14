"""Check the actual validation dispatch and its saved input boundary (AD-6, ADR-0031)."""

from unittest.mock import patch

from workbench.execution import EVENTS_ROUTE, ExecutionStore
from workbench.gds_workflow import GDS_ADAPTER_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture
from workbench.tests.artifact_lineage_edge import adapter_for, RAW


class ValidationPreviewTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.index.workspace_id = self.workspace.id
        self.calls = []
        self.api = self.runtime(adapter_for(self.calls))

    def preview(self):
        item, = (item for item in self.items() if item.get("design_id"))
        original = self.original(item)
        return {"operation_id": "validate", "base_revision": original["base_revision"],
                "source_id": original["design_id"], "workflow_id": "gds-gdd", "mode": "validate",
                "validation_sha256": original["lineage"]["validation_sha256"], "prompt": "Check the dial."}

    def upload(self):
        data = IntakeContent.txt("Clock.txt", RAW)
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("original", 0, data))

    def assert_rejected(self, preview):
        with self.assertRaises(ProjectError) as error:
            self.request(GDS_ADAPTER_ROUTE, **preview)
        self.assertEqual(error.exception.code, "gds_original_changed")
        self.assertIn("refresh", str(error.exception).lower())
        self.assertEqual(self.request(EVENTS_ROUTE)["tasks"], [])
        self.assertEqual(self.calls, [])

    def test_same_row_rename_or_byte_change_never_dispatches_from_the_old_preview(self):
        self.upload()
        preview = self.preview()
        self.change("UPDATE intake_source SET filename='Renamed.txt'")
        self.assertEqual(self.preview()["source_id"], preview["source_id"])
        self.assert_rejected(preview)
        self.change("UPDATE intake_source SET filename='Clock.txt', original=?, text=?, encoding='utf-8'",
                    (RAW[2:].decode("utf-16-le").encode(), RAW[2:].decode("utf-16-le")))
        self.assertNotEqual(self.preview()["validation_sha256"], preview["validation_sha256"])
        self.assert_rejected(preview)
        self.change("UPDATE intake_source SET original=?, text='Changed', encoding='utf-8'", (b"Changed",))
        self.assert_rejected(preview)

    def test_recovered_group_on_old_schema_binds_every_original(self):
        folder = self.index.workspace / "Old"
        folder.mkdir()
        (folder / "gdd.txt").write_bytes(RAW)
        (folder / "epics.md").write_bytes(b"Epics")
        (folder / "decision-log.md").write_bytes(b"Notes")
        self.harbor = self.index.open("Old")["project"]
        preview = self.preview()
        with self.index.project_transaction("Old", self.harbor["id"]) as (db, _):
            db.execute("ALTER TABLE gds_recovered DROP COLUMN revision")
        self.assertEqual(preview, self.preview())
        with self.index.project_transaction("Old", self.harbor["id"]) as (db, _):
            db.execute("DELETE FROM gds_recovered WHERE name='epics.md'")
        self.assertNotEqual(preview["validation_sha256"], self.preview()["validation_sha256"])
        self.assert_rejected(preview)

    def test_change_after_registration_stops_before_the_adapter_and_shows_the_reason(self):
        self.upload()
        preview = self.preview()
        load = ExecutionStore.load_workflow

        def change_then_load(store, task, registry):
            self.change("UPDATE intake_source SET filename='Changed.txt'")
            return load(store, task, registry)

        with patch.object(ExecutionStore, "load_workflow", change_then_load):
            task = self.request(GDS_ADAPTER_ROUTE, **preview)
            blocked = self.wait(self.api, task, "unavailable")
        self.assertEqual(blocked["diagnostic"], "gds_original_changed")
        self.assertEqual(self.calls, [])

    def test_normal_validation_retains_source_and_replay_checks_the_preview(self):
        from workbench.gds_registry import GDSRegistry
        self.api.gds = GDSRegistry()
        self.upload()
        preview = self.preview()
        task = self.request(GDS_ADAPTER_ROUTE, **preview)
        result = self.wait(self.api, task, "completed")
        self.assertEqual(result["gds"]["source_id"], preview["source_id"])
        self.assertNotIn("validation_sha256", result["gds"]["checkpoint"])
        self.assertEqual(self.request(GDS_ADAPTER_ROUTE, **preview)["task_id"], task["task_id"])
        with self.assertRaises(ProjectError) as error:
            self.request(GDS_ADAPTER_ROUTE, **{**preview, "validation_sha256": "0" * 64})
        self.assertEqual(error.exception.code, "operation_conflict")
        self.assertEqual(self.calls, ["gds-gdd/validate"])
