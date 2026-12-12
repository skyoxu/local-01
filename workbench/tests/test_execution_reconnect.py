"""Verify scoped reconnect and operation lookup on the durable history (AD-1, AD-3)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


class ExecutionReconnectTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir="logs", prefix="local01-reconnect-"))).resolve()
        self.index = ProjectIndex(root / "projects")
        self.workspace = uuid4().hex
        self.harbor = self.project("Harbor", root)
        self.clock = self.project("Clock", root)

    def project(self, name, root):
        project = self.index.create(name)["project"]
        return ExecutionStore(self.index, name, project["id"], self.workspace, root / "private", "worker")

    def read(self, store, **selection):
        return store.read({"name": store.name, "project_id": store.project_id, **selection})

    def register(self, store, operation_id):
        return store.register(ExecutionIntent(operation_id, "Design a tide clock.", 0, None))[0]

    def test_snapshot_cursor_and_paginated_replay_are_scoped_and_durable(self):
        task = self.register(self.harbor, "sailed")
        snapshot = self.read(self.harbor)
        self.assertEqual(snapshot["workspace_id"], self.workspace)
        self.assertEqual(snapshot["project_id"], self.harbor.project_id)
        self.assertEqual([entry["task"] for entry in snapshot["tasks"]], [task])
        observed = snapshot["cursor"]
        self.register(self.clock, "elsewhere")
        for _ in range(213):
            self.harbor.transition(task, "running")
        last = self.harbor.transition(task, "completed")
        first = self.read(self.harbor, cursor=observed)
        second = self.read(self.harbor, cursor=first["cursor"])
        self.assertTrue(first["has_more"])
        self.assertFalse(second["has_more"])
        events = first["events"] + second["events"]
        self.assertEqual([item["cursor"] for item in events], list(range(observed + 1, observed + 215)))
        self.assertTrue(all(item["task"]["task_id"] == task["task_id"] for item in events))
        self.assertEqual(events[-1]["task"], last)
        self.assertEqual(self.read(self.harbor)["cursor"], second["cursor"])
        self.assertEqual(self.read(self.harbor, cursor=second["cursor"])["events"], [])

    def test_operation_lookup_returns_exact_prior_attempt_only_in_its_project(self):
        first = self.register(self.harbor, "sailed")
        first = self.harbor.transition(first, "completed", session_id="harbor-thread")
        owner = tuple(first[key] for key in ("workspace_id", "task_id", "role", "executor", "directory", "session_id"))
        self.harbor.register(ExecutionIntent("continued", "Continue the tide clock.", None, owner))
        earlier = self.read(self.harbor, operation_id="sailed")["task"]
        self.assertEqual(earlier, first)
        self.assertEqual(self.read(self.harbor, operation_id="continued")["task"]["status"], "queued")
        with self.assertRaises(ProjectError) as unknown:
            self.read(self.clock, operation_id="sailed")
        self.assertEqual(unknown.exception.code, "unknown_execution_operation")
        with self.assertRaises(ProjectError) as invalid:
            self.read(self.harbor, task_id=first["task_id"], operation_id="sailed")
        self.assertEqual(invalid.exception.code, "invalid_request")
