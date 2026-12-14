"""Keep accepted GDD evidence independent from unadopted candidates (AD-1, AD-3)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

import test_mechanics as fixture
from test_mechanics import FIXTURES, GDD, native_result
from workbench.tests.gds_publication_fixture import publish_brief, publish_draft
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.projects import ProjectIndex


class IndependentImportTests(unittest.TestCase):
    setUp = fixture.MechanicsExecutionTests.setUp
    intent = fixture.MechanicsExecutionTests.intent
    store_for = fixture.MechanicsExecutionTests.store_for
    body = fixture.MechanicsExecutionTests.body
    complete = fixture.MechanicsExecutionTests.complete
    import_txt = fixture.MechanicsExecutionTests.import_txt

    def test_identical_independent_import_cannot_copy_an_existing_extraction(self):
        task, _ = self.store.register(self.intent())
        self.complete(task)
        query = self.body(task_id=task["task_id"])
        before = self.store.parent_history(query)["history"][0]
        self.assertGreater(before["verified_fact_count"], 0)
        saved = self.import_txt(self.harbor, "independent", GDD, revision=1)
        self.assertNotIn("edit_source_id", saved["source"])
        self.assertEqual(self.import_txt(self.harbor, "independent", GDD, revision=1), saved)
        after = self.store.parent_history(query)["history"][0]
        self.assertFalse(after["current_revision"])
        self.assertEqual(after["source"], before["source"])
        self.assertEqual(after["revision_history"], [])
        self.assertEqual(after["verified_fact_count"], 0)
        fresh = self.index.open("Harbor")["project"]["design_inputs"][-1]
        self.assertNotEqual(fresh["id"], self.source_id)
        self.import_txt(self.harbor, "next", GDD, revision=2, edit_source_id=fresh["id"])
        self.assertEqual(self.store.parent_history(query)["history"][0]["revision_history"], [])


class SourceAuthorityTests(unittest.TestCase):
    def test_chat_and_generated_candidate_leave_accepted_source_current_and_selectable(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=FIXTURES, prefix="mechanics-source-authority-")))
        workspace = uuid4().hex
        index = ProjectIndex(root / "projects", workspace)
        project = index.create("Harbor")["project"]
        owner = {"name": project["name"], "project_id": project["id"]}
        store = ExecutionStore(index, project["name"], project["id"], workspace, root, "worker")
        index.submit_intake(project["name"], project["id"], IntakeSubmission("intake", 0, IntakeContent.txt("gdd.txt", GDD.encode())))
        accepted = index.open(project["name"])["project"]["design_inputs"][0]["id"]

        def extract(revision, operation):
            fields = {**owner, "operation_id": operation, "base_revision": revision, "source_id": accepted}
            task, _ = store.register(ExecutionIntent.from_payload(fields, resume=False, mechanics=True))
            task = store.transition(task, "running", session_id="mechanics-native")
            source = store.load_mechanics(task)
            return store.complete(task, source.project(task, json.dumps(native_result(accepted))))

        old = extract(1, "initial")
        index.submit_intake(project["name"], project["id"], IntakeSubmission("unrelated", 1, IntakeContent.chat("New note.")))
        publish_brief(store, 2)
        fields = {**owner, "operation_id": "draft", "base_revision": 2,
                  "prompt": "Draft an independent candidate.", "workflow_id": "gds-gdd"}
        draft, _ = store.register(ExecutionIntent.from_payload(fields, resume=False))
        draft = store.transition(draft, "running", session_id="draft-native")
        materials = (("gdd.md", "Generated alternative."), ("epics.md", "Alternative."), ("decision-log.md", "Alternative."))
        publish_draft(store, draft, materials)
        opened = index.open(project["name"])["project"]
        self.assertEqual(opened["revision"], 2)
        self.assertEqual([source["kind"] for source in opened["design_inputs"]], ["intake", "generated"])
        history = store.parent_history({**owner, "task_id": old["task_id"]})["history"][0]
        self.assertTrue(history["current_revision"])
        self.assertEqual(history["source"]["source_id"], accepted)
        rechecked = extract(2, "accepted-again")
        self.assertEqual(rechecked["base_revision"], 2)
        current = store.parent_history({**owner, "task_id": rechecked["task_id"]})["history"][0]
        self.assertTrue(current["current_revision"])
        self.assertEqual(current["source"]["revision"], 1)
