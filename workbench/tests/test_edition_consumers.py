"""Service consumption checks for thread-bound drafts (ADR-0055)."""

from workbench import artifact_mentions, artifact_revisions, delivery_selection as selection
from unittest.mock import patch

from workbench import delivery_match, delivery_preflight, edition_scope, guide_inputs, project_chat, rule_checks
from workbench.paths import ProjectError
from workbench.tests import test_working_versions as editions


class EditionConsumers(editions.CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start(ready=True)

    create = editions.WorkingVersions.create
    version = editions.WorkingVersions.version
    source = editions.WorkingVersions.source
    seed = editions.WorkingVersions.seed

    def guide(self, thread):
        return self.request(project_chat.HISTORY_ROUTE, thread_id=thread)["guide_inputs"]

    def tree(self, thread):
        return self.request(selection.READ, thread_id=thread)

    def test_explicit_checks_open_only_on_the_checked_edition_without_scheduling_save_jobs(self):
        owner = self.seed()
        copied = self.create("copy", self.source(owner))
        for index, thread in enumerate((copied, owner, copied)):
            if index:
                original = self.original({"version_id": self.source(thread)["gdd"]})
                editions.WorkingVersions.edit(self, thread, original, "edit"+str(index),
                                              original["markdown"] + "\nNew revision.")
            draft, = self.guide(thread)["drafts"]
            key = dict(thread_id=thread, source_id=draft["source_id"], source_revision=draft["source_revision"])
            self.assertFalse(self.request(rule_checks.CHECK_VIEW_ROUTE, **key)["save_evidence"])
            receipt = self.request(rule_checks.CHECK_ROUTE, operation_id="check"+str(index), base_revision=0, **key)
            for _ in range(2):
                observed = self.request(rule_checks.CHECK_VIEW_ROUTE, **key)
                self.assertEqual(observed["history"][0]["result_id"], receipt["result_id"])
                saved = observed["save_evidence"]
                self.assertEqual(saved["version_id"], draft["version_id"])
                self.assertEqual(saved["jobs"], [])
                self.assertEqual(set(observed["layers"]), {"G1", "G2", "G3", "G4"})
                self.assertNotIn("mechanics", saved)

    def test_guide_and_delivery_follow_working_originals(self):
        owner = self.seed()
        blank = self.create("blank")
        copied = self.create("copy", self.source(owner))
        self.assertEqual(self.guide(blank)["briefs"], [])
        self.assertEqual(self.guide(blank)["drafts"], [])
        self.assertEqual(self.guide(blank)["interviews"], {})
        empty = self.tree(blank)
        self.assertIsNone(empty["root_id"])
        self.assertEqual(empty["roots"], [])
        self.assertFalse(empty["eligible"])
        for thread in (owner, copied, owner):
            head = self.source(thread)
            choices = self.guide(thread)
            self.assertEqual([i["version_id"] for i in choices["briefs"]], [head["brief"]])
            self.assertEqual([i["version_id"] for i in choices["drafts"]], [head["gdd"]])
            self.assertTrue(choices["drafts"][0]["ready"])
            view = self.tree(thread)
            self.assertEqual(view["root_id"], head["gdd"])
            self.assertEqual(view["pins"]["brief"]["id"], head["brief"])
            self.assertEqual(view["roots"], [])
            self.assertEqual(view["owner"]["current"], None)
            self.assertFalse(view["eligible"])
        self.assertEqual(len(self.calls), 2)

    def test_note_then_copy_and_edit_do_not_demote_another_thread(self):
        from workbench import gds_sources
        from workbench.intake import IntakeContent, IntakeSubmission

        owner = self.seed()
        original, = self.guide(owner)["drafts"]
        source = dict(thread_id=owner, source_id=original["source_id"], source_revision=0)
        self.request(rule_checks.CHECK_ROUTE, operation_id="first", base_revision=0, **source)
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("note", 0, IntakeContent.chat("Note.")))
        copy = self.create("copy", self.source(owner))
        self.assertEqual(self.guide(owner)["drafts"], [original])
        self.assertEqual(original["source_revision"], 0)
        copied, = self.guide(copy)["drafts"]
        self.assertEqual(copied["source_revision"], 1)
        self.assertNotEqual(copied["source_id"], original["source_id"])
        before = self.original(copied)
        editions.WorkingVersions.edit(self, copy, before, "edit", before["markdown"] + "\nLocal addition.")
        updated, = self.guide(copy)["drafts"]
        self.assertEqual(self.guide(owner)["drafts"], [original])
        tree = self.tree(owner)
        self.assertEqual(tree["root_id"], original["version_id"])
        self.assertFalse(any(g["actual"] == "historical" for g in tree["gaps"]))
        current = self.request(rule_checks.CHECK_VIEW_ROUTE, **source)
        self.assertEqual((current["project_revision"], current["source_status"], len(current["history"])),
                         (1, "current", 1))
        self.request(rule_checks.CHECK_ROUTE, operation_id="again", base_revision=1, **source)
        archived = dict(thread_id=copy, source_id=copied["source_id"], source_revision=1)
        with self.assertRaises(ProjectError):
            self.request(rule_checks.CHECK_ROUTE, operation_id="old", base_revision=1, **archived)
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, project, path, _):
            available = gds_sources.current_design_inputs(db, self.harbor["id"], self.workspace.id)
            self.assertEqual({i["id"] for i in available}, {original["source_id"], updated["source_id"]})
        self.assertEqual(len(self.calls), 2)

    def test_mismatched_heads_rejected_before_conversation_and_review(self):
        owner = self.seed()
        copied = self.create("copy", self.source(owner))
        other = self.source(owner)
        for selection_, text in [({"brief": other["brief"]}, "Create GDD"),
                                 ({"draft": other["gdd"]}, "Create UX")]:
            with self.assertRaises(ProjectError):
                self.request(project_chat.SEND_ROUTE, thread_id=copied, operation_id="wrong-chat", kind="design",
                             design_selection=selection_, text=text, base_revision=0)
        with self.assertRaises(ProjectError):
            self.request(selection.CHANGE, thread_id=copied, action="root", version_id=other["gdd"],
                         generation=0, operation_id="wrong-root")
        self.assertEqual(self.request(project_chat.HISTORY_ROUTE, thread_id=copied)["turns"], [])
        self.assertEqual(len(self.calls), 2)

    def test_checks_and_mentions_do_not_cross_versions_or_survive_an_edit(self):
        owner = self.seed()
        copied = self.create("copy", self.source(owner))
        draft = self.guide(copied)["drafts"][0]
        source = dict(source_id=draft["source_id"], source_revision=0)
        first = self.request(rule_checks.CHECK_VIEW_ROUTE, thread_id=copied, **source)
        self.assertEqual((first["source_status"], first["history"]), ("current", []))
        with self.assertRaises(ProjectError):
            self.request(rule_checks.CHECK_ROUTE, operation_id="no-thread", base_revision=0, **source)
        with self.assertRaises(ProjectError):
            self.request(rule_checks.CHECK_ROUTE, thread_id=owner, operation_id="check", base_revision=0, **source)
        self.request(rule_checks.CHECK_ROUTE, thread_id=copied, operation_id="check", base_revision=0, **source)
        self.assertEqual(len(self.request(rule_checks.CHECK_VIEW_ROUTE, thread_id=copied, **source)["history"]), 1)
        before = self.original(draft)
        after = self.request(artifact_revisions.ROUTE, action="edit", operation_id="edit", thread_id=copied,
                             markdown=before["markdown"]+"\nNew line.", **artifact_revisions._ref(before))["artifact"]
        with self.assertRaises(ProjectError):
            self.request(rule_checks.CHECK_ROUTE, thread_id=copied, operation_id="old", base_revision=0, **source)
        self.assertEqual(self.tree(copied)["root_id"], after["version_id"])
        self.assertFalse(self.tree(copied)["eligible"])
        self.assertEqual(self.tree(owner)["root_id"], self.source(owner)["gdd"])
        options = self.request(artifact_mentions.ROUTE, slot="chat", pins={}, child=None, checkpoint=None,
                               thread_id=copied, text="Discuss")["artifacts"]
        ids = {i["version_id"] for i in options}
        self.assertIn(after["version_id"], ids)
        self.assertNotIn(before["version_id"], ids)
        self.assertNotIn(self.source(owner)["gdd"], ids)

    def test_latest_usable_extraction_wins_and_no_selection_is_written(self):
        thread = self.seed()
        results = {key: dict(task_id="task-"+key, result_id=key, input_scope={"kind": "complete_gdd"},
                             mechanisms=[{"id": "play"}]) for key in ("older", "new", "damaged")}

        def classify(row, *args, **kwargs):
            issues = [{"code": "incomplete"}] if row["result_id"] == "damaged" else []
            return {"result_id": row["result_id"]}, {"issues": issues}

        with patch.object(delivery_match.evidence, "_mechanics", return_value=results), \
                patch.object(delivery_match.prototype_gate, "classify", side_effect=classify), \
                patch.object(delivery_match.prototype_gate, "describe", return_value={}), \
                patch.object(delivery_match, "_decisions", return_value={"combination": {"blockers": []}}):
            view = self.tree(thread)
        self.assertEqual(view["pins"]["mechanics"]["id"], "new")
        self.assertEqual([i["id"] for i in view["options"]["mechanics"]], ["new"])
        self.assertFalse(any(g["actual"] == "conflicting_extractions" for g in view["gaps"]))
        self.assertEqual(view["generation"], 0)
        self.assertEqual(len(self.calls), 2)

    def test_branch_rechecks_pinned_copy_and_foreign_preflight_is_denied(self):
        thread = self.seed()
        owned = self.source(thread)
        copy = self.create("copy", owned)
        local = self.source(copy)
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, project, path, _):
            scope = (self.workspace.id, self.harbor["id"])
            turn = {"thread_id": copy, "text": "Create UX"}
            context = {}
            guide_inputs.prepare(db, scope, turn, context, False, None)
            self.assertEqual(context["guide"]["draft"]["version_id"], local["gdd"])
            with self.assertRaises(ProjectError):
                guide_inputs.verify_saved(db, scope, dict(turn, thread_id=thread), context["guide"])
            with edition_scope.bind(copy), self.assertRaises(ProjectError):
                delivery_match.evaluate(db, scope, project, path, owned["gdd"], {}, match=True)
        with self.assertRaises(ProjectError):
            self.request(delivery_preflight.ROUTE, thread_id=copy, operation_id="stale-suggestion",
                         version_id=owned["gdd"], sha256=self.original({"version_id": owned["gdd"]})["sha256"],
                         line=1, issue="trigger", action="suggest", budget=True)
        with self.assertRaises(ProjectError):
            self.request(project_chat.SEND_ROUTE, thread_id=copy, operation_id="rewrite-brief",
                         kind="design", text="Create a game brief", base_revision=0)
        self.assertEqual(self.source(copy), local)
        self.assertEqual(len(self.calls), 2)
