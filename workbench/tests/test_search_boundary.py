"""Observe the provider search and prompt handoffs independently (AD-8, ADR-0034)."""

from contextlib import nullcontext
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from workbench import opencode_native as native, project_options
from workbench.native import NativeOutcome
from workbench.tests import test_gds_execution as gds
from workbench.execution import RESUME_ROUTE
from workbench.execution_runs import CONTROL_ROUTE
from workbench.execution_intent import _OWNER
from workbench.paths import ProjectError
from workbench.native_task import NativeTask
from workbench.tests import test_execution_control as controls


class ResearchChoiceTests(unittest.TestCase):
    _GDS = gds.GDSExecutionTests
    setUp = _GDS.setUp
    scope = staticmethod(_GDS.scope)
    runtime = _GDS.runtime
    launch = _GDS.launch
    wait = _GDS.wait
    status = _GDS.status

    def change(self, store, op):
        for action in ("skip", "restart"):
            with self.index.project_transaction(store.name, store.project_id) as (connection, project):
                observed = project_options.generation(connection, store.scope, "research")
                project_options.decide(connection, project, store.scope, "research", action, op + action, observed)

    def test_unsent_research_intent_requires_guarded_search_before_retry(self):
        import json
        for operation in ("legacy", "guarded"):
            def adapter(work, directory):
                work.transition("session_ready", session_id="original")
                path = directory / (work.artifact_key + ".research-query.json")
                if operation == "legacy":
                    path.write_text(json.dumps({"provider": "tinyfish", "phase": "step-02-domain-analysis.md",
                                                "dispatch": "intent_recorded"}), encoding="utf-8")
                    raise NativeOutcome("paused", "dispatch_not_sent")
                api = Mock()
                api.request.return_value = [{"id": "tinyfish"}]
                workflow = SimpleNamespace(initial_prompt="Tide clock", steps=["step-02-domain-analysis.md"])
                before = Mock(side_effect=NativeOutcome("paused", "dispatch_not_sent"))
                native.opencode_research.collect_public_sources(api, workflow, work.stop, native.NativeHTTPError,
                                                                before_search=before, intent_path=path)

            runtime = self.runtime(adapter)
            task = self.wait(runtime, self.launch(runtime, native.RESEARCH_ID, operation), "paused")
            self.assertEqual(task["run"]["dispatch_state"], "not_sent")
            body = dict(self.scope(self.harbor), operation_id=operation, task_id=task["task_id"], generation=0)
            with patch.object(runtime, "_schedule", side_effect=lambda store, task, prompt: task) as schedule:
                result = runtime.dispatch(CONTROL_ROUTE, self.index, dict(body, action="retry_unsent"))
                if operation == "legacy":
                    self.assertEqual(result["write_review"]["reason"], "search_dispatch_unverified")
                    for action in ("recover", "reconcile", "retry_unsent"):
                        self.assertEqual(runtime.dispatch(CONTROL_ROUTE, self.index, dict(body, action=action)), result)
                    schedule.assert_not_called()
                else:
                    self.assertEqual(result["run"]["generation"], 1)
                    schedule.assert_called_once()

    def test_refusal_quota_and_invalid_search_response_have_distinct_durable_blockers(self):
        import json
        from workbench.gds_research import RESEARCH_UNAVAILABLE

        for op, failure, expected in (
            ("refusal", native.NativeHTTPError(403), "refused access (HTTP 403)"),
            ("quota", native.NativeHTTPError(429), "quota limit reached (HTTP 429)"),
            ("provider", {"providerID": "other"}, "no verifiable results"),
        ):
            api = Mock()
            api.request.side_effect = [[{"id": "tinyfish"}], failure]

            def adapter(work, directory):
                work.transition("session_ready", session_id="bound-" + op)
                workflow = SimpleNamespace(initial_prompt="Tide clock", steps=["step-02-domain-analysis.md"])
                native.opencode_research.collect_public_sources(api, workflow, work.stop, native.NativeHTTPError,
                                                                before_search=work.before_send)

            runtime = self.runtime(adapter)
            task = self.wait(runtime, self.launch(runtime, native.RESEARCH_ID, op), "retryable")
            self.assertEqual(api.request.call_count, 2)
            self.assertEqual(task["diagnostic"], RESEARCH_UNAVAILABLE)
            self.assertIn(expected, task["gds"]["blocker_message"])
            with self.index.project_observation("Harbor", self.harbor["id"]) as (connection, *_):
                raw = connection.execute("SELECT checkpoint FROM executor_gds WHERE task_id=?",
                                         (task["task_id"],)).fetchone()[0]
            saved = json.loads(raw)
            self.assertEqual(saved["blocker_message"], task["gds"]["blocker_message"])
            self.assertEqual(saved["research_failures"], 1)

    def test_choice_epoch_is_checked_before_every_handoff(self):
        for count in (0, 1):
            sent = []
            def adapter(work, _):
                work.transition("session_ready", session_id="bound")
                if count:
                    work.before_send(running=True)
                    sent.append("search")
                self.change(work.store, work.task["operation_id"])
                work.before_send(running=True)
                sent.append("unexpected")
                raise NativeOutcome("paused", "unexpected")

            runtime = self.runtime(adapter)
            task = self.launch(runtime, native.RESEARCH_ID, "choice" + str(count))
            result = self.wait(runtime, task, "paused")
            self.assertEqual(sent, ["search"] if count else [])
            self.assertEqual(result["diagnostic"], "outcome_unknown" if count else "option_superseded")
            self.assertEqual(result["run"]["dispatch_state"], "uncertain" if count else "not_sent")

    def test_retry_checks_choice_before_advancing_generation(self):
        def adapter(work, _):
            self.change(work.store, "retry")
            raise NativeOutcome("paused", "dispatch_not_sent")

        runtime = self.runtime(adapter)
        task = self.wait(runtime, self.launch(runtime, native.RESEARCH_ID, "retry"), "paused")
        with self.assertRaises(ProjectError) as blocked:
            runtime.dispatch(CONTROL_ROUTE, self.index, {
                **self.scope(self.harbor), "task_id": task["task_id"], "operation_id": task["operation_id"],
                "generation": task["run"]["generation"], "action": "retry_unsent",
            })
        self.assertEqual(blocked.exception.code, "option_superseded")
        self.assertEqual(self.status(runtime, task), task)


