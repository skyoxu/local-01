"""Keep accepted GDD evidence independent from unadopted candidates (AD-1, AD-3)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from test_mechanics import FIXTURES, GDD, native_result
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.projects import ProjectIndex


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
        fields = {**owner, "operation_id": "draft", "base_revision": 2,
                  "prompt": "Draft an independent candidate.", "workflow_id": "gds-gdd"}
        draft, _ = store.register(ExecutionIntent.from_payload(fields, resume=False))
        draft = store.transition(draft, "running", session_id="draft-native")
        materials = (("gdd.md", "Generated alternative."), ("epics.md", "Alternative."), ("decision-log.md", "Alternative."))
        store.complete(draft, {"result_id": "draft-result", "base_revision": 2, "workflow_step": "SKILL.md"}, materials)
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
