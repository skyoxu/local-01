"""Exercise saved-reply retries after a native GDS blocker (AD-3, AD-4)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.gds_workflow import checkpoint
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.tests.gds_publication_fixture import publish_brief


class GDSBlockedReplyTests(unittest.TestCase):
    def setUp(self):
        logs = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=logs, prefix="gds-blocked-reply-test-")))
        index = ProjectIndex(root / "projects")
        project = index.create("Fixture")["project"]
        self.scope = {"name": project["name"], "project_id": project["id"]}
        self.store = ExecutionStore(index, project["name"], project["id"], "workspace", root / "private", "worker")
        publish_brief(self.store, 0)
        intent = {**self.scope, "operation_id": "start", "prompt": "Fictional puzzle.", "base_revision": 0,
                  "workflow_id": "gds-gdd", "mode": "interactive"}
        task, _ = self.store.register(ExecutionIntent.from_payload(intent, resume=False))
        self.task = self.store.transition(task, "running", session_id="native-fixture")

    def resume(self, task, operation, reply):
        owner = {key: task[key] for key in ("workspace_id", "task_id", "role", "executor", "directory", "session_id")}
        body = {**self.scope, **owner, "operation_id": operation, "prompt": reply,
                "checkpoint_id": task["gds"]["checkpoint"]["id"]}
        resumed, _ = self.store.register(ExecutionIntent.from_payload(body, resume=True))
        return resumed

    def test_native_block_keeps_the_exact_answer_and_original_checkpoint(self):
        question = checkpoint(self.task["task_id"], "start", "pillars", "Which pillar?", ["Readable tide clock"])
        pending = self.store.save_checkpoint(self.task, "awaiting_answer", None, question)
        attempt = self.store.transition(self.resume(pending, "reply", "Readable tide clock"), "running")
        blocked_point = checkpoint(self.task["task_id"], "reply", "core-loop", "I need the tide timing to proceed.")
        blocked = self.store.save_checkpoint(attempt, "retryable", "gds_workflow_blocked", blocked_point)
        self.assertEqual(blocked["gds"]["checkpoint"], dict(question, gdd_brief=self.task["gds"]["checkpoint"]["gdd_brief"]))
        self.assertEqual(blocked["gds"]["pending_reply"], "Readable tide clock")
        self.assertEqual(blocked["gds"]["blocker_message"], "I need the tide timing to proceed.")
        with self.assertRaises(ProjectError):
            self.resume(blocked, "different", "Different design")
        retried = self.resume(blocked, "retry", "Readable tide clock")
        self.assertEqual(retried["session_id"], self.task["session_id"])
        self.assertEqual(retried["gds"]["checkpoint"]["id"], question["id"])

    def test_initial_block_without_a_pending_answer_keeps_its_own_question(self):
        blocker = checkpoint(self.task["task_id"], "start", "discovery", "Describe the fictional map.")
        task = self.store.save_checkpoint(self.task, "retryable", "gds_workflow_blocked", blocker)
        self.assertEqual(task["gds"]["checkpoint"], dict(blocker, gdd_brief=self.task["gds"]["checkpoint"]["gdd_brief"]))
        self.assertNotIn("pending_reply", task["gds"])
        self.assertEqual(self.resume(task, "new-input", "One harbor.")["status"], "queued")
