"""Keep the main assistant and original source picker on verified groups (AD-6, ADR-0031)."""

import json

from workbench import execution_choice
from workbench.design_projection import delegation_history
from workbench.execution import EVENTS_ROUTE, RUN_ROUTE
from workbench.execution_intent import _ROLE
from workbench.tests.test_artifact_catalog import CatalogFixture, gds


class MainRecordTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start(ready=True)

    def history(self):
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, project, *_):
            scope = self.workspace.id, self.harbor["id"]
            rows = execution_choice.main_records(db, scope, project, project["revision"], _ROLE)
            return [row["task_id"] for row in delegation_history(rows)]

    def plain(self):
        def answer(work, _):
            work.transition("running", session_id="ordinary")
            return {"text": json.dumps({"records": [gds.RECORD]})}

        adapter = self.api.adapters["opencode"]
        self.api.adapters["opencode"] = answer
        task = self.request(RUN_ROUTE, operation_id="plain", prompt="Keep the sails.", base_revision=0)
        self.wait(self.api, task, "completed")
        self.api.adapters["opencode"] = adapter
        return task["task_id"]

    def test_inconsistent_ux_invocation_is_invalid_in_both_history_and_catalog(self):
        brief = self.release("brief")["task_id"]
        root = self.release("root", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        pair = self.release("pair", "gds-ux", source_id=source["id"])
        self.assertIn(pair["task_id"], self.history())
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.invocation.proof','invalid') "
                    "WHERE task_id=?", (pair["task_id"],))
        self.assertEqual(self.history(), [brief, root["task_id"]])
        self.assertNotIn(pair["task_id"], {row["task_id"] for row in self.items()})
        self.assertEqual(self.request()["unverified_count"], 1)

    def test_damaged_ancestor_removes_catalog_group_and_dependent_main_history_only(self):
        plain = self.plain()
        brief = self.release("brief")["task_id"]
        main = self.release("root", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        child = self.release("pair", "gds-ux", source_id=source["id"])
        independent = self.release("standalone")
        self.assertEqual(self.history(), [plain, brief, main["task_id"], child["task_id"], independent["task_id"]])
        self.change("UPDATE artifact_group SET manifest='{}' WHERE result_id="
                    "(SELECT result_id FROM executor_parent_result WHERE task_id=?)", (main["task_id"],))
        self.assertEqual(self.history(), [plain, brief, independent["task_id"]])
        self.assertCountEqual([item["task_id"] for item in self.items()], [brief, independent["task_id"]])

    def test_unverified_receipts_do_not_hide_earlier_verified_rows_or_crash_delegation(self):
        plain = self.plain()
        tasks = [self.release(f"brief-{number}")["task_id"] for number in range(9)]
        self.assertEqual(self.history(), tasks[-8:])
        self.change("UPDATE executor_parent_result SET payload=json_remove(payload, '$.records') WHERE task_id=?",
                    (tasks[-1],))
        self.assertEqual(self.history(), tasks[:-1])
        self.change("UPDATE executor_parent_result SET payload='broken' WHERE task_id=?", (tasks[-2],))
        self.change("DELETE FROM executor_gds WHERE task_id=?", (tasks[-3],))
        self.assertEqual(self.history(), [plain, *tasks[:-3]])

    def test_late_and_unproven_groups_never_become_current_main_evidence(self):
        task = self.release("on-time")
        self.assertEqual(self.history(), [task["task_id"]])
        self.change("UPDATE executor_parent_result SET payload=json_set(payload, '$.current_revision', json('false'))")
        self.assertEqual(self.history(), [])
        item, = self.items()
        self.assertEqual(item["publication"], "late")
        self.assertIn("Fictional design", self.original(item)["markdown"])
