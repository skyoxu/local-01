"""Exercise the scoped project catalog with controlled GDS releases (AD-6, ADR-0031, ADR-0035)."""

from hashlib import sha256
import json
from threading import Event
import unittest
from unittest.mock import patch

from workbench import artifact_catalog as catalog
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, RUN_ROUTE
from workbench.gds_sources import select_design_input
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.tests import test_gds_execution as gds
from workbench.tests.gds_publication_fixture import DRAFT_BODY, fixture_store, publish_brief


BRIEF = "gds-create-game-brief"


class CatalogFixture(unittest.TestCase):
    setUp = gds.GDSExecutionTests.setUp
    runtime = gds.GDSExecutionTests.runtime
    scope = staticmethod(gds.GDSExecutionTests.scope)
    launch = gds.GDSExecutionTests.launch
    wait = gds.GDSExecutionTests.wait
    status = gds.GDSExecutionTests.status

    def start(self, *, ready=False):
        self.calls = []

        def adapter(work, _):
            self.calls.append(work.task["task_id"])
            work.transition("running", session_id="synthetic-" + work.task["task_id"])
            reply = gds.native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)
            if ready and work.workflow.workflow.id == "gds-gdd":
                result = json.loads(reply["text"])
                next(i for i in result["artifacts"] if i["name"] == "gdd.md")["markdown"] += "\n" + DRAFT_BODY
                reply["text"] = json.dumps(result)
            return reply

        self.api = self.runtime(adapter)

    def release(self, operation, workflow=BRIEF, **fields):
        task = self.launch(self.api, workflow, operation, **fields)
        return self.wait(self.api, task, "completed")

    def request(self, route=catalog.LIST_ROUTE, project=None, **fields):
        return self.api.dispatch(route, self.index, {**self.scope(project or self.harbor), **fields})

    def items(self):
        return self.request()["artifacts"]

    def original(self, item, project=None):
        return self.request(catalog.READ_ROUTE, project, version_id=item["version_id"])["artifact"]

    def change(self, statement, values=()):
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, _):
            db.execute(statement, values)


