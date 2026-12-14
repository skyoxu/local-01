"""Verify exact result ownership and receipt-only recovery (AD-3, ADR-0031)."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench.design_flow import DESIGN_FLOW_ROLE
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, ExecutionIntent, ExecutionStore
from workbench.execution_runs import CONTROL_ROUTE
from workbench.execution_runtime import ExecutionRuntime, NativeTask
from workbench.projects import ProjectIndex


class ReplacementReceiptTests(unittest.TestCase):
    from workbench.tests.test_session_replacement import SessionReplacementTests as fixture
    setUp, adapter, dispatch = fixture.setUp, fixture.adapter, fixture.dispatch
    owner = staticmethod(fixture.owner)
    original, await_state, draft = fixture.original, fixture.await_state, fixture.draft

    def test_staged_replacement_result_uses_its_original_revision_after_a_new_draft(self):
        from workbench.session_replacement import REPLACE_ROUTE

        self.draft(self.harbor, "old", "Old draft")
        prior = self.original(self.harbor, "lost-history", "missing_session")

        def adapter(work, directory):
            result = self.adapter(work, directory)
            self.dispatch(CONTROL_ROUTE, self.harbor, task_id=work.task["task_id"],
                          operation_id="replacement", action="stop", generation=0)
            return result

        self.runtime.adapters["opencode"] = adapter
        self.dispatch(REPLACE_ROUTE, self.harbor, task_id=prior["task_id"], operation_id="lost-history",
                      session_id=prior["session_id"], replacement_id="replacement")
        paused = self.await_state(self.harbor, "replacement", "paused")
        self.assertEqual(paused["diagnostic"], "stopped_outcome_unknown")
        self.draft(self.harbor, "new", "New draft")
        request = dict(task_id=paused["task_id"], operation_id="replacement", action="reconcile", generation=0)
        recovered = self.dispatch(CONTROL_ROUTE, self.harbor, **request)
        self.assertEqual((recovered["status"], recovered["base_revision"]), ("completed", 1))
        self.assertEqual(self.dispatch(CONTROL_ROUTE, self.harbor, **request), recovered)
        self.assertEqual(self.index.open("Harbor")["project"]["revision"], 2)
        self.assertEqual(len(self.seen), 1)


class ExecutionResultRecoveryTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir="logs", prefix="local01-result-"))).resolve()
        self.private = root / "private"
        self.private.mkdir()
        self.workspace = SimpleNamespace(id=uuid4().hex, record=self.private / "service.json")
        self.index = ProjectIndex(root / "projects")
        self.project = self.index.create("Harbor")["project"]
        self.scope = {"name": "Harbor", "project_id": self.project["id"]}
        self.prompt = "Design the tide clock."

    def runtime(self, worker, adapter):
        runtime = ExecutionRuntime(self.workspace, worker, {"opencode": adapter})
        self.addCleanup(runtime.close)
        return runtime

    @staticmethod
    def adapter(work, _):
        work.transition("session_ready", session_id="result-owner-session")
        work.transition("running")
        return {"text": json.dumps({"records": [{"topic": "resource", "finding": "choice",
                                                   "decision": "decide", "source_lines": [1]}]})}

    def previous(self, *, adapter=None, role="design-child"):
        runtime = self.runtime("old-service", adapter or self.adapter)
        store = ExecutionStore(self.index, "Harbor", self.project["id"], self.workspace.id,
                               self.private, "old-service")
        task, _ = store.register(ExecutionIntent("original-operation", self.prompt, 0, None, role=role))
        work = NativeTask(store, task, self.prompt, Event())
        return runtime, work, Path(task["directory"]) / (work.artifact_key + ".result.json")

    def recover(self, task):
        runtime = self.runtime("new-service", lambda *_: self.fail("The original model request must not be reissued."))

        def call():
            return runtime.dispatch(CONTROL_ROUTE, self.index, {
                **self.scope, "task_id": task["task_id"], "operation_id": task["operation_id"], "action": "recover", "generation": task["run"]["generation"],
            })
        return runtime, call

    def interrupt_after_result(self, old, work):
        with patch.object(old, "_publish", side_effect=RuntimeError("test interruption after final write")):
            with self.assertRaises(RuntimeError):
                old._execute(work)

    def test_exact_written_result_restores_one_receipt_and_never_rewrites(self):
        old, work, path = self.previous()
        self.interrupt_after_result(old, work)
        observed = (path.read_bytes(), path.stat().st_mtime_ns)
        runtime, recover = self.recover(work.task)
        restored = recover()
        self.assertEqual(restored["status"], "completed")
        self.assertEqual(restored["task_id"], work.task["task_id"])
        self.assertEqual(restored, recover())
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), observed)
        saved = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope, "task_id": work.task["task_id"]})
        self.assertEqual(len(saved["history"]), 1)
        self.assertEqual(saved["history"][0]["record_count"], 1)

    def test_stopped_write_restores_its_receipt_with_input_and_output_locked_in_transaction(self):
        old, work, path = self.previous()
        publish = old._publish
        original_complete = ExecutionStore._complete
        source = path.with_name(path.name.replace(".result.json", ".input.txt"))
        original_scope = {**self.scope, "task_id": work.task["task_id"], "operation_id": work.task["operation_id"],
                          "generation": 0}

        def stop_after_write(native_work, value):
            self.assertTrue(path.is_file())
            receipt = old.dispatch(CONTROL_ROUTE, self.index, {**original_scope, "action": "stop"})
            self.assertEqual(receipt["status"], "stopping")
            publish(native_work, value)

        with patch.object(old, "_publish", side_effect=stop_after_write):
            old._execute(work)
        saved = work.store.read({**self.scope, "operation_id": work.task["operation_id"]})["task"]
        self.assertEqual(saved["diagnostic"], "stopped_outcome_unknown")
        payload = path.read_bytes()
        initial_time = path.stat().st_mtime_ns
        _, recover = self.recover(saved)
        attempted = []

        def verify_lock(store, db, task_id, projection):
            for target in (path, source):
                with self.assertRaises(PermissionError):
                    target.write_bytes(b"unexpected contents")
                with self.assertRaises(PermissionError):
                    target.unlink()
                attempted.append(target.name)
            return original_complete(store, db, task_id, projection)

        with patch.object(ExecutionStore, "_complete", verify_lock):
            completed = recover()
        self.assertEqual(len(attempted), 2)
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(completed["run"]["stop_checkpoint"], saved["run"]["stop_checkpoint"])
        self.assertEqual(completed, recover())
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), (payload, initial_time))
        with path.open("r+b") as stream:
            self.assertEqual(stream.read(), payload)

    def test_planned_write_without_final_target_has_no_receipt_and_does_not_repeat(self):
        old, work, path = self.previous()
        with patch("workbench.execution_results._write_result", side_effect=OSError("test write fail")):
            old._execute(work)
        self.assertFalse(path.exists())
        _, recover = self.recover(work.task)
        checked = recover()
        self.assertEqual(checked["diagnostic"], "write_outcome_review")
        self.assertEqual(checked["write_review"]["reason"], "target_missing")
        self.assertEqual(checked, recover())
        self.assertFalse(path.exists())

    def test_recovered_delegation_exposes_an_unsent_child_until_explicit_recovery(self):
        def parent_adapter(work, _):
            work.transition("session_ready", session_id="verified-parent")
            work.transition("running")
            return {"text": json.dumps({"project_id": self.project["id"], "base_revision": 0,
                                       "workflow_id": "gds-brainstorm-game", "mode": "create", "source_id": ""})}

        old, work, _ = self.previous(adapter=parent_adapter, role=DESIGN_FLOW_ROLE)
        self.interrupt_after_result(old, work)
        runtime, recover_parent = self.recover(work.task)
        self.assertEqual(recover_parent()["status"], "completed")
        history = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope, "task_id": work.task["task_id"]})
        child_id = history["history"][0]["delegation"]["child_task_id"]
        body = {**self.scope, "task_id": child_id, "cursor": 0}
        child = runtime.dispatch(EVENTS_ROUTE, self.index, body)["task"]
        self.assertEqual(child["diagnostic"], "dispatch_not_sent")
        self.assertEqual(child["run"]["dispatch_state"], "not_sent")
        self.assertIsNone(child["session_id"])
        with patch.object(runtime, "_schedule", side_effect=lambda store, task, prompt: task) as dispatch:
            resumed = runtime.dispatch(CONTROL_ROUTE, self.index, {
                **self.scope, "task_id": child_id, "operation_id": child["operation_id"], "action": "recover", "generation": child["run"]["generation"],
            })
            self.assertEqual(resumed["status"], "queued")
            self.assertEqual(resumed["run"]["generation"], 1)
            self.assertEqual(dispatch.call_args.args[2], self.prompt)
        self.assertEqual(resumed["task_id"], child_id)

    def test_changed_target_is_preserved_and_diagnosed_without_raw_output(self):
        old, work, path = self.previous()
        self.interrupt_after_result(old, work)
        private_data = b"private altered candidate"
        path.write_bytes(private_data)
        runtime, recover = self.recover(work.task)
        paused = recover()
        self.assertEqual(paused["diagnostic"], "write_outcome_review")
        self.assertEqual(paused["write_review"]["reason"], "target_changed")
        self.assertNotEqual(paused["write_review"]["expected"], paused["write_review"]["observed"])
        self.assertNotIn(private_data.decode(), str(paused))
        self.assertEqual(path.read_bytes(), private_data)
        report = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope, "task_id": work.task["task_id"]})
        self.assertEqual(report["history"], [])
