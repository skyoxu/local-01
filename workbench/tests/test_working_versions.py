"""Thread ownership, copies and local restores on controlled GDS publications (ADR-0055)."""

import unittest
from hashlib import sha256
from unittest.mock import patch

from workbench import artifact_catalog, artifact_revisions as revisions, delivery_tree, design_drafts
from workbench import project_chat, working_versions
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture
from workbench.tests import test_project_chat_branch as branch


class WorkingVersions(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start(ready=True)

    def create(self, op, source=None, title=""):
        return self.request(revisions.ROUTE, action="create", operation_id=op, title=title, source=source)["thread_id"]

    def version(self, thread):
        return next(v for v in self.request()["versions"] if v["thread_id"] == thread)

    def source(self, thread):
        version = self.version(thread)
        return {k: version[k] for k in ("thread_id", "brief", "gdd")}

    def seed(self, *, gdd=True):
        thread = self.create("seed", title="Harbor")
        self.release("brief")
        if gdd:
            self.release("design", "gds-gdd")
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, _):
            # The adapter publishes native artifacts. Stand in for the two chat delegation bindings.
            db.execute("""INSERT INTO project_chat_turn(workspace_id,project_id,thread_id,task_id,
                       operation_id,source_id,kind) SELECT workspace_id,project_id,?,task_id,
                       operation_id,-1,'design' FROM executor_task""", (thread,))
        return thread

    def test_numbered_blank_create_and_replay(self):
        first = self.create("a", title="Morning")
        second = self.create("b")
        self.assertEqual(first, self.create("a", title="Morning"))
        self.assertEqual(self.version(first)["title"], "Morning")
        self.assertEqual([self.version(key)["sequence"] for key in (first, second)], [1, 2])
        self.assertEqual(self.source(second), dict(thread_id=second, brief=None, gdd=None))
        with self.assertRaises(ProjectError):
            self.create("a", title="Evening")
        self.assertEqual(self.calls, [])

    def test_copies_keep_independent_text_and_local_binding(self):
        origin = self.seed()
        source = self.source(origin)
        copied = self.create("copy", source)
        self.assertEqual(copied, self.create("copy", source))
        version = self.version(copied)
        for kind in ("brief", "gdd"):
            before = self.original({"version_id": source[kind]})
            after = self.original({"version_id": version[kind]})
            self.assertNotEqual(before["version_id"], after["version_id"])
            self.assertNotEqual(before["artifact_id"], after["artifact_id"])
            self.assertEqual(after["markdown"], before["markdown"])
            self.assertEqual(sha256(after["markdown"].encode()).hexdigest(), before["sha256"])
            self.assertEqual(after["thread_id"], copied)
            self.assertIsNone(after["parent"])
            self.assertIsNone(after["task_id"])
            self.assertEqual(after["status"], "draft")
            self.assertEqual(version[kind+"_history"], [])
        self.assertEqual(self.request(project_chat.HISTORY_ROUTE, thread_id=copied)["turns"], [])
        scope = (self.workspace.id, self.harbor["id"])
        with self.index.project_transaction("Harbor", scope[1]) as (db, project):
            records, _ = revisions.history(db, scope, project)
            root = records[version["gdd"]]
            self.assertEqual(list(delivery_tree.brief_choices(db, scope, records, root)), [version["brief"]])
            self.assertEqual(design_drafts.brief_lineage(db, scope, records, root)["version_id"], version["brief"])
        self.assertEqual(len(self.calls), 2)

    def test_message_anchor_keeps_only_prior_material_and_reports_unknown_boundary(self):
        thread = self.seed()
        early, late, unknown = (self.create(op) for op in ("early", "late", "unknown"))
        scope = (self.workspace.id, self.harbor["id"])
        with self.index.project_transaction("Harbor", scope[1]) as (db, project):
            for target, key in ((early, "brief"), (late, "design"), (unknown, "lost")):
                anchor = dict(task_id=self.calls[0 if target == early else 1], operation_id=key)
                self.assertEqual(working_versions.fork(db, scope, project, thread, target, anchor), target == unknown)
        self.assertTrue(self.version(early)["brief"])
        self.assertIsNone(self.version(early)["gdd"])
        self.assertTrue(self.version(late)["gdd"])
        self.assertFalse(self.version(unknown)["brief"])

    def test_independent_copy_survives_lost_source_and_rejects_changed_receipts(self):
        source = self.source(self.seed())
        copied = self.create("copy", source)
        version = self.version(copied)
        self.change("UPDATE executor_gds_candidate SET markdown='lost' WHERE candidate_id=?", (source["brief"],))
        self.assertEqual(self.version(copied), version)
        self.change("UPDATE artifact_revision SET markdown='changed' WHERE version_id=?", (version["brief"],))
        self.assertIsNone(self.version(copied)["brief"])
        self.assertIsNone(self.version(copied)["gdd"])

    def test_brief_only_wrong_owner_and_atomic_copy(self):
        thread = self.seed(gdd=False)
        source = self.source(thread)
        copied = self.create("copy", source)
        self.assertTrue(self.version(copied)["brief"])
        self.assertIsNone(self.version(copied)["gdd"])
        for bad in (dict(gdd="1"*64), dict(thread_id=copied), dict(thread_id="a"*32), dict(brief=None)):
            with self.assertRaises(ProjectError):
                self.create("wrong", source | bad)
        with patch.object(revisions, "_publish", side_effect=RuntimeError("Injected failure")):
            with self.assertRaises(RuntimeError):
                self.create("failure", source)
        self.assertEqual(len(self.request()["versions"]), 2)
        self.assertEqual(len(self.items()), 2)


class FirstSend(unittest.TestCase):
    setUp = branch.BranchTests.setUp
    service = branch.BranchTests.service
    post = branch.BranchTests.post
    project = branch.BranchTests.project
    send = branch.BranchTests.send
    finished = branch.BranchTests.finished

    def test_first_main_turn_in_second_blank_thread(self):
        with self.service(branch.BranchTests.adapter) as instance:
            scope = self.project(instance, "Harbor")
            for op in ("one", "two"):
                created = self.post(instance, revisions.ROUTE, **scope, action="create",
                                    operation_id=op, title=op, source=None)
                thread = created["thread_id"]
                self.send(instance, scope, "send-"+op, "Hello", thread, main=True)
                turn = self.finished(instance, scope, "send-"+op)
                self.assertEqual(turn["thread_id"], thread)
                self.assertEqual(turn["task"]["status"], "completed")