class SearchBoundaryTests(unittest.TestCase):
    setUp = controls.ExecutionControlTests.setUp
    store = controls.ExecutionControlTests.store
    register = controls.ExecutionControlTests.register
    runtime = controls.ExecutionControlTests.runtime
    control = controls.ExecutionControlTests.control
    read = controls.ExecutionControlTests.read

    def test_only_a_pre_search_stop_allows_retry(self):
        for scenario in ("history_timeout", "pre_search", "during_search", "lost_search", "gateway_timeout", "gap_timeout", "prompt"):
            with self.subTest(scenario=scenario):
                self.check_search(scenario)

    def check_search(self, scenario):
        store = self.store("worker")
        runtime = self.runtime(native.run_opencode, "worker")
        task = self.register(scenario, store)
        work = NativeTask(store, task, "Design a tide clock.", Event())
        work.workflow = SimpleNamespace(workflow=SimpleNamespace(id=native.RESEARCH_ID), research_search=scenario != "history_timeout",
                                        initial_prompt="Tide clock", steps=["step-02-domain-analysis.md"],
                                        schema=lambda _: {}, research_prompt=lambda *a, **k: "Public research")
        posts = []

        def request(method, path, *args, **kwargs):
            if method == "GET":
                self.assertEqual(path, "/api/websearch/provider")
                self.assertEqual(self.read(runtime, task)["run"]["dispatch_state"], "not_sent")
                if scenario == "pre_search":
                    self.control(runtime, task, "stop")
                    work.stop.set()
                return [{"id": "tinyfish"}]
            self.assertEqual(method, "POST")
            self.assertEqual(self.read(runtime, task)["run"]["dispatch_state"], "uncertain")
            posts.append(path)
            if path == "/api/websearch":
                if scenario == "gateway_timeout":
                    raise native.NativeHTTPError(504)
                if scenario == "lost_search":
                    raise ConnectionError()
                if scenario == "during_search":
                    self.control(runtime, task, "stop")
                    work.stop.set()
                return {"providerID": "tinyfish", "results": [{"url": "https://example.com/source"}]}
            return {"id": "sent", "sessionID": "bound"}

        api = Mock()
        api.request.side_effect = request
        with patch.object(native, "_selected_skill", return_value=None), \
             patch.object(native, "_server", return_value=nullcontext(api)), \
             patch.object(native.opencode_research, "select_chatgpt", return_value="bound"), \
             patch.object(native, "_ready_scope", return_value=None), \
             patch.object(native, "_messages", return_value=[], side_effect=TimeoutError if scenario in ("gap_timeout", "history_timeout") else None), \
             patch.object(native, "reply_stream", return_value=nullcontext()), \
             patch.object(native, "_await_result", side_effect=TimeoutError):
            runtime._execute(work)
        result = self.read(runtime, task)
        if scenario in ("pre_search", "history_timeout"):
            self.assertEqual((result["session_id"], result["run"]["dispatch_state"]), ("bound", "not_sent"))
            self.assertEqual((posts, result["diagnostic"]), ([], "dispatch_not_sent"))
            return
        self.assertEqual(posts, ["/api/websearch"] + (["/api/session/bound/prompt"] if scenario == "prompt" else []))
        self.assertEqual(result["run"]["dispatch_state"], "uncertain")
        self.assertEqual(result["diagnostic"], "stopped_outcome_unknown" if scenario == "during_search" else "outcome_unknown")
        if scenario != "prompt":
            runtime.adapters["opencode"] = Mock(side_effect=AssertionError("Research was sent twice"))
            self.assertEqual(self.control(runtime, result, "recover"), result)
            self.assertEqual(self.control(runtime, result, "reconcile"), result)
            self.assertEqual(self.control(runtime, result, "retry_unsent"), result)
            self.assertEqual(result["status"], "paused")
            self.assert_no_resume(runtime, result)
            runtime.adapters["opencode"].assert_not_called()

    def assert_no_resume(self, runtime, result):
        body = {**self.scope, **{k: result[k] for k in _OWNER}, "operation_id": "new", "prompt": "Continue"}
        with self.assertRaises(ProjectError) as blocked:
            runtime.dispatch(RESUME_ROUTE, self.index, body)
        self.assertEqual(blocked.exception.code, "task_pending")

    def test_prior_connection_failure_with_search_sent_does_not_allow_new_resume(self):
        store = self.store("worker")
        runtime = self.runtime(Mock(), "worker")
        task = store.start(self.register("prior", store))
        task = store.transition(task, "running", session_id="native")
        prior = store.transition(task, "unavailable", "executor_connection_failed")
        self.assert_no_resume(runtime, prior)
        result = self.control(runtime, prior, "recover")
        self.assertEqual((result["status"], result["diagnostic"]), ("paused", "outcome_unknown"))
        self.assertEqual(self.control(runtime, result, "recover"), result)
        runtime.adapters["opencode"].assert_not_called()

    def test_snapshot_includes_legacy_transitions_once_before_both_cursors(self):
        from workbench import execution_history

        store = self.store("same")
        for worker in ("same", "other"):
            owner = self.store(worker)
            task = owner.start(self.register(worker, owner))
            task = owner.transition(task, "running", session_id="bound-" + worker)
            owner.transition(task, "unavailable", "executor_connection_failed")
        unsent = store.start(self.register("unsent", store))
        store.transition(unsent, "unavailable", "executor_connection_failed")
        with self.index.project_observation("Harbor", self.project["id"]) as (db, *_):
            before = db.execute("SELECT MAX(cursor) FROM executor_event").fetchone()[0]
            observed = execution_history.progress(db, store.scope, lambda *_: [])
            self.assertEqual([item["status"] for item in observed], ["unavailable"] * 3)
            self.assertEqual(db.execute("SELECT MAX(cursor) FROM executor_event").fetchone()[0], before)

        first = store.read(self.scope)
        self.assertEqual(first["cursor"], before + 2)
        self.assertEqual(first["option_state"]["event_cursor"], first["cursor"])
        replay = store.read({**self.scope, "cursor": before})
        self.assertEqual(replay["cursor"], first["cursor"])
        self.assertEqual(len(replay["events"]), 2)
        cards = {entry["task"]["operation_id"]: entry for entry in first["tasks"]}
        self.assertEqual(cards["unsent"]["task"]["status"], "unavailable")
        for event in replay["events"]:
            self.assertEqual(event, cards[event["task"]["operation_id"]])
            self.assertEqual(event["task"]["diagnostic"], "outcome_unknown")
        self.assertEqual(store.read(self.scope), first)
        self.assertEqual(store.read({**self.scope, "cursor": first["cursor"]})["events"], [])
