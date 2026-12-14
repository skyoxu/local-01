"""Exercise exact task controls and durable dispatch boundaries (AD-3, ADR-0031)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from uuid import uuid4

from workbench.execution import EVENTS_ROUTE, RUN_ROUTE, ExecutionIntent, ExecutionStore
from workbench.execution_runs import CONTROL_ROUTE
from workbench.execution_runtime import ExecutionRuntime
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.paths import ProjectError


class ExecutionControlTests(unittest.TestCase):
    def setUp(self):
        from workbench.projects import ProjectIndex

        root = Path(self.enterContext(TemporaryDirectory(dir="logs", prefix="local01-controls-"))).resolve()
        self.private = root / "private"
        self.private.mkdir()
        self.workspace = SimpleNamespace(id=uuid4().hex, record=self.private / "service.json")
        self.index = ProjectIndex(root / "projects")
        self.project = self.index.create("Harbor")["project"]
        self.scope = {"name": "Harbor", "project_id": self.project["id"]}

    def runtime(self, adapter, worker):
        runtime = ExecutionRuntime(self.workspace, worker, {"opencode": adapter})
        self.addCleanup(runtime.close)
        return runtime

    def store(self, who):
        return ExecutionStore(self.index, "Harbor", self.project["id"], self.workspace.id, self.private, who)

    def register(self, operation, task_store=None):
        selected = task_store or self.store("earlier")
        return selected.register(ExecutionIntent(operation, "Design a tide clock.", 0, None))[0]

    def control(self, runtime, task, action):
        selection = {"generation": task.get("run", {}).get("generation", -1)}
        result = runtime.dispatch(CONTROL_ROUTE, self.index, {**self.scope, **selection, "task_id": task["task_id"],
                                  "operation_id": task["operation_id"], "action": action})
        self.assertEqual((result["task_id"], result["operation_id"]), (task["task_id"], task["operation_id"]))
        return result

    def read(self, runtime, task):
        return runtime.dispatch(EVENTS_ROUTE, self.index, {**self.scope, "task_id": task["task_id"], "cursor": 0})["task"]

    def wait_paused(self, runtime, task):
        deadline = monotonic() + 4
        while monotonic() < deadline:
            observed = self.read(runtime, task)
            if observed["status"] == "paused":
                return observed
            sleep(0.02)
        self.fail("Attempt did not enter the paused state.")

    def test_unsent_opencode_design_retries_after_shared_login_on_the_same_session(self):
        ready = Event()
        seen = []

        def adapter(work, _directory):
            session = work.task["session_id"] or "design-native"
            work.transition("session_ready", session_id=session)
            if not ready.is_set():
                raise NativeOutcome("paused", "opencode_chat_login_required")
            work.before_send(running=True)
            seen.append((work.task["operation_id"], session, work.prompt))
            return {"text": '{"records":[{"topic":"resource","finding":"choice","decision":"retain","source_lines":[1]}]}'}

        runtime = self.runtime(adapter, "runtime")
        original = runtime.dispatch(RUN_ROUTE, self.index, {
            **self.scope, "operation_id": "design-model-auth", "base_revision": 0, "prompt": "Design a tide clock.",
        })
        paused = self.wait_paused(runtime, original)
        self.assertEqual(paused["run"]["dispatch_state"], "not_sent")
        self.assertEqual(seen, [])
        ready.set()
        queued = self.control(runtime, paused, "recover")
        self.assertEqual(queued["run"]["generation"], paused["run"]["generation"] + 1)
        deadline = monotonic() + 4
        while (observed := self.read(runtime, original))["status"] != "completed" and monotonic() < deadline:
            sleep(.02)
        self.assertEqual(observed["status"], "completed")
        self.assertEqual(observed["session_id"], "design-native")
        self.assertEqual(seen, [("design-model-auth", "design-native", "Design a tide clock.")])

    def test_stop_is_scoped_to_exact_attempt_and_preserves_checkpoint(self):
        started = {name: Event() for name in ("stop-me", "keep-running")}
        signals = {}

        def adapter(work, _):
            operation = work.task["operation_id"]
            signals[operation] = work.stop
            work.transition("session_ready", session_id="original-" + operation)
            work.transition("running")
            started[operation].set()
            self.assertTrue(work.stop.wait(6))
            raise NativeOutcome("paused", "outcome_unknown")

        runtime = self.runtime(adapter, "runtime")
        target, other = [runtime.dispatch(RUN_ROUTE, self.index, {
            **self.scope, "operation_id": operation, "base_revision": 0, "prompt": "Design a tide clock.",
        }) for operation in started]
        try:
            self.assertTrue(all(signal.wait(2) for signal in started.values()))
            with self.assertRaises(ProjectError):
                self.control(runtime, {**target, "operation_id": "different-operation"}, "stop")
            receipt = self.control(runtime, target, "stop")
            self.assertEqual(receipt["status"], "stopping")
            paused = self.wait_paused(runtime, target)
            self.assertEqual(paused["diagnostic"], "stopped_outcome_unknown")
            self.assertEqual(paused["run"]["stop_checkpoint"]["status"], "running")
            self.assertEqual(paused["run"]["stop_checkpoint"]["session_id"], "original-stop-me")
            self.assertGreater(paused["run"]["stop_checkpoint"]["cursor"], 0)
            self.assertFalse(signals["keep-running"].is_set())
            self.assertEqual(self.read(runtime, other)["status"], "running")
            self.assertEqual(self.control(runtime, target, "recover"), paused)
        finally:
            for signal in signals.values():
                signal.set()

    def test_only_saved_unsent_prompt_at_current_revision_restarts(self):
        sent = []
        arrived = Event()

        def resumed(work, _):
            work.before_send()
            sent.append((work.task["task_id"], work.task["operation_id"], work.prompt))
            arrived.set()
            raise NativeOutcome("paused", "outcome_unknown")

        prior = self.register("queued-before-restart")
        superseded = self.register("superseded")
        runtime = self.runtime(resumed, "replacement")
        self.assertEqual(self.read(runtime, prior)["diagnostic"], "dispatch_not_sent")
        def same_observation(_):
            try:
                return self.control(runtime, prior, "recover")["run"]["generation"]
            except ProjectError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as calls:
            results = list(calls.map(same_observation, range(2)))
        self.assertTrue(arrived.wait(3))
        self.assertCountEqual(results, [1, "operation_conflict"])
        self.assertEqual(sent, [(prior["task_id"], prior["operation_id"], "Design a tide clock.")])
        with self.assertRaises(ProjectError) as old_generation:
            self.control(runtime, prior, "stop")
        self.assertEqual(old_generation.exception.code, "operation_conflict")
        self.index.submit_intake("Harbor", self.project["id"], IntakeSubmission(
            "later-chat", 0, IntakeContent.chat("A later design revision."),
        ))
        with self.assertRaises(ProjectError) as stale:
            self.control(runtime, superseded, "recover")
        self.assertEqual(stale.exception.code, "invalid_revision")

    def test_stop_before_opencode_prompt_sends_nothing_even_after_the_old_stop_check(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch

        from workbench.execution_runtime import NativeTask
        from workbench.opencode_native import run_opencode

        runtime = self.runtime(run_opencode, "runtime")
        task = self.register("stop-at-native-boundary", self.store("runtime"))
        before_send = NativeTask.before_send
        api = Mock()

        def stop_before_running(work, *, running=False):
            self.control(runtime, task, "stop")
            before_send(work, running=running)

        with patch("workbench.opencode_native._server", return_value=nullcontext(api)), patch(
            "workbench.opencode_native._native_session", return_value="owned-session",
        ), patch("workbench.opencode_native.opencode_research.select_chatgpt", return_value="owned-session"), patch("workbench.opencode_native._ready_scope"), patch(
            "workbench.opencode_native._messages", return_value=[],
        ), patch("workbench.opencode_native.reply_stream", return_value=nullcontext()) as preview, patch.object(
            NativeTask, "before_send", stop_before_running,
        ):
            runtime._execute(NativeTask(self.store("runtime"), task, "Design a tide clock.", Event()))

        preview.assert_called_once()
        api.request.assert_not_called()
        state = self.read(runtime, task)
        self.assertEqual(state["status"], "paused")
        self.assertEqual(state["diagnostic"], "dispatch_not_sent")
        self.assertEqual(state["run"]["dispatch_state"], "not_sent")

    def test_rescheduled_work_checks_revision_at_the_actual_native_boundary(self):
        entered = Event()
        release = Event()
        sent = []

        def adapter(work, _):
            entered.set()
            self.assertTrue(release.wait(4))
            work.before_send()
            sent.append(work.task["operation_id"])

        prior = self.register("resume-before-preflight")
        runtime = self.runtime(adapter, "replacement")
        try:
            self.control(runtime, prior, "recover")
            self.assertTrue(entered.wait(3))
            self.index.submit_intake("Harbor", self.project["id"], IntakeSubmission(
                "preflight-edit", 0, IntakeContent.chat("A new draft before the dispatch."),
            ))
        finally:
            release.set()
        paused = self.wait_paused(runtime, prior)
        self.assertEqual(paused["diagnostic"], "recovery_base_changed")
        self.assertEqual(paused["run"]["dispatch_state"], "not_sent")
        self.assertEqual(sent, [])

    def test_closed_service_marks_queued_work_not_sent(self):
        from threading import Thread

        runtime = self.runtime(lambda *_: self.fail("Service shutdown unexpectedly started an adapter."), "runtime")
        release = Event()
        for _ in range(2):
            runtime.pool.submit(release.wait, 4)
        task = runtime.dispatch(RUN_ROUTE, self.index, {**self.scope, "operation_id": "queued-on-close",
                                "base_revision": 0, "prompt": "Design a tide clock."})
        closing = Thread(target=runtime.close)
        closing.start()
        try:
            self.assertTrue(runtime.stop.wait(3))
        finally:
            release.set()
            closing.join(timeout=5)
        self.assertFalse(closing.is_alive())
        paused = self.wait_paused(runtime, task)
        self.assertEqual(paused["diagnostic"], "dispatch_not_sent")
        self.assertEqual(paused["run"]["dispatch_state"], "not_sent")

    def test_codex_stop_after_preparation_prevents_native_turn_start(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch

        from workbench.codex_native import run_codex
        from workbench.execution_runtime import NativeTask

        self.index.set_executor("Harbor", self.project["id"], "codex")
        runtime = ExecutionRuntime(self.workspace, "runtime", {"codex": run_codex})
        self.addCleanup(runtime.close)
        store = self.store("runtime")
        send = NativeTask.before_send

        for scenario in ("before-turn-start", "thread-setup-transport-loss"):
            with self.subTest(scenario=scenario):
                task = self.register(scenario, store)
                work = NativeTask(store, task, "Design a tide clock.", Event())

                def open_thread(*_):
                    if scenario == "thread-setup-transport-loss":
                        work.stop.set()
                        raise OSError("The app-server closed during thread setup.")
                    return {"thread": {"id": str(uuid4())}, "cwd": task["directory"],
                            "sandbox": {"type": "readOnly", "networkAccess": False}}

                def stop_before_handoff(active, *, running=False):
                    self.assertEqual(scenario, "before-turn-start")
                    self.control(runtime, task, "stop")
                    send(active, running=running)

                request = Mock(side_effect=open_thread)
                server = nullcontext((request, Mock(), SimpleNamespace(pid=None)))
                with patch("workbench.codex_native._preflight", return_value=[]), patch(
                    "workbench.codex_reply.codex_app_server", return_value=server,
                ), patch.object(NativeTask, "before_send", stop_before_handoff):
                    runtime._execute(work)

                request.assert_called_once_with("thread/start", {"cwd": task["directory"], "sandbox": "read-only"})
                paused = self.wait_paused(runtime, task)
                self.assertEqual((paused["diagnostic"], paused["run"]["dispatch_state"]), ("dispatch_not_sent", "not_sent"))

    def test_guard_completed_then_stopped_before_native_handoff_is_proven_unsent(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch

        from workbench import execution_runs
        from workbench.execution_runtime import NativeTask
        from workbench.opencode_native import run_opencode

        runtime = self.runtime(run_opencode, "runtime")
        store = self.store("runtime")
        task = self.register("stopped-after-guard", store)
        work = NativeTask(store, task, "Design a tide clock.", Event())
        api = Mock()
        boundary = execution_runs.dispatch_boundary

        def stop_after_guard(*args, **kwargs):
            recorded, changed = boundary(*args, **kwargs)
            self.assertTrue(changed)
            self.assertEqual(recorded["run"]["dispatch_state"], "uncertain")
            work.stop.set()
            return recorded, changed

        with patch("workbench.opencode_native._server", return_value=nullcontext(api)), patch(
            "workbench.opencode_native._native_session", return_value="fixture-known",
        ), patch("workbench.opencode_native.opencode_research.select_chatgpt", return_value="fixture-known"), patch("workbench.opencode_native._ready_scope"), patch(
            "workbench.opencode_native._messages", return_value=[],
        ), patch("workbench.opencode_native.reply_stream", return_value=nullcontext()), patch.object(
            execution_runs, "dispatch_boundary", side_effect=stop_after_guard,
        ):
            runtime._execute(work)
        api.request.assert_not_called()
        paused = self.wait_paused(runtime, task)
        self.assertEqual((paused["diagnostic"], paused["run"]["dispatch_state"]), ("dispatch_not_sent", "not_sent"))

    def test_native_guard_makes_one_post_boundary_cancellation_observation(self):
        from unittest.mock import Mock

        from workbench.execution_runtime import NativeTask

        store = self.store("runtime")
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled):
                task = store.start(self.register(f"single-observation-{cancelled}", store))
                stop = Mock()
                stop.is_set.side_effect = (False, cancelled, True)
                work = NativeTask(store, task, "Design a tide clock.", stop)
                if cancelled:
                    with self.assertRaises(NativeOutcome) as error:
                        work.before_send(running=True)
                    self.assertEqual((error.exception.status, error.exception.diagnostic),
                                     ("paused", "dispatch_not_sent"))
                    self.assertEqual(work.task["run"]["dispatch_state"], "not_sent")
                else:
                    work.before_send(running=True)
                    self.assertEqual(work.task["run"]["dispatch_state"], "uncertain")
                self.assertEqual(stop.is_set.call_count, 2)

    def test_opencode_shutdown_during_native_lookup_never_downgrades_a_prompt_transport_loss(self):
        from contextlib import nullcontext
        from unittest.mock import Mock, patch

        from workbench.execution_runtime import NativeTask
        from workbench.opencode_native import NativeHTTPError, run_opencode

        runtime = self.runtime(run_opencode, "runtime")
        store = self.store("runtime")
        identity = "a" * 32

        for scenario in ("lookup", "handoff"):
            with self.subTest(scenario=scenario):
                original = store.transition(self.register("original-" + scenario, store), "completed", session_id=identity)
                owner = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
                resumed, _ = store.register(ExecutionIntent(
                    "resume-" + scenario, "Design a tide clock.", None, tuple(original[key] for key in owner),
                ))
                Path(resumed["directory"]).mkdir(parents=True)
                work = NativeTask(store, resumed, "Design a tide clock.", Event())

                def failure(method, route, _data=None):
                    if scenario == "handoff" and method == "GET":
                        return {"id": identity, "location": {"directory": resumed["directory"]}}
                    work.stop.set()
                    raise NativeHTTPError(503)

                api = Mock()
                api.request.side_effect = failure
                with patch("workbench.opencode_native._server", return_value=nullcontext(api)), patch(
                    "workbench.opencode_native.opencode_research.select_chatgpt", return_value=identity,
                ), patch("workbench.opencode_native._ready_scope"), patch(
                    "workbench.opencode_native._messages", return_value=[],
                ), patch("workbench.opencode_native.reply_stream", return_value=nullcontext()):
                    runtime._execute(work)

                paused = self.wait_paused(runtime, resumed)
                if scenario == "lookup":
                    api.request.assert_called_once_with("GET", f"/api/session/{identity}")
                    expected = ("dispatch_not_sent", "not_sent")
                else:
                    self.assertEqual(api.request.call_count, 2)
                    self.assertEqual(api.request.call_args.args[:2], ("POST", f"/api/session/{identity}/prompt"))
                    expected = ("outcome_unknown", "uncertain")
                self.assertEqual((paused["diagnostic"], paused["run"]["dispatch_state"]), expected)

    def test_task_claim_is_atomic_under_repeated_scheduling(self):
        store = self.store("earlier")
        task = self.register("single-claim", store)
        self.assertEqual(store.start(task)["status"], "starting")
        with self.assertRaises(ProjectError) as duplicate:
            store.start(task)
        self.assertEqual(duplicate.exception.code, "operation_conflict")

    def test_new_worker_reattaches_readonly_to_exact_live_process_then_refuses_resend(self):
        from workbench.execution_runs import track_process
        from workbench.native_process import process_identity

        runtime = self.runtime(lambda *_: self.fail("Uncertain execution was sent again."), "replacement")
        old = self.store("earlier")
        task = old.transition(self.register("in-flight", old), "running", session_id="owned-session")
        proc = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(8)"],
                                creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            created, active = process_identity(proc.pid)
            self.assertTrue(active)
            track_process(old, task, proc.pid, created)
            updated = self.control(runtime, task, "recover")
            self.assertEqual(updated["status"], "running")
            self.assertEqual(updated["run"]["process_state"], "active")
            with self.assertRaises(ProjectError) as forbidden:
                self.control(runtime, task, "stop")
            self.assertEqual(forbidden.exception.code, "task_pending")
        finally:
            proc.terminate()
            proc.wait(timeout=3)
        paused = self.wait_paused(runtime, task)
        self.assertEqual(paused["diagnostic"], "outcome_unknown")
        self.assertEqual(self.control(runtime, task, "recover"), paused)
