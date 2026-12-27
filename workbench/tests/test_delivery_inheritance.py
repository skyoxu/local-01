"""ADR-0031/32/35/52. Real publications, revision graph and frozen readback, synthetic decisions."""

from io import BytesIO
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from workbench import artifact_revisions, delivery_frozen, delivery_package, gds_sources, handoff_reader
from workbench import project_chat, project_options
from workbench.design_projection import gds_evidence_result, gds_evidence_sources
from workbench.execution import ExecutionIntent
from workbench.gds_workflow import WorkflowRequest
from workbench.paths import ProjectError
from workbench.tests.gds_publication_fixture import publish_brief, publish_draft
from workbench.tests.test_delivery_owner import OwnerFixture


class EditionFixture(OwnerFixture):
    def seed(self, multiple=False):
        self.index.set_executor(self.store.name, self.store.project_id, "codex")
        publish_brief(self.store, 1)
        task, _ = self.store.register(ExecutionIntent("parent", "Draft", 1, None, WorkflowRequest("gds-gdd", "draft", None)))
        task = self.store.transition(task, "running", session_id="fixture-parent")
        publish_draft(self.store, task, (("gdd.md", self.gdd), ("epics.md", "Players must reach the harbor."),
                                        ("decision-log.md", "Players must inspect the weather.")))
        self.origin = next(i for i in self.catalog() if i["operation_id"] == "parent" and i["native_name"] == "gdd.md")
        self.source = dict(id=self.origin["design_id"], revision=1)
        self.ux = self.save_ux()
        if multiple:
            self.save_ux("other-ux")
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                 operation_id="enable", generation=0))
        store, task = self.start("story", "narrative", workflow_id="gds-create-narrative", prompt="Draft story")
        with self.index.project_observation(**self.address) as (db, *_):
            docs = gds_sources.select_design_input(db, store.project_id, 1, self.source["id"], store.scope[0])
        refs = gds_evidence_sources(task, docs, None)
        files = [{k: ref[k] for k in ("source_id", "name", "sha256")} for ref in refs]
        result = {**gds_evidence_result(task, refs, []), "workflow_step": "fixture",
                  "selected_source": {"id": self.source["id"], "files": files}}
        store.complete(task, result, (("narrative-design.md", "Players must hear the keeper before leaving."),))
        self.story = result["result_id"]
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.thread = self.origin.get("thread_id") or "a"*32
        with self.index.project_transaction(**self.address) as (db, _):
            project_chat._initialize(db)
            for thread in (self.thread, "b"*32):
                db.execute("INSERT OR IGNORE INTO project_chat_thread (workspace_id, project_id, thread_id) VALUES (?,?,?)",
                           (*self.store.scope, thread))
            db.execute("""INSERT INTO project_chat_turn(workspace_id,project_id,thread_id,task_id,
                       operation_id,source_id,kind) SELECT workspace_id,project_id,?,task_id,
                       operation_id,-1,'design' FROM executor_task""", (self.thread,))
        self.current = self.revise(self.origin, "same", self.thread)

    def revise(self, parent, op, thread, **options):
        result = artifact_revisions.save(self.store, dict(self.address, operation_id=op, thread_id=thread,
            markdown=self.gdd + "\nPlayers must check the map. " + op, **artifact_revisions._ref(parent), **options))
        self.root_id = result["artifact"]["version_id"]
        self.source = dict(id=gds_sources._source_id(self.store.project_id, "generated", self.root_id), revision=1)
        return result["artifact"]

    def check_current(self):
        self.selected("local01-check-gdd", "--operation-id", "new-rules", "--thread-id", self.thread)
        self.save_mechanics()
        self.save_pillars()


