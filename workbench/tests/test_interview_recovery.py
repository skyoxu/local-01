"""Exercise safe recovery of the original interview attempt at each dispatch boundary (ADR-0031)."""

from pathlib import Path
from threading import Event
import time
from uuid import uuid4

from workbench.execution import EVENTS_ROUTE, ExecutionIntent, ExecutionStore
from workbench.execution_runtime import ExecutionRuntime
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interviews import NEXT_ROUTE, RECOVERY_ROUTE, request
from workbench.paths import ProjectError
from workbench.tests.interview_fixtures import InterviewCase


class InterviewRecoveryTests(InterviewCase):
    def store(self, scope):
        return ExecutionStore(self.index, scope["name"], scope["project_id"], self.index.workspace_id,
                              self.runtime.workspace.record.parent, self.runtime.worker_id)

    def replacement(self):
        runtime = ExecutionRuntime(self.runtime.workspace, "restarted-fixture",
                                   {"opencode": self.fixture, "codex": self.fixture})
        self.addCleanup(runtime.close)
        return runtime

    def pending(self, scope, *, running=False):
        store = self.store(scope)
        intent = ExecutionIntent.from_payload(self.next_fields(scope), resume=False, interview=True)
        task, created = store.register(intent)
        self.assertTrue(created)
        if running:
            task = store.transition(task, "running", session_id="existing-native-fixture")
        return task

    def action(self, scope, task_id, action, **fields):
        state = request(self.index, scope)
        return {**scope, "action": action, "task_id": task_id, "operation_id": uuid4().hex,
                "interview_id": state["interview"]["id"], "version": state["version"],
                "base_revision": state["revision"], **fields}

    def test_confirmed_unsent_reuses_original_dispatch_bound_to_same_executor(self):
        scope = self.setup_interview("Queued", 2)
        task = self.pending(scope)
        runtime = self.replacement()
        steps = runtime.dispatch(EVENTS_ROUTE, self.index, {**scope, "cursor": 0, "task_id": task["task_id"]})
        self.assertEqual(steps["task"]["diagnostic"], "interview_not_dispatched")
        state = request(self.index, scope, worker_id=runtime.worker_id)
        self.assertEqual(state["interview"]["in_flight"]["task_id"], task["task_id"])
        self.index.set_executor(scope["name"], scope["project_id"], "codex")
        fields = self.action(scope, task["task_id"], "retry_dispatch")
        receipt = runtime.dispatch(RECOVERY_ROUTE, self.index, fields)
        self.assertEqual(runtime.dispatch(RECOVERY_ROUTE, self.index, fields), receipt)
        for _ in range(200):
            current = request(self.index, scope)
            if current["interview"]["asked"]:
                break
            time.sleep(0.02)
        self.assertEqual(current["interview"]["counts"], [2, 0, 0])
        self.assertEqual(self.calls, [("opencode", 2)])
        original = runtime.dispatch(EVENTS_ROUTE, self.index, {**scope, "cursor": 0, "task_id": task["task_id"]})["task"]
        self.assertEqual(original["operation_id"], task["operation_id"])
        self.assertEqual(original["task_id"], task["task_id"])

    def test_legacy_queued_attempt_without_runtime_row_publishes_after_verified_recovery(self):
        scope = self.setup_interview("Legacy Queue", 2)
        original = self.pending(scope)
        with self.index.project_transaction(scope["name"], scope["project_id"]) as (connection, _):
            connection.execute("DROP TABLE executor_run")
        replacement = self.replacement()
        action = self.action(scope, original["task_id"], "retry_dispatch", generation=-1)
        recovered = replacement.dispatch(RECOVERY_ROUTE, self.index, action)
        self.assertEqual(recovered["generation"], 1)
        self.assertEqual(replacement.dispatch(RECOVERY_ROUTE, self.index, action), recovered)
        for _ in range(200):
            completed = request(self.index, scope)
            if completed["interview"]["asked"]:
                break
            time.sleep(0.02)
        self.assertEqual(completed["interview"]["counts"], [2, 0, 0])
        self.assertEqual(self.calls, [("opencode", 2)])
        receipt = replacement.dispatch(EVENTS_ROUTE, self.index, {**scope, "cursor": 0,
                                       "task_id": original["task_id"]})["task"]
        self.assertEqual((receipt["operation_id"], receipt["status"]), (original["operation_id"], "completed"))

    def test_general_stop_maps_to_dedicated_recovery_and_rejects_an_old_generation(self):
        from workbench.execution_runs import CONTROL_ROUTE

        scope = self.setup_interview("Stopped Queue", 2)
        original = self.pending(scope)
        blocked_workers = Event()
        self.addCleanup(blocked_workers.set)
        for _ in range(2):
            self.runtime.pool.submit(blocked_workers.wait, 5)
        stopped = self.runtime.dispatch(CONTROL_ROUTE, self.index, {**scope, "action": "stop", "generation": 0,
                                        "operation_id": original["operation_id"], "task_id": original["task_id"]})
        self.assertEqual(stopped["diagnostic"], "dispatch_not_sent")
        before = request(self.index, scope, worker_id=self.runtime.worker_id)
        self.assertEqual(before["interview"]["in_flight"]["diagnostic"], "interview_not_dispatched")
        action = self.action(scope, original["task_id"], "retry_dispatch", generation=0)
        resumed = self.runtime.dispatch(RECOVERY_ROUTE, self.index, action)
        self.assertEqual(resumed["generation"], 1)
        self.assertEqual(self.runtime.dispatch(RECOVERY_ROUTE, self.index, action), resumed)
        with self.assertRaises(ProjectError) as error:
            self.runtime.dispatch(RECOVERY_ROUTE, self.index,
                                  self.action(scope, original["task_id"], "retry_dispatch", generation=0))
        self.assertEqual(error.exception.code, "operation_conflict")
        blocked_workers.set()
        for _ in range(200):
            result = request(self.index, scope)
            if result["interview"]["asked"]:
                break
            time.sleep(0.02)
        self.assertEqual(result["interview"]["counts"], [2, 0, 0])
        self.assertEqual(self.calls, [("opencode", 2)])

    def test_restarted_interview_cannot_close_while_the_exact_original_process_is_live(self):
        import subprocess
        import sys

        from workbench.execution_runs import track_process
        from workbench.native_process import process_identity

        scope = self.setup_interview("Still Active", 1)
        task = self.pending(scope, running=True)
        child = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(10)"],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            created, running = process_identity(child.pid)
            self.assertTrue(running)
            track_process(self.store(scope), task, child.pid, created)
            replacement = self.replacement()
            with self.assertRaises(ProjectError) as failure:
                replacement.dispatch(RECOVERY_ROUTE, self.index, self.action(
                    scope, task["task_id"], "close_attempt", reason="Test refusal during the original process.",
                ))
            self.assertEqual(failure.exception.code, "task_pending")
            self.assertIsNone(child.poll())
        finally:
            child.terminate()
            child.wait(timeout=4)

    def test_confirmed_opencode_session_without_prompt_can_recover_but_wrong_directory_cannot(self):
        scope = self.setup_interview("Session Ready", 2)
        store = self.store(scope)
        pending = self.pending(scope)
        Path(pending["directory"]).mkdir(parents=True)
        store.start(pending)
        identity = "interview-fixture-" + pending["task_id"]
        store.transition(pending, "session_ready", session_id=identity)
        replacement = self.replacement()
        state = request(self.index, scope, worker_id=replacement.worker_id)
        live_task = state["interview"]["in_flight"]
        self.assertEqual(live_task["diagnostic"], "interview_not_dispatched")
        self.assertTrue(live_task["retry_allowed"])
        self.assertEqual(live_task["session_id"], identity)
        self.assertNotIn("directory", live_task)
        original_directory = pending["directory"]
        with self.index.project_transaction(scope["name"], scope["project_id"]) as (connection, _):
            connection.execute("UPDATE executor_task SET directory=? WHERE task_id=?",
                               (original_directory + "-foreign", pending["task_id"]))
        fields = self.action(scope, pending["task_id"], "retry_dispatch", generation=0)
        observed = request(self.index, scope, worker_id=replacement.worker_id)["interview"]["in_flight"]
        self.assertFalse(observed["retry_allowed"])
        with self.assertRaises(ProjectError) as failure:
            replacement.dispatch(RECOVERY_ROUTE, self.index, fields)
        self.assertEqual(failure.exception.code, "interview_outcome_unknown")
        with self.index.project_transaction(scope["name"], scope["project_id"]) as (connection, _):
            connection.execute("UPDATE executor_task SET directory=? WHERE task_id=?",
                               (original_directory, pending["task_id"]))
        recovered = replacement.dispatch(RECOVERY_ROUTE, self.index, fields)
        self.assertEqual(recovered["generation"], 1)
        for _ in range(200):
            saved = request(self.index, scope)
            if saved["interview"]["asked"]:
                break
            time.sleep(0.02)
        self.assertEqual(saved["interview"]["counts"], [2, 0, 0])
        self.assertEqual(self.calls, [("opencode", 2)])
        receipt = replacement.dispatch(EVENTS_ROUTE, self.index, {**scope, "operation_id": pending["operation_id"]})["task"]
        self.assertEqual(receipt["session_id"], identity)

    def test_unknown_send_needs_explicit_close_and_new_action(self):
        scope = self.setup_interview("Unknown", 2)
        old = self.pending(scope, running=True)
        current_running = self.action(scope, old["task_id"], "close_attempt", reason="Would close known running")
        with self.assertRaises(ProjectError) as error:
            self.runtime.dispatch(RECOVERY_ROUTE, self.index, current_running)
        self.assertEqual(error.exception.code, "task_pending")
        runtime = self.replacement()
        checked = request(self.index, scope, worker_id=runtime.worker_id)
        self.assertEqual(checked["interview"]["in_flight"]["diagnostic"], "outcome_unknown")
        self.assertFalse(checked["interview"]["in_flight"]["retry_allowed"])
        self.assertEqual(checked["interview"]["in_flight"]["task_id"], old["task_id"])
        with self.assertRaises(ProjectError) as error:
            runtime.dispatch(RECOVERY_ROUTE, self.index, self.action(scope, old["task_id"], "retry_dispatch"))
        self.assertEqual(error.exception.code, "interview_outcome_unknown")
        with self.assertRaises(ProjectError) as error:
            runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        self.assertEqual(error.exception.code, "task_pending")
        fields = self.action(scope, old["task_id"], "close_attempt", reason="I inspected this run and could not recover its receipt.")
        saved = runtime.dispatch(RECOVERY_ROUTE, self.index, fields)
        self.assertEqual(runtime.dispatch(RECOVERY_ROUTE, self.index, fields), saved)
        self.assertEqual(self.calls, [])
        state = request(self.index, scope)
        self.assertEqual(state["interview"]["closed_attempts"][0]["task"]["task_id"], old["task_id"])
        self.assertEqual(state["interview"]["counts"], [0, 0, 0])
        self.assertIsNone(state["interview"]["in_flight"])
        latest = runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        self.assertNotEqual(latest["task_id"], old["task_id"])
        for _ in range(200):
            state = request(self.index, scope)
            if state["interview"]["asked"]:
                break
            time.sleep(0.02)
        self.assertEqual(state["interview"]["id"], checked["interview"]["id"])
        self.assertEqual(state["interview"]["counts"], [2, 0, 0])

    def test_native_pauses_can_be_closed_but_cannot_repeat_the_original_dispatch(self):
        scenarios = (
            ("OpenCode Contract", "opencode", "executor_contract_unverified", True),
            ("Codex Scope", "codex", "codex_scope_unverified", False),
        )
        for name, executor, diagnostic, has_session in scenarios:
            with self.subTest(diagnostic=diagnostic):
                scope = self.setup_interview(name, 1)
                self.index.set_executor(scope["name"], scope["project_id"], executor)
                task = self.pending(scope, running=has_session)
                self.store(scope).transition(task, "paused", diagnostic)
                details = request(self.index, scope, worker_id=self.runtime.worker_id)["interview"]
                original = details["in_flight"]
                self.assertEqual((original["task_id"], original["status"], original["diagnostic"]),
                                 (task["task_id"], "paused", diagnostic))
                for route, fields, code in (
                    (RECOVERY_ROUTE, self.action(scope, task["task_id"], "retry_dispatch"), "interview_outcome_unknown"),
                    (NEXT_ROUTE, self.next_fields(scope), "task_pending"),
                ):
                    with self.assertRaises(ProjectError) as error:
                        self.runtime.dispatch(route, self.index, fields)
                    self.assertEqual(error.exception.code, code)
                fields = self.action(scope, task["task_id"], "close_attempt", reason="I reviewed the paused attempt.")
                saved = self.runtime.dispatch(RECOVERY_ROUTE, self.index, fields)
                self.assertEqual(self.runtime.dispatch(RECOVERY_ROUTE, self.index, fields), saved)
                self.assertEqual(saved["status"], "attempt_closed")
                current = request(self.index, scope)["interview"]
                self.assertIsNone(current["in_flight"])
                self.assertEqual(current["counts"], [0, 0, 0])
                self.assertEqual(current["closed_attempts"][0]["task"], original)
                events = self.runtime.dispatch(EVENTS_ROUTE, self.index,
                    {**scope, "cursor": 0, "task_id": task["task_id"]})
                history_task = events["task"]
                self.assertEqual((history_task["status"], history_task["diagnostic"], history_task["operation_id"]),
                                 ("paused", diagnostic, task["operation_id"]))
                replacement = self.pending(scope)
                self.assertNotEqual(replacement["task_id"], task["task_id"])
                self.assertNotEqual(replacement["operation_id"], task["operation_id"])
        self.assertEqual(self.calls, [])

    def test_worker_rechecks_attachment_before_the_original_dispatch(self):
        project = self.index.create("Attachment")["project"]
        scope = {"name": "Attachment", "project_id": project["id"]}
        self.index.submit_intake("Attachment", project["id"], IntakeSubmission(
            "draft", 0, IntakeContent.txt("draft.txt", b"# GDD\n\nRead [the rule](rules.txt).\n"),
        ))
        state = request(self.index, scope)
        request(self.index, {**scope, "action": "start", "topic": "G1", "source_id": state["sources"][0]["id"],
                             "operation_id": "open", "version": state["version"], "revision": state["revision"]})
        gate = Event()
        self.addCleanup(gate.set)
        for _ in range(2):
            self.runtime.pool.submit(gate.wait, 5)
        original = self.runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        (self.index.workspace / scope["name"] / "rules.txt").write_text("Verified rule text.", encoding="utf-8")
        gate.set()
        for _ in range(200):
            state = request(self.index, scope)
            if state["interview"]["in_flight"]["diagnostic"]:
                break
            time.sleep(0.02)
        self.assertEqual(state["interview"]["in_flight"]["diagnostic"], "interview_superseded")
        self.assertEqual(self.calls, [])
        self.runtime.dispatch(RECOVERY_ROUTE, self.index,
                              self.action(scope, original["task_id"], "close_attempt", reason="Original already updated."))
        self.assertEqual(self.run_next(scope, expected="completed")["interview"]["counts"], [0, 0, 0])
