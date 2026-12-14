"""Verify scoped original bytes and exact-version provenance (AD-6, ADR-0011, ADR-0031, ADR-0035)."""

from base64 import b64decode
from hashlib import sha256
import json
from unittest.mock import patch

from workbench import artifact_lineage, artifact_revisions
from workbench.execution import EVENTS_ROUTE, ExecutionIntent, ExecutionStore
from workbench.gds_sources import select_design_input
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture, gds


class LegacyOriginalTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start()

    def test_linked_result_needs_the_referenced_brief_even_if_the_receipt_is_unchanged(self):
        from workbench.tests.gds_publication_fixture import DRAFT_BODY, fixture_store, link_brief

        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "legacy", 0, IntakeContent.txt("Game.txt", DRAFT_BODY.encode())))
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        link = link_brief(fixture_store(self), source)
        task = self.release("linked", "gds-ux", source_id=source["id"])
        linked = [i for i in self.items() if i["task_id"] == task["task_id"]]
        self.assertEqual(len(linked), 2)
        self.change("UPDATE executor_gds_candidate SET markdown='changed' WHERE candidate_id=?",
                    (link["source"]["version_id"],))
        self.assertEqual([i["version_id"] for i in self.items()], [link["target"]["version_id"]])
        with self.assertRaises(ProjectError):
            self.original(linked[1])

    def test_linked_branch_verifies_the_dispatch_receipt_before_publication(self):
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources
        from workbench.tests.gds_publication_fixture import DRAFT_BODY, fixture_store, link_brief

        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "legacy", 0, IntakeContent.txt("Draft.txt", DRAFT_BODY.encode())))
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        store = fixture_store(self)
        link = link_brief(store, source)
        intent = ExecutionIntent.from_payload(dict(self.scope(self.harbor), workflow_id="gds-ux",
            prompt="Design UX", base_revision=1, source_id=source["id"], operation_id="linked"), resume=False)
        task, _ = store.register(intent)
        task = store.transition(task, "running", session_id="ux-session")
        docs = store.load_workflow(task, gds.SyntheticRegistry()).documents
        evidence = gds_evidence_sources(task, docs, None)
        files = [{k: item[k] for k in ("source_id", "name", "sha256")} for item in evidence]
        result = {**gds_evidence_result(task, evidence, []), "workflow_step": "fixture",
                  "selected_source": {"id": source["id"], "files": files}}
        # A new, individually valid receipt for the same two versions is not the dispatched relation.
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, _):
            db.execute("DELETE FROM artifact_reuse WHERE operation_id=?", (link["operation_id"],))
            replacement = artifact_lineage._receipt(store.scope, link["target"], link["source"],
                                                    "later-confirmation", link["verified_utc"])
            artifact_lineage._insert(db, store.scope, replacement)
        with self.assertRaises(ProjectError) as caught:
            store.complete(task, result, (("DESIGN.md", "Design"), ("EXPERIENCE.md", "Experience")))
        self.assertEqual(caught.exception.code, "artifact_unavailable")
        self.assertFalse([i for i in self.items() if i["task_id"] == task["task_id"]])

    def test_original_bytes_versus_text_with_same_name_across_projects_and_versions(self):
        text = "# Harbor\r\n\u7801\u5934\r\n"
        for revision, encoding in enumerate(("gb18030", "utf-8-sig", "utf-16", "utf-32", "utf-8")):
            data = text.encode(encoding)
            original = IntakeContent.txt("Old.txt", data)
            submission = IntakeSubmission(f"import-{revision}", revision, original)
            self.index.submit_intake("Harbor", self.harbor["id"], submission)
            self.index.submit_intake("Harbor", self.harbor["id"], submission)
            self.index.submit_intake("Clock", self.clock["id"], submission)
            items = self.items()
            self.assertEqual(len(items), revision + 1)
            item, = [entry for entry in items if entry["base_revision"] == revision + 1]
            self.assertNotIn("original_base64", item)
            self.assertIsNone(item["task_id"])
            self.assertEqual(item["origin_status"], "unverified")
            self.assertEqual(item["status"], "review")
            self.assertEqual(item["sha256"], sha256(data).hexdigest())
            self.assertEqual(item["encoding"], original.encoding)
            preview = self.original(item)
            self.assertEqual(preview["markdown"], text)
            self.assertEqual(b64decode(preview["original_base64"]), data)
            with self.assertRaises(ProjectError):
                self.original(item, self.clock)
            with self.assertRaises(ProjectError) as error:
                self.request(artifact_revisions.ROUTE, operation_id="manual", markdown="Wrong",
                             **{key: item[key] for key in ("filename", "version_id", "sha256")})
            self.assertEqual(error.exception.code, "artifact_read_only")
        self.assertEqual(self.calls, [])

    def test_recovery_interruption_and_two_reopens_preserve_captured_originals(self):
        folder = self.index.workspace / "Old"
        folder.mkdir()
        files = {"gdd.txt": b"\xef\xbb\xbf# Legacy\r\n", "epics.md": b"Old epics", "decision-log.md": b"Old notes"}
        for name, data in files.items():
            (folder / name).write_bytes(data)
        with patch("workbench.projects.list_design_inputs", side_effect=RuntimeError("Interrupted")):
            with self.assertRaisesRegex(RuntimeError, "Interrupted"):
                self.index.open("Old")
        before = None
        for _ in range(2):
            self.api.close()
            self.start()
            project = self.index.open("Old")["project"]
            items = self.request(project=project)["artifacts"]
            self.assertEqual(len(items), len(files))
            self.assertEqual(len({i["result_id"] for i in items}), 1)
            self.assertTrue(all(i["saved_utc"] is None for i in items))
            self.assertEqual({i["origin_status"] for i in items}, {"unverified"})
            self.assertEqual(items, before or items)
            before = items
            source, = project["design_inputs"]
            with self.index.project_observation("Old", project["id"]) as (db, *_):
                direct = select_design_input(db, project["id"], 1, source["id"], self.workspace.id)
                self.assertEqual({d.name: d.original for d in direct}, files)
                self.assertEqual(db.execute("SELECT count(*) FROM gds_recovered").fetchone()[0], 3)
            for item in items:
                data = files[item["filename"]]
                self.assertEqual(b64decode(self.original(item, project)["original_base64"]), data)
                self.assertEqual((folder / item["filename"]).read_bytes(), data)
            self.assertEqual(project["revision"], 1)
            self.assertEqual(self.calls, [])

    def test_invalid_missing_or_inconsistent_snapshots_never_gain_a_version(self):
        folder = self.index.workspace / "Unreadable"
        folder.mkdir()
        (folder / "gdd.txt").write_bytes(b"\0\0")
        project = self.index.open("Unreadable")["project"]
        result = self.request(project=project)
        self.assertEqual(result["artifacts"], [])
        self.assertEqual(result["unverified_count"], 1)
        with self.assertRaises(ProjectError) as error:
            IntakeContent.txt("Old.txt", b"\0\0")
        self.assertEqual(error.exception.code, "invalid_txt")
        source = IntakeContent.txt("Old.txt", b"New harbor")
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("current", 0, source))
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("competing", 0, source))
        item, = self.items()
        self.change("UPDATE intake_source SET text='Different' WHERE disposition='current'")
        self.assertEqual(self.request()["unverified_count"], 1)
        self.assertEqual(self.items(), [])
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        with self.assertRaises(ProjectError):
            self.original(item)


class PublicationLineageTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start(ready=True)

    def primary(self, operation, name="gdd.md"):
        return next(item for item in self.items() if item["operation_id"] == operation and item["native_name"] == name)

    def test_group_identity_distinguishes_candidate_file_and_design_ids_for_two_shared_derivatives(self):
        self.release("brief")
        self.release("source", "gds-gdd")
        root = self.primary("source")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.release("left", "gds-gdd", source_id=source["id"])
        self.release("right", "gds-gdd", source_id=source["id"])
        left, right = self.primary("left"), self.primary("right")
        originals = {item["version_id"]: item for item in self.items() if item["operation_id"] == "source"}
        before = [self.original(target)["lineage"] for target in (left, right)]
        for target, lineage in zip((left, right), before):
            self.assertEqual(lineage["project_id"], self.harbor["id"])
            self.assertEqual(lineage["gdd_version_id"], target["version_id"])
            self.assertEqual({member["group_id"] for member in lineage["members"]}, {target["result_id"]})
            self.assertEqual(len(lineage["members"]), 3)
            *refs, brief = lineage["sources"]
            self.assertEqual(brief["version_id"], self.primary("brief", "brief.md")["version_id"])
            self.assertEqual(len(refs), 3)
            self.assertEqual({ref["group_id"] for ref in refs}, {root["result_id"]})
            self.assertEqual(len({ref["source_id"] for ref in refs}), 3)
            for ref in refs:
                item = originals[ref["version_id"]]
                for key in ("filename", "native_name", "artifact_id", "sha256"):
                    self.assertEqual(ref[key], item[key])
                self.assertEqual(len({ref["source_id"], source["id"], ref["version_id"]}), 3)
        self.assertNotIn(right["version_id"], json.dumps(before[0]))
        self.assertNotIn(left["version_id"], json.dumps(before[1]))
        changed = self.request(artifact_revisions.ROUTE, operation_id="change", markdown="An independent draft",
                               new_filename="New.md", **{k: root[k] for k in ("version_id", "filename", "sha256")})["artifact"]
        self.assertEqual([self.original(target)["lineage"] for target in (left, right)], before)
        edited = self.original(changed)["lineage"]
        self.assertEqual([item["version_id"] for item in edited["sources"]], [root["version_id"]])
        self.assertEqual([item["version_id"] for item in edited["members"]], [changed["version_id"]])
        self.assertEqual(edited["gdd_version_id"], changed["version_id"])
        link = next(entry for entry in self.request(EVENTS_ROUTE)["design_inputs"] if entry["task_id"] == left["task_id"])
        self.release("pair", "gds-ux", source_id=link["id"])
        pair = self.original(self.primary("pair", "EXPERIENCE.md"))["lineage"]
        self.assertEqual(pair["gdd_version_id"], left["version_id"])
        self.assertEqual({item["native_name"] for item in pair["members"]}, {"DESIGN.md", "EXPERIENCE.md"})
        self.assertEqual({item["group_id"] for item in pair["sources"]}, {left["result_id"]})
        self.assertNotIn(right["version_id"], json.dumps(pair))

    def test_design_record_locations_are_reverified_with_their_own_member_on_reopen(self):
        self.release("brief")
        self.release("source", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]

        def adapter(work, _):
            work.transition("running", session_id="synthetic-citation")
            member = work.workflow.evidence_sources(work.task, work.prompt)[1]
            record = {"topic": "core_loop", "finding": "confirmed", "decision": "retain",
                      "source_refs": [{"source_id": member["source_id"], "line": 1, "quote": "epics.md"}]}
            return gds.native_text("completed", "SKILL.md", artifacts=work.workflow.filenames, records=[record])

        self.api.adapters["opencode"] = adapter
        task = self.release("pair", "gds-ux", source_id=source["id"])
        pair = self.primary("pair", "DESIGN.md")
        self.assertEqual(len(self.items()), 6)
        self.change("UPDATE executor_parent_result SET payload=json_set(payload, '$.records[0].sources[0].line', 2) "
                    "WHERE task_id=?", (task["task_id"],))
        self.assertEqual(len(self.items()), 4)
        with self.assertRaises(ProjectError):
            self.original(pair)

    def test_interrupt_or_mismatched_manifest_never_publishes_partial_groups(self):
        self.release("independent")
        safe, = self.items()
        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "synthetic-worker")
        intent = ExecutionIntent.from_payload({
            **self.scope(self.harbor), "operation_id": "group", "base_revision": 0,
            "prompt": "Test case", "workflow_id": "gds-gdd",
        }, resume=False)
        task, _ = store.register(intent)
        task = store.transition(task, "running", session_id="synthetic-session")
        workflow = store.load_workflow(task, gds.SyntheticRegistry())
        reply = gds.native_text("completed", "SKILL.md", artifacts=workflow.filenames)
        from workbench.tests.gds_publication_fixture import DRAFT_BODY
        data = json.loads(reply["text"])
        next(i for i in data["artifacts"] if i["name"] == "gdd.md")["markdown"] = DRAFT_BODY
        _, result, materials = workflow.parse_result(task, "Test case", json.dumps(data))
        with patch.object(artifact_lineage, "save_manifest", side_effect=RuntimeError("Interrupted")):
            with self.assertRaisesRegex(RuntimeError, "Interrupted"):
                store.complete(task, result, materials)
        with patch.object(artifact_lineage, "save_manifest", return_value=None):
            with self.assertRaisesRegex(ProjectError, "project data"):
                store.complete(task, result, materials)
        self.assertEqual(self.items(), [safe])
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            for table in ("executor_gds_candidate", "executor_parent_result", "artifact_group"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1)
        store.complete(task, result, materials)
        root = self.primary("group")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        self.release("pair", "gds-ux", source_id=source["id"])
        self.change("UPDATE artifact_group SET manifest=json_set(manifest,'$.members[0].filename','wrong.md') "
                    "WHERE result_id=?", (root["result_id"],))
        self.assertEqual(self.items(), [safe])
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        self.assertEqual(self.request()["unverified_count"], 2)