class InheritedDelivery(EditionFixture, unittest.TestCase):
    def test_current_materials_review_and_frozen_reopen(self):
        self.seed()
        self.check_current()
        from unittest.mock import patch
        with patch.dict(self.address, thread_id=self.thread):
            view = self.get()
        self.assertTrue(view["eligible"], view["gaps"])
        for kind, group in (("ux", self.ux), ("narrative", self.story), ("supporting", self.origin["result_id"])):
            pin = view["pins"][kind]
            self.assertEqual(pin["id"], group)
            self.assertEqual(pin["inheritance"]["origin"], self.origin["version_id"])
        from workbench import edition_scope
        with edition_scope.bind(self.thread):
            issues, plan = self.local()
        self.assertFalse(issues)
        for kind in ("ux", "narrative", "supporting"):
            for ref in view["pins"][kind]["files"]:
                self.assertTrue(any({pair["left"], pair["right"]} == {ref["version_id"], self.root_id}
                                    for pair in plan["pairs"].values()))
        with patch.dict(self.address, thread_id=self.thread):
            self.assertEqual(self.run_review("check-head")["status"], "passed")
            signed = self.submit(self.body())
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, raw = delivery_frozen.read(db, self.store.scope, signed["snapshot_id"])
        packet = delivery_package.build(snapshot, raw)
        with ZipFile(BytesIO(packet)) as archive:
            data = handoff_reader.run(SimpleNamespace(path=BytesIO(packet), member=None))
            self.assertIn("同一工作稿沿用的材料", archive.read("README.md").decode())
            self.assertNotIn(self.origin["version_id"], data["source_members"])
            for key, content in raw.items():
                self.assertEqual(archive.read(data["source_members"][key]), content)
        self.revise(self.current, "later", self.thread)
        with patch.dict(self.address, thread_id=self.thread):
            self.assertFalse(self.get()["owner"]["current"])
        with self.index.project_observation(**self.address) as (db, *_):
            self.assertEqual(packet, delivery_package.build(*delivery_frozen.read(db, self.store.scope, signed["snapshot_id"])))
        design = next(f for f in snapshot["files"] if f["native_name"] == "DESIGN.md")
        design["lineage"]["gdd_version_id"] = self.root_id
        with self.assertRaises(ProjectError):
            delivery_package.build(snapshot, raw)

    def test_repeated_edits_follow_the_last_selected_group(self):
        self.seed(multiple=True)
        self.check_current()
        first = self.evaluate()[0]
        second = next(o["id"] for o in first["options"]["ux"] if o["id"] != self.ux)
        # Pre-lock historical selection, retained without reintroducing a selector.
        from workbench import delivery_selection
        option = next(o for o in first["options"]["ux"] if o["id"] == second)
        view = self.evaluate(dict(first["pins"], ux=option))[0]
        self.assertTrue(view["eligible"], view["gaps"])
        with self.index.project_transaction(**self.address) as (db, _):
            delivery_selection.record(db, self.store.scope, {"generation": 0}, "legacy", "prior", view)
        self.revise(self.current, "later", self.thread)
        view, _ = self.evaluate()
        self.assertEqual(view["pins"]["ux"]["id"], second)
        self.assertNotIn("mechanics", view["pins"])
        self.assertNotIn("pillars", view["pins"])

    def test_damaged_selected_group_cannot_be_silently_swapped(self):
        self.seed(multiple=True)
        self.check_current()
        first = self.evaluate()[0]
        self.assertFalse(first["eligible"])
        option = next(o for o in first["options"]["ux"] if o["id"] == self.ux)
        chosen = self.evaluate(dict(first["pins"], ux=option))[0]
        self.assertTrue(chosen["eligible"])
        self.damage(self.ux)
        self.assertFalse(self.evaluate(chosen["pins"], match=False)[0]["eligible"])

    def test_fork_does_not_inherit(self):
        self.seed()
        first = self.evaluate()[0]
        self.assertIn("ux", first["pins"])
        with self.assertRaises(ProjectError):
            self.revise(self.current, "fork", "b"*32, confirm_new_version=True)
        from workbench import working_versions
        with self.index.project_observation(**self.address) as (db, project, *_):
            items, _ = artifact_revisions.history(db, self.store.scope, project)
            heads = working_versions.heads(items, self.thread)
        source = dict(thread_id=self.thread, brief=heads["brief"], gdd=heads["gdd"])
        copied = working_versions.create(self.store, dict(self.address, action="create", operation_id="copy",
                                                         title="Copy", source=source))
        with self.index.project_observation(**self.address) as (db, project, *_):
            items, _ = artifact_revisions.history(db, self.store.scope, project)
            self.root_id = working_versions.heads(items, copied["thread_id"])["gdd"]
        self.assertTrue(self.root_id)
        foreign = self.evaluate()[0]
        for kind in ("ux", "narrative", "supporting"):
            self.assertFalse(foreign["options"].get(kind))
            self.assertNotIn(kind, foreign["pins"])

    def test_ambiguous_needs_explicit_choice(self):
        self.seed(multiple=True)
        self.check_current()
        picked = self.evaluate()[0]
        self.assertNotIn("ux", picked["pins"])
        self.assertFalse(picked["eligible"])
        self.assertEqual(len(picked["options"]["ux"]), 2)
        option = next(o for o in picked["options"]["ux"] if o["id"] == self.ux)
        self.assertTrue(self.evaluate(dict(picked["pins"], ux=option))[0]["eligible"])
        self.address["thread_id"] = self.thread
        current = self.get()
        self.assertTrue(current["eligible"], current["gaps"])
        self.assertEqual(len(current["options"]["ux"]), 1)
