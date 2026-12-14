"""Legacy receipt compatibility with ad1c839 (read-only history only, AD-6, ADR-0031)."""

import json

from workbench.design_projection import _result_id, gds_evidence_sources
from workbench.gds_execution_state import candidate_identity
from workbench.tests.gds_publication_fixture import DRAFT_BODY, link_brief
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, ExecutionIntent, ExecutionStore
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.tests.test_artifact_catalog import CatalogFixture


class LegacyPublicationTests(CatalogFixture):
    def test_existing_version_one_groups_remain_verified_without_being_rewritten(self):
        self.start(ready=True)
        self.release("brief")
        self.release("v1", "gds-gdd")
        original = self.items()
        group = next(i["result_id"] for i in original if i["native_name"] == "gdd.md")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.lineage_version',1)")
        self.assertEqual(self.items(), [])
        self.change("UPDATE artifact_group SET manifest=json_remove(manifest,'$.published_current')")

        def receipt():
            with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
                return tuple(db.execute("SELECT manifest, payload FROM artifact_group JOIN executor_parent_result "
                                        "USING (workspace_id,project_id,result_id) WHERE result_id=?",
                                        (group,)).fetchone())

        old = receipt()
        self.assertNotIn("published_current", old[0])
        self.assertEqual(self.items(), original)
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [source])
        self.release("child", "gds-ux", source_id=source["id"])
        self.assertEqual(len(self.items()), 6)
        self.assertEqual(receipt(), old)

    def test_legacy_fixed_input_names_and_hashes_are_history_only(self):
        self.start()
        upload = IntakeContent.txt("Source.txt", b"# A harbor\r\n\r\nIdentity fixture.\r\n")
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("fixed-source", 0, upload))
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.release("brief")
        brief, = [i for i in self.items() if i["native_name"] == "brief.md"]
        task = self.release("old", "gds-gdd", source_id=source["id"])
        fixed, = [item for item in self.items() if item["publication"] == "original"]
        self.assertEqual(fixed["publication"], "original")
        exact = [entry for entry in self.items() if entry["task_id"] == task["task_id"]]
        self.assertEqual(len(exact), 3)
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            row = db.execute("SELECT payload FROM executor_parent_result WHERE task_id=?", (task["task_id"],)).fetchone()
        result = json.loads(row["payload"])
        del result["source_contract"]
        del result["lineage_version"]
        self.change("DELETE FROM artifact_group WHERE result_id=?", (result["result_id"],))
        for member in result["selected_source"]["files"]:
            del member["source_id"]

        def replace(payload):
            self.change("UPDATE executor_parent_result SET payload=? WHERE task_id=?", (json.dumps(payload), task["task_id"]))

        replace(result)
        audit = self.request(PARENT_RESULT_ROUTE, task_id=task["task_id"])
        self.assertEqual(audit["history"][0]["publication"], "unverified")
        self.assertFalse(audit["history"][0]["current_revision"])
        self.assertEqual({item["publication"] for item in audit["artifacts"]}, {"unverified"})
        self.assertTrue(all(not item["current_revision"] for item in audit["artifacts"]))
        self.assertTrue(all("Fictional design" in item["markdown"] for item in audit["artifacts"]))
        for entry in exact:
            entry.pop("design_id", None)
            entry.update(origin_status="unverified", status="review")
        self.assertCountEqual(self.items(), [brief, fixed, *exact])
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [source])
        for entry in exact:
            self.assertIn("Fictional design", self.original(entry)["markdown"])
        replace(dict(result, source_contract=1))
        self.assertCountEqual(self.items(), [brief, fixed])
        result["selected_source"]["files"][0]["sha256"] = "0" * 64
        replace(result)
        self.assertCountEqual(self.items(), [brief, fixed])

    def test_history_requires_the_own_group_even_without_both_markers_or_a_workflow_row(self):
        self.start()
        task = self.release("current")
        task_id = task["task_id"]

        def audit():
            return self.request(PARENT_RESULT_ROUTE, task_id=task_id)

        self.assertTrue(audit()["history"][0]["current_revision"])
        self.assertEqual(audit()["artifacts"][0]["publication"], "current")
        for statement in (
            "UPDATE executor_parent_result SET payload=json_remove(payload,'$.lineage_version','$.source_contract')",
            "DELETE FROM executor_gds",
            "UPDATE executor_parent_result SET payload='broken'",
            "DELETE FROM executor_parent_result",
        ):
            with self.subTest(statement=statement):
                self.change(statement + " WHERE task_id=?", (task_id,))
                result = audit()
                self.assertTrue(all(not item["current_revision"] for item in result["history"]))
                self.assertEqual(result["artifacts"][0]["publication"], "unverified")
                self.assertFalse(result["artifacts"][0]["current_revision"])
                self.assertIn("Fictional design", result["artifacts"][0]["markdown"])

    def test_orphaned_workflow_receipt_does_not_become_an_ordinary_current_result(self):
        self.start()
        task = self.release("orphan")
        self.change("DELETE FROM executor_gds_candidate")
        self.change("DELETE FROM executor_gds")
        self.change("UPDATE executor_parent_result SET payload=json_remove(payload,'$.lineage_version','$.source_contract')")
        result = self.request(PARENT_RESULT_ROUTE, task_id=task["task_id"])
        self.assertEqual(result["artifacts"], [])
        self.assertEqual(result["history"][0]["publication"], "unverified")
        self.assertFalse(result["history"][0]["current_revision"])

    def test_native_narrative_name_before_the_pinned_contract_stays_a_review_copy(self):
        self.start()
        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "fixture-worker")
        upload = IntakeContent.txt("Source.txt", DRAFT_BODY.encode())
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("fixed-source", 0, upload))
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        link_brief(store, source)
        intent = ExecutionIntent.from_payload({
            **self.scope(self.harbor), "operation_id": "early-narrative", "base_revision": 1,
            "prompt": "A harbor legend.", "workflow_id": "gds-create-narrative", "source_id": source["id"],
        }, resume=False)
        task, _ = store.register(intent)
        task = store.transition(task, "running", session_id="fixture-narrative")
        from workbench.tests.test_gds_execution import SyntheticRegistry
        evidence, = gds_evidence_sources(task, store.load_workflow(task, SyntheticRegistry()).documents, None)
        result = {"result_id": _result_id(task), "base_revision": 1, "workflow_step": "SKILL.md",
                  "records": [], "record_count": 0, "source_contract": 1,
                  "selected_source": {"id": source["id"], "files": [
                      {key: evidence[key] for key in ("source_id", "name", "sha256")}]}}
        store.complete(task, result, (("narrative-design.md", "# Original legend"),))
        # Reconstruct the old source-free archive, including its historical file identity.
        version = candidate_identity(store.scope, task["task_id"], task["operation_id"], "narrative.md")
        self.change("DELETE FROM artifact_group WHERE result_id=?", (result["result_id"],))
        self.change("UPDATE executor_gds SET source_id=NULL, checkpoint=json_remove(checkpoint,'$.branch_input') WHERE task_id=?", (task["task_id"],))
        self.change("UPDATE executor_event SET task=json_remove(task,'$.gds.checkpoint.branch_input')")
        self.change("UPDATE executor_gds_candidate SET candidate_id=?, artifact_name='narrative.md' WHERE task_id=?", (version, task["task_id"]))
        self.change("UPDATE executor_parent_result SET payload=json_set(json_remove(payload, '$.selected_source',"
                    "'$.source_contract','$.lineage_version'),'$.candidate_refs[0].name','narrative.md',"
                    "'$.candidate_refs[0].id', ?) WHERE task_id=?", (version, task["task_id"]))
        document, = [i for i in self.items() if i["task_id"] == task["task_id"]]
        self.assertEqual(document["status"], "review")
        self.assertEqual(document["native_name"], "narrative.md")
        self.assertEqual(self.original(document)["markdown"], "# Original legend")
        self.change("UPDATE executor_parent_result SET payload=json_set(payload, '$.source_contract', 1)")
        self.assertCountEqual([i["publication"] for i in self.items()], ["original","current"])