class ArtifactCatalogTests(CatalogFixture):
    def test_complete_input_lists_are_distinct_from_incremental_task_events(self):
        self.start()
        self.assertIs(self.harbor["design_inputs_complete"], True)
        first = self.request(EVENTS_ROUTE)
        self.assertIs(first["design_inputs_complete"], True)
        self.assertEqual(first["design_inputs"], [])
        intake = self.index.submit_intake(
            "Harbor", self.harbor["id"], IntakeSubmission("draft", 0, IntakeContent.txt("draft.txt", b"New GDD")),
            include_design_inputs=True,
        )
        self.assertIs(intake["design_inputs_complete"], True)
        self.assertEqual(len(intake["design_inputs"]), 1)
        updates = self.request(EVENTS_ROUTE, cursor=first["cursor"])
        self.assertEqual(updates["events"], [])
        self.assertIs(updates["design_inputs_complete"], True)
        self.assertEqual(updates["design_inputs"], intake["design_inputs"])
        self.change("UPDATE intake_source SET text='No longer matches the original.'")
        withdrawn = self.request(EVENTS_ROUTE, cursor=first["cursor"])
        self.assertEqual(withdrawn["project_revision"], updates["project_revision"])
        self.assertEqual(withdrawn["cursor"], updates["cursor"])
        self.assertIs(withdrawn["design_inputs_complete"], True)
        self.assertEqual(withdrawn["design_inputs"], [])

    def test_narrative_uses_dispatch_window_when_source_precedes_a_chat_edit(self):
        self.start(ready=True)
        publish_brief(fixture_store(self), 0)
        self.change("UPDATE project SET options=json_set(options,'$.narrative','enabled')")
        self.release("design", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("note", 0, IntakeContent.chat("More")))
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources
        from workbench.execution import ExecutionIntent, ExecutionStore
        from workbench.gds_workflow import WorkflowRequest

        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "fixture-worker")
        workflow = WorkflowRequest("gds-create-narrative", "create", source["id"])
        task, _ = store.register(ExecutionIntent("story", "Draft narrative.", 0, None, workflow))
        task = store.transition(task, "running", session_id="synthetic-story")
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            docs = select_design_input(db, self.harbor["id"], 0, source["id"], self.workspace.id)
        evidence = gds_evidence_sources(task, docs, None)
        files = [{k: item[k] for k in ("source_id", "name", "sha256")} for item in evidence]
        result = {**gds_evidence_result(task, evidence, []), "workflow_step": "fixture",
                  "selected_source": {"id": source["id"], "files": files}}
        store.complete(task, result, (("narrative-design.md", "# Story"),))

        def check(expected):
            result = self.request(PARENT_RESULT_ROUTE, task_id=task["task_id"])
            self.assertIs(result["option_current"], expected)
            self.assertIs(result["history"][-1]["current_revision"], expected)
            self.assertIs(result["artifacts"][0]["current_revision"], expected)
            item, = [row for row in self.items() if row["task_id"] == task["task_id"]]
            self.assertEqual(item["status"], "candidate" if expected else "review")

        check(True)
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("later", 1, IntakeContent.chat("Later")))
        check(False)

    def test_project_scope_exact_read_and_same_second_native_names(self):
        self.start()
        self.assertEqual(self.items(), [])
        with patch("workbench.execution._now", return_value="2026-12-13T14:30:25+00:00"):
            tasks = [self.release("first"), self.release("second")]
        items = self.items()
        self.assertEqual({item["task_id"] for item in items}, {task["task_id"] for task in tasks})
        self.assertEqual(len({item["version_id"] for item in items}), 2)
        self.assertEqual(len({item["artifact_id"] for item in items}), 2)
        self.assertEqual({item["filename"] for item in items}, {"brief-20261213-143025.md"})
        self.assertEqual({item["native_name"] for item in items}, {"brief.md"})
        self.assertEqual({item["status"] for item in items}, {"candidate"})
        self.assertEqual(self.request(project=self.clock)["artifacts"], [])
        for item in items:
            self.assertNotIn("markdown", item)
            self.assertNotIn("session_id", item)
            self.assertNotIn("directory", item)
            exact = self.original(item)
            self.assertEqual(exact["markdown"], "# brief.md\nFictional design")
            self.assertEqual(sha256(exact["markdown"].encode()).hexdigest(), item["sha256"])
            with self.assertRaisesRegex(ProjectError, "verified version"):
                self.original(item, self.clock)
        with self.assertRaises(ProjectError):
            self.request(catalog.READ_ROUTE, version_id=items[0]["version_id"], path="Other")
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        self.assertEqual(len(self.calls), 2)

    def test_verified_source_and_sidecars_are_grouped_without_claiming_a_different_gdd(self):
        self.start(ready=True)
        publish_brief(fixture_store(self), 0)
        first = self.release("gdd-a", "gds-gdd")
        self.release("gdd-b", "gds-gdd")
        source = next(item for item in self.request(EVENTS_ROUTE)["design_inputs"] if item["task_id"] == first["task_id"])
        self.release("ux", "gds-ux", source_id=source["id"])
        items = self.items()
        self.assertEqual(len(items), 9)
        self.assertEqual({item["status"] for item in items if item["task_id"] == first["task_id"]}, {"adopted"})
        self.assertEqual({item["status"] for item in items if item["task_id"] != first["task_id"]}, {"candidate"})
        pair = [item for item in items if item["workflow_id"] == "gds-ux"]
        self.assertEqual({item["native_name"] for item in pair}, {"DESIGN.md", "EXPERIENCE.md"})
        self.assertEqual(len({item["result_id"] for item in pair}), 1)
        self.assertEqual({item["source_id"] for item in pair}, {source["id"]})
        self.change("UPDATE executor_gds SET source_id=NULL WHERE workflow_id='gds-ux'")
        self.assertEqual(len(self.items()), 7)
        self.assertEqual({item["status"] for item in self.items()}, {"candidate"})

    def test_late_publication_remains_readable_without_becoming_current(self):
        entered, release = Event(), Event()

        def adapter(work, _):
            work.transition("running", session_id="synthetic-late")
            entered.set()
            self.assertTrue(release.wait(4))
            return gds.native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)

        self.api = self.runtime(adapter)
        self.addCleanup(release.set)
        publish_brief(fixture_store(self), 0)
        brief, = self.items()
        task = self.launch(self.api, "gds-gdd", "late")
        self.assertTrue(entered.wait(4))
        self.assertEqual(self.items(), [brief])
        self.index.submit_intake("Harbor", self.harbor["id"],
                                 IntakeSubmission("chat", 0, IntakeContent.chat("A private new idea.")))
        release.set()
        self.wait(self.api, task, "completed")
        before, = [i for i in self.items() if i["workflow_id"] == BRIEF]
        items = [i for i in self.items() if i["workflow_id"] == "gds-gdd"]
        self.assertEqual(len(items), 3)
        self.assertEqual({item["publication"] for item in items}, {"late"})
        self.assertEqual({item["status"] for item in items}, {"review"})
        self.assertNotIn("private new idea", json.dumps(items))
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        self.assertIn("Fictional design", self.original(items[0])["markdown"])
        task_id = task["task_id"]
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.current_revision',json('true')) "
                    "WHERE task_id=?", (task_id,))
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        self.assertEqual(self.items(), [before])
        self.assertEqual(self.request()["unverified_count"], 1)
        audit = self.request(PARENT_RESULT_ROUTE, task_id=task_id)
        self.assertEqual({item["publication"] for item in audit["artifacts"]}, {"unverified"})
        self.assertFalse(audit["history"][0]["current_revision"])
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.current_revision',json('false')) "
                    "WHERE task_id=?", (task_id,))
        self.assertCountEqual(self.items(), [before, *items])
        self.assertEqual({item["publication"] for item in self.request(PARENT_RESULT_ROUTE, task_id=task_id)["artifacts"]},
                         {"late"})

    def test_missing_join_rows_and_inconsistent_status_count_the_registered_group_only_once(self):
        self.start(ready=True)
        publish_brief(fixture_store(self), 0)
        brief, = self.items()
        first = self.release("group", "gds-gdd")
        self.assertEqual(len(self.items()), 4)
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, project):
            scope = self.workspace.id, self.harbor["id"]
            for statement in (
                "DELETE FROM executor_task", "DELETE FROM executor_attempt", "DELETE FROM executor_gds",
                "DELETE FROM executor_parent_result", "DELETE FROM executor_gds_candidate",
                "UPDATE executor_task SET status='running'", "UPDATE executor_task SET session_id=NULL",
                "UPDATE executor_task SET role='other'", "UPDATE executor_parent_result SET result_id='other'",
                "UPDATE executor_gds_candidate SET operation_id='other'",
            ):
                with self.subTest(statement=statement):
                    db.execute("SAVEPOINT damage")
                    db.execute(statement + " WHERE task_id=?", (first["task_id"],))
                    try:
                        self.assertEqual(catalog.originals(db, scope, project), ({brief["version_id"]: brief}, 1))
                    finally:
                        db.execute("ROLLBACK TO damage")
                        db.execute("RELEASE damage")
        second = self.release("another")
        self.change("DELETE FROM executor_attempt")
        self.change("DELETE FROM executor_gds WHERE task_id=?", (second["task_id"],))
        self.change("DELETE FROM executor_parent_result WHERE task_id=?", (first["task_id"],))
        self.assertEqual(self.request()["unverified_count"], 3)
        self.assertEqual(self.request(project=self.clock)["unverified_count"], 0)
        self.assertEqual(self.items(), [])

    def legacy_gdd(self):
        publish_brief(fixture_store(self), 0)
        self.release("legacy", "gds-gdd")
        # Construct a pre-8.2 archive with neither a brief result nor a dispatch binding.
        self.change("DELETE FROM executor_parent_result WHERE task_id IN "
                    "(SELECT task_id FROM executor_gds WHERE workflow_id='gds-create-game-brief')")
        self.change("UPDATE executor_gds SET checkpoint=json_remove(checkpoint,'$.gdd_brief')")
        self.change("UPDATE executor_event SET task=json_remove(task,'$.gds.checkpoint.gdd_brief')")

    def test_legacy_published_receipts_count_but_staged_members_alone_are_invisible(self):
        self.start()
        self.legacy_gdd()
        self.change("DELETE FROM artifact_group")
        self.change("UPDATE executor_parent_result SET payload=json_remove(payload,'$.lineage_version')")
        self.assertEqual((len(self.items()), self.request()["unverified_count"]), (3, 0))
        self.change("DELETE FROM executor_task")
        self.assertEqual((self.items(), self.request()["unverified_count"]), ([], 1))
        self.change("DELETE FROM executor_parent_result")
        self.assertEqual((self.items(), self.request()["unverified_count"]), ([], 0))

    def test_legacy_receipt_with_a_broken_first_reference_is_pending_once_not_an_empty_project(self):
        self.start()
        self.legacy_gdd()
        self.change("DROP TABLE artifact_group")
        self.change("UPDATE executor_parent_result SET payload=json_remove(payload,'$.lineage_version','$.source_contract')")
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            payload = json.loads(db.execute("SELECT payload FROM executor_parent_result").fetchone()[0])
        refs = payload["candidate_refs"]
        self.assertEqual(len(refs), 3)
        self.assertEqual((len(self.items()), self.request()["unverified_count"]), (3, 0))

        def check(data, pending):
            self.change("UPDATE executor_parent_result SET payload=?", (json.dumps(data),))
            current = self.request()
            self.assertEqual((current["artifacts"], current["unverified_count"]), ([], pending))
            self.assertEqual(self.request(project=self.clock)["unverified_count"], 0)

        for first in ({}, {"name": refs[0]["name"]}, None, "partial"):
            with self.subTest(first=first):
                check({**payload, "candidate_refs": [first, *refs[1:]]}, 1)
        self.change("DELETE FROM executor_gds_candidate WHERE artifact_name='epics.md'")
        check({**payload, "candidate_refs": [None, None, refs[-1]]}, 1)
        self.change("DELETE FROM executor_gds")
        check({**payload, "candidate_refs": [None, *refs[1:]]}, 1)
        check({**payload, "result_id": "other"}, 0)
        for invalid in ([], [None, "partial"], {"first": refs[0]}, None):
            check({**payload, "candidate_refs": invalid}, 0)
        self.change("UPDATE executor_parent_result SET payload='broken'")
        self.assertEqual(self.request()["unverified_count"], 0)
        self.change("DELETE FROM executor_parent_result")
        self.assertEqual((self.items(), self.request()["unverified_count"]), ([], 0))

    def test_damaged_or_unpublished_rows_never_supply_originals(self):
        self.start()
        self.release("safe")
        safe, = self.items()
        for index, statement in enumerate((
            "UPDATE executor_gds_candidate SET markdown='altered' WHERE task_id=?",
            "UPDATE executor_parent_result SET payload=json_remove(payload, '$.candidate_refs') WHERE task_id=?",
            "UPDATE executor_parent_result SET payload='broken' WHERE task_id=?",
            "UPDATE executor_task SET status='running' WHERE task_id=?",
            "UPDATE executor_gds_candidate SET operation_id='other' WHERE task_id=?",
            "UPDATE executor_parent_result SET result_id='other' WHERE task_id=?",
            "UPDATE executor_gds SET workflow_id='unregistered' WHERE task_id=?",
        )):
            with self.subTest(statement=statement):
                task = self.release(f"damaged-{index}")
                stale = next(item for item in self.items() if item["task_id"] == task["task_id"])
                self.change(statement, (task["task_id"],))
                self.assertEqual(self.items(), [safe])
                with self.assertRaisesRegex(ProjectError, "verified version"):
                    self.original(stale)

    def test_generated_sources_require_every_published_ancestor_and_original(self):
        self.start(ready=True)
        publish_brief(fixture_store(self), 0)
        root = self.release("source", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.release("edit", "gds-gdd", source_id=source["id"])
        _, derived = self.request(EVENTS_ROUTE)["design_inputs"]
        self.release("pair", "gds-ux", source_id=derived["id"])
        self.release("independent")
        safe = [item for item in self.items() if item["workflow_id"] == BRIEF]
        self.assertEqual(len(safe), 2)
        self.assertEqual(len(self.items()), 10)
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            payload, = db.execute("SELECT payload FROM executor_parent_result WHERE task_id=?",
                                  (root["task_id"],)).fetchone()
        original = json.loads(payload)
        for invalid in (
            "broken", "{}", json.dumps({**original, "candidate_refs": ["bad"]}),
            json.dumps({**original, "candidate_refs": original["candidate_refs"][:-1]}),
            json.dumps({**original, "result_id": "0" * 64}),
            json.dumps({**original, "source_contract": True}),
            *(json.dumps({key: value for key, value in original.items() if key != missing})
              for missing in ("records", "workflow_step", "record_count")),
            *(json.dumps({**original, **invalid}) for invalid in (
                {"records": {}}, {"workflow_step": " "}, {"record_count": False},
                {"record_count": 1}, {"records": [{}], "record_count": 1},
            )),
        ):
            with self.subTest(payload=invalid[:10]):
                self.change("UPDATE executor_parent_result SET payload=? WHERE task_id=?", (invalid, root["task_id"]))
                self.assertEqual(self.items(), safe)
                self.assertEqual(self.original(next(i for i in safe if i["operation_id"] == "independent"))["markdown"], "# brief.md\nFictional design")
                with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
                    for item in (source, derived):
                        with self.assertRaises(ProjectError):
                            select_design_input(db, self.harbor["id"], 0, item["id"], self.workspace.id)
                self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        self.change("UPDATE executor_parent_result SET payload=? WHERE task_id=?", (payload, root["task_id"]))
        self.assertEqual(len(self.items()), 10)
        self.change("DELETE FROM executor_gds_candidate WHERE artifact_name='epics.md' AND task_id=?",
                    (root["task_id"],))
        self.assertEqual(self.items(), safe)
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])

    def test_late_root_is_history_and_cannot_legitimize_a_dependency(self):
        self.start(ready=True)
        publish_brief(fixture_store(self), 0)
        root = self.release("origin", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.release("dependent", "gds-ux", source_id=source["id"])
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.current_revision',json('false')) "
                    "WHERE task_id=?", (root["task_id"],))
        archived = [i for i in self.items() if i["workflow_id"] != BRIEF]
        self.assertEqual(len(archived), 3)
        self.assertEqual({item["publication"] for item in archived}, {"late"})
        with self.assertRaises(ProjectError):
            self.release("cannot-use-late", "gds-ux", source_id=source["id"])
        self.assertEqual(len(self.calls), 2)

    def test_unrelated_result_and_other_workspaces_are_excluded(self):
        self.start()
        self.release("saved")
        other = self.runtime(lambda work, _: None)
        other.workspace = type(self.workspace)(id="other", record=self.workspace.record)
        self.assertEqual(other.dispatch(catalog.LIST_ROUTE, self.index, self.scope(self.harbor))["artifacts"], [])

        def answer(work, _):
            work.transition("running", session_id="unrelated")
            return {"text": json.dumps({"records": [gds.RECORD]})}

        self.api.adapters["opencode"] = answer
        task = self.request(RUN_ROUTE, operation_id="other", prompt="Private question.", base_revision=0)
        self.wait(self.api, task, "completed")
        self.assertEqual(len(self.items()), 1)
        self.assertNotIn(task["task_id"], json.dumps(self.items()))
        self.assertEqual(self.request()["unverified_count"], 0)
