"""Direct input and original lineage must use the same scoped capture (AD-6, ADR-0011, ADR-0031)."""

from base64 import b64decode
from unittest.mock import patch

from workbench import artifact_revisions
from workbench.execution import EVENTS_ROUTE, RUN_ROUTE
from workbench.tests.gds_publication_fixture import DRAFT_BODY, fixture_store, link_brief
from workbench.gds_sources import current_design_inputs, select_design_input
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture


class IntakeLineageTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.index.workspace_id = self.workspace.id
        self.start()

    def test_future_txt_cannot_hide_the_valid_boundary_or_be_used_directly(self):
        valid = self.upload("Valid", 0)
        future = self.upload("Future", 1)
        self.change("UPDATE intake_source SET revision=7, base_revision=6 WHERE operation_id='Future'")
        self.assertEqual([item["id"] for item in self.current()], [valid["design_id"]])
        self.assertEqual(self.request()["unverified_count"], 1)
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            with self.assertRaises(ProjectError):
                select_design_input(db, self.harbor["id"], 7, future["design_id"], self.workspace.id)

    def test_late_recovery_cannot_hide_a_valid_generated_choice(self):
        from workbench.gds_sources import eligible_edits
        self.upload("Valid", 0)
        self.release("brief")
        self.release("generated", "gds-gdd")
        expected = self.current()
        self.assertEqual([item["kind"] for item in expected], ["intake", "generated"])
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("Chat", 1, IntakeContent.chat("More")))
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            accepted, generated = eligible_edits(db, [*expected, {"revision": 2, "kind": "recovered"}], None)
            self.assertEqual(accepted + generated, expected)

    def recover(self):
        folder = self.index.workspace / "Old"
        folder.mkdir()
        (folder / "gdd.txt").write_bytes(DRAFT_BODY.encode())
        (folder / "epics.md").write_bytes(b"Dock")
        self.harbor = self.index.open("Old")["project"]
        source, = self.harbor["design_inputs"]
        return source["id"]

    def upload(self, name, revision, parent=None):
        data = IntakeContent.txt(name + ".txt", b"\xef\xbb\xbfHarbor\r\n")
        project = self.harbor
        self.index.submit_intake(project["name"], project["id"], IntakeSubmission(name, revision, data, parent))
        return next(item for item in self.items() if item["operation_id"] == name)

    def test_bad_latest_txt_blocks_fallback_in_selection_and_recorded_edits(self):
        first = self.upload("First", 0)
        self.release("brief")
        self.release("generated", "gds-gdd")
        latest = self.upload("Latest", 1, first["design_id"])
        self.change("UPDATE intake_source SET text='different' WHERE operation_id='Latest'")
        intact = self.request(EVENTS_ROUTE)["design_inputs"]
        self.assertEqual([source["kind"] for source in intact], ["intake", "generated"])
        self.assertEqual(self.original(first)["markdown"], "Harbor\r\n")
        self.assertEqual(self.current(), [])
        self.assertTrue(all(source["edit_blocked"] for source in intact))
        for source in intact:
            with self.assertRaisesRegex(ProjectError, "current GDD"):
                self.upload("Stale", 2, source["id"])
        self.release("independent", "gds-gdd")
        generated, = self.current()
        self.assertEqual((generated["revision"], generated["kind"]), (2, "generated"))
        child = self.upload("Next", 2, generated["id"])
        self.assertEqual(self.original(child)["source_id"], generated["id"])
        for source in (*intact, {"id": latest["design_id"]}):
            self.change("UPDATE intake_source SET edit_source_id=? WHERE operation_id='Next'", (source["id"],))
            detail = self.original(child)
            self.assertIsNone(detail["source_id"])
            self.assertEqual(detail["lineage"]["unverified_count"], 1)

    def current(self):
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            return current_design_inputs(db, self.harbor["id"], self.workspace.id)

    def test_chat_and_competing_input_do_not_displace_a_verified_txt(self):
        first = self.upload("First", 0)
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("Chat", 1, IntakeContent.chat("Note")))
        competing = IntakeSubmission("Other", 1, IntakeContent.txt("Other.txt", b"Other"))
        self.index.submit_intake("Harbor", self.harbor["id"], competing)
        self.assertEqual([row["id"] for row in self.current()], [first["design_id"]])
        child = self.upload("Next", 2, first["design_id"])
        self.assertEqual(self.original(child)["source_id"], first["design_id"])

    def test_late_recovery_never_replaces_an_accepted_txt_in_the_project_or_event_pickers(self):
        from workbench.design_flow import DESIGN_FLOW_ROLE
        from workbench.execution import ExecutionIntent, ExecutionStore
        from workbench.gds_workflow import WorkflowRequest
        from workbench.mechanics import MECHANICS_ROUTE
        from workbench.tests.test_gds_execution import SyntheticRegistry
        from workbench.pillars import PILLAR_ROUTE

        for later in (False, True):
            name = "Later" if later else "Same"
            folder = self.index.workspace / name
            folder.mkdir()
            path = folder / "gdd.txt"
            path.write_bytes(b"\0\0")
            self.harbor = self.index.open(name)["project"]
            self.assertEqual(self.harbor["design_inputs"], [])
            txt = self.upload("Original", 1)
            project_id = self.harbor["id"]
            if later:
                self.index.submit_intake(name, project_id, IntakeSubmission("Chat", 2, IntakeContent.chat("Later")))
            path.write_bytes(b"Old material")
            project = self.index.open(name)["project"]
            inputs = project["design_inputs"]
            self.assertEqual(inputs, self.request(EVENTS_ROUTE)["design_inputs"])
            restored, = (item for item in inputs if item["kind"] == "recovered")
            self.assertEqual(restored["revision"], 3 if later else 2)
            with self.index.project_observation(name, project_id) as (db, *_):
                eligible = current_design_inputs(db, project_id, self.workspace.id)
                self.assertEqual([item["id"] for item in eligible], [txt["design_id"]])
                raw, = select_design_input(db, project_id, restored["revision"], restored["id"], self.workspace.id)
                self.assertEqual(raw.original, b"Old material")
            with self.subTest(later=later):
                self.assertEqual([item for item in inputs if not item.get("edit_blocked")], eligible)
            store = ExecutionStore(self.index, name, project_id, self.workspace.id,
                                   self.workspace.record.parent, "fixture")
            revision = project["revision"]
            main, _ = store.register(ExecutionIntent("main", "Draft.", revision, None, role=DESIGN_FLOW_ROLE))
            main = store.transition(main, "running", session_id="fixture-main")
            turn = store.load_design_flow(main, SyntheticRegistry.routes())
            with self.subTest(stage="proposal", later=later):
                self.assertEqual(turn.sources, () if later else (txt["design_id"],))
                self.assertNotIn(restored["id"], turn.schema["properties"]["source_id"]["enum"])
            optional = WorkflowRequest("gds-create-narrative", "create", restored["id"])
            with self.assertRaisesRegex(ProjectError, "current GDD"):
                store.register(ExecutionIntent("direct", "Draft.", revision, None, optional))
            with self.assertRaisesRegex(ProjectError, "current GDD"):
                store.delegate(main, optional, "Draft.")
            self.assertEqual([t["task"]["task_id"] for t in store.read(self.scope(project))["tasks"]], [main["task_id"]])
            validate = WorkflowRequest("gds-gdd", "validate", restored["id"])
            task, _ = store.register(ExecutionIntent("check", "Check.", revision, None, validate))
            self.assertEqual(store.load_workflow(task, SyntheticRegistry()).documents[0].original, b"Old material")
            for route, code in ((MECHANICS_ROUTE, "mechanics_source_mismatch"), (PILLAR_ROUTE, "pillar_source_mismatch")):
                with self.assertRaises(ProjectError) as error:
                    self.request(route, operation_id=code, base_revision=project["revision"], source_id=restored["id"])
                self.assertEqual(error.exception.code, code)
            with self.assertRaisesRegex(ProjectError, "current GDD"):
                self.upload("Rejected", project["revision"], restored["id"])
            edited = self.upload("Accepted", project["revision"], txt["design_id"])
            self.assertEqual(edited["source_id"], txt["design_id"])
        self.assertEqual(self.calls, [])

    def test_recovery_declaration_must_match_for_browsing_validation_and_derivatives(self):
        source = self.recover()
        identifier = self.harbor["id"]
        link_brief(fixture_store(self), self.harbor["design_inputs"][0])
        brief, = [i for i in self.items() if i["native_name"] == "brief.md"]
        task = self.request(RUN_ROUTE, operation_id="derived", prompt="Design the dock.",
                            workflow_id="gds-ux", base_revision=1, source_id=source)
        self.wait(self.api, task, "completed")
        self.assertEqual(len(self.items()), 5)
        with self.index.project_transaction("Old", identifier) as (db, _):
            db.execute("UPDATE project SET design_source='gdd.md'")
        self.assertEqual(self.request()["unverified_count"], 2)
        self.assertEqual(self.items(), [brief])
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], [])
        with self.index.project_observation("Old", identifier) as (db, *_):
            with self.assertRaises(ProjectError) as rejected:
                select_design_input(db, identifier, 1, source, self.workspace.id)
            self.assertEqual(rejected.exception.code, "gds_source_mismatch")

    def test_explicit_edits_preserve_only_the_direct_group_and_do_not_replace_the_original(self):
        source = self.recover()
        originals = self.items()
        first = self.upload("First", 1, source)
        second = self.upload("Second", 2, first["design_id"])
        plain = self.upload("Plain", 3)
        self.assertEqual(self.original(plain)["lineage"]["sources"], [])
        for child, parents in ((first, originals), (second, [first])):
            preview = self.original(child)
            self.assertEqual(b64decode(preview["original_base64"]), b"\xef\xbb\xbfHarbor\r\n")
            self.assertEqual(preview["origin_status"], "unverified")
            self.assertEqual(preview["lineage"]["gdd_version_id"], child["version_id"])
            self.assertEqual(preview["source_id"], parents[0]["result_id"])
            self.assertEqual({(s["version_id"], s["group_id"], s["filename"]) for s in preview["lineage"]["sources"]},
                             {(p["version_id"], p["result_id"], p["filename"]) for p in parents})

    def test_an_edit_keeps_the_selected_parent_name_and_digest_even_after_a_valid_rename(self):
        first = self.upload("First", 0)
        child = self.upload("Next", 1, first["design_id"])
        before = self.original(child)
        parent, = before["lineage"]["sources"]
        self.assertEqual((parent["filename"], parent["version_id"]), ("First.txt", first["version_id"]))
        self.change("UPDATE intake_source SET filename='Renamed.txt' WHERE operation_id='First'")
        self.upload("Next", 1, first["design_id"])  # Replaying cannot refresh the original binding.
        renamed = self.original(child)
        self.assertEqual(renamed["lineage"]["sources"], [])
        self.assertIsNone(renamed["source_id"])
        self.assertEqual(renamed["lineage"]["unverified_count"], 1)
        self.assertEqual(renamed["original_base64"], before["original_base64"])
        self.change("UPDATE intake_source SET filename='First.txt' WHERE operation_id='First'")
        self.assertEqual(self.original(child), before)
        self.change("UPDATE intake_source SET original=?, encoding='utf-8', text='Other' WHERE operation_id='First'",
                    (b"Other",))
        self.assertIsNone(self.original(child)["source_id"])
        self.assertEqual(self.request()["unverified_count"], 1)

    def test_recovered_sidecar_loss_invalidates_the_link_without_changing_txt_bytes(self):
        source = self.recover()
        child = self.upload("Next", 1, source)
        self.assertEqual(len(self.original(child)["lineage"]["sources"]), 2)
        with self.index.project_transaction("Old", self.harbor["id"]) as (db, _):
            db.execute("DELETE FROM gds_recovered WHERE name='epics.md'")
        reread = self.original(child)
        self.assertIsNone(reread["source_id"])
        self.assertEqual(reread["lineage"]["sources"], [])
        self.assertEqual(b64decode(reread["original_base64"]), b"\xef\xbb\xbfHarbor\r\n")

    def test_same_name_edit_migrates_old_tables_atomically_and_does_not_adopt_unproven_links(self):
        first = self.upload("First", 0)
        data = IntakeContent.txt("First.txt", b"\xef\xbb\xbfHarbor\r\n")
        submit = IntakeSubmission("Second", 1, data, first["design_id"])
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, _):
            columns = {row["name"] for row in db.execute("PRAGMA table_info(intake_source)")}
            for name in ("lineage_version", "edit_manifest", "edit_source_id"):
                if name in columns:
                    db.execute(f"ALTER TABLE intake_source DROP COLUMN {name}")
        with patch("workbench.mechanics_revisions.reconcile", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.index.submit_intake("Harbor", self.harbor["id"], submit)
        self.assertEqual(self.items(), [first])
        saved = self.index.submit_intake("Harbor", self.harbor["id"], submit)
        self.assertEqual(self.index.submit_intake("Harbor", self.harbor["id"], submit), saved)
        self.assertFalse({"edit_manifest", "lineage_version"} & saved["source"].keys())
        child, = (item for item in self.items() if item["operation_id"] == "Second")
        self.assertEqual(self.original(child)["lineage"]["sources"][0]["version_id"], first["version_id"])
        self.assertNotEqual(child["version_id"], first["version_id"])
        self.change("UPDATE intake_source SET edit_manifest=NULL WHERE operation_id='Second'")
        self.assertIsNone(self.original(child)["source_id"])
        self.assertEqual(self.original(child)["lineage"]["unverified_count"], 1)
        self.change("UPDATE intake_source SET lineage_version=NULL")
        self.assertIsNone(self.original(child)["source_id"])

    def test_manual_gdd_edit_keeps_only_the_selected_parent(self):
        self.release("brief")
        self.release("generated", "gds-gdd")
        root, = [item for item in self.items() if item["native_name"] == "gdd.md"]
        source = {k: root[k] for k in ("version_id", "filename", "sha256")}
        revised = self.request(artifact_revisions.ROUTE, **source, operation_id="manual", markdown=DRAFT_BODY)["artifact"]
        manual, = [i for i in self.current() if i["id"] != root["design_id"]]
        child = self.upload("Edit", 0, manual["id"])
        self.assertEqual(child["source_id"], manual["id"])
        refs = self.original(child)["lineage"]["sources"]
        self.assertEqual([r["version_id"] for r in refs], [revised["version_id"]])
        self.assertIsNone(refs[0]["group_id"])
        self.assertEqual(self.original(revised)["lineage"]["sources"][0]["version_id"], root["version_id"])
        self.change("UPDATE artifact_revision SET markdown='Changed' WHERE operation_id='manual'")
        self.assertEqual(self.original(child)["lineage"]["unverified_count"], 1)

    def test_generated_design_uses_selected_group_and_its_saved_filenames(self):
        self.release("brief")
        self.release("first", "gds-gdd")
        self.release("second", "gds-gdd")
        parents = [i for i in self.items() if i["operation_id"] == "first"]
        source = next(i["design_id"] for i in parents if i["native_name"] == "gdd.md")
        child = self.upload("Edit", 0, source)
        self.assertEqual(child["source_id"], source)
        self.assertEqual({(s["version_id"], s["group_id"], s["filename"]) for s in self.original(child)["lineage"]["sources"]},
                         {(p["version_id"], p["result_id"], p["filename"]) for p in parents})
        self.change("DELETE FROM executor_gds_candidate WHERE task_id=? AND artifact_name='epics.md'",
                    (parents[0]["task_id"],))
        missing = self.original(child)
        self.assertEqual(missing["lineage"]["sources"], [])
        self.assertEqual(missing["lineage"]["unverified_count"], 1)
        self.assertIsNone(missing["source_id"])

    def test_unknown_legacy_future_and_stale_links_do_not_guess_a_parent(self):
        first = self.upload("One", 0)
        second = self.upload("Two", 1)
        third = self.upload("Three", 2, second["design_id"])
        for invalid in ("0" * 64, first["design_id"], third["design_id"]):
            with self.subTest(invalid=invalid):
                self.change("UPDATE intake_source SET edit_source_id=? WHERE operation_id='Three'", (invalid,))
                child = self.original(third)
                self.assertIsNone(child["source_id"])
                self.assertEqual(child["lineage"]["sources"], [])
                self.assertEqual(child["lineage"]["unverified_count"], 1)
                self.assertEqual(self.request()["unverified_count"], 1)
                with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
                    raw, = select_design_input(db, self.harbor["id"], 3, third["design_id"], self.workspace.id)
                    self.assertEqual(raw.name, "Three.txt")
        self.change("ALTER TABLE intake_source DROP COLUMN edit_source_id")
        self.assertEqual(self.request()["unverified_count"], 0)
        for item in self.items():
            self.assertIsNone(item["source_id"])
            self.assertEqual(self.original(item)["lineage"]["sources"], [])
