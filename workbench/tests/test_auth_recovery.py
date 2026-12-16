"""Verify preflight and exact same-operation retries (ADR-0034, AD-8)."""

from contextlib import nullcontext
from pathlib import Path
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from workbench import opencode_native as native, opencode_research as research
from workbench.execution_runs import CONTROL_ROUTE
from workbench.native import NativeOutcome
from workbench.gds_research import RESEARCH_ID
from workbench.tests import test_gds_execution as gds
from workbench.tests import test_session_replacement as replacements, test_project_chat as chat
from workbench.execution import RESUME_ROUTE
from workbench.execution_intent import _OWNER
from workbench.paths import ProjectError
from workbench.session_replacement import REPLACE_ROUTE


class AuthRecoveryTests(unittest.TestCase):
    setUp = gds.GDSExecutionTests.setUp
    runtime = gds.GDSExecutionTests.runtime
    launch = gds.GDSExecutionTests.launch
    wait = gds.GDSExecutionTests.wait
    status = gds.GDSExecutionTests.status
    scope = staticmethod(gds.GDSExecutionTests.scope)

    def test_first_get_timeouts_are_unsent_but_session_creation_is_not_a_probe(self):
        auth = {"id": "openai", "connections": [{"type": "credential", "method": "oauth"}]}
        model = {**research.CHATGPT_MODEL, "enabled": True, "status": "active", "variants":[{"id":"high"}]}
        self.enterContext(patch.object(native.opencode_api, "resolve", return_value=(None,dict(research.CHATGPT_MODEL,variant="high"))))
        for index, path in enumerate(("/api/location", "/api/integration/openai", "/api/model", "/api/session")):
            api = Mock()
            api.request.side_effect = [{}, auth, [model]][:index] + [TimeoutError()]
            work = SimpleNamespace(task={"session_id": None, "run": {"dispatch_state": "not_sent"}},
                                   workflow=None, stop=Event(), check_stop=Mock(), before_send=Mock())
            with self.subTest(path=path), patch.object(native, "_server", return_value=nullcontext(api)), \
                 self.assertRaises(NativeOutcome) as blocked:
                native.run_opencode(work, Path("fixture"))
            self.assertEqual(api.request.call_args.args[:2], ("GET" if index < 3 else "POST", path))
            self.assertEqual(blocked.exception.diagnostic,
                             "dispatch_not_sent" if index < 3 else "executor_connection_failed")
            work.before_send.assert_not_called()

    def test_read_only_preflight_transient_http_errors_are_unsent(self):
        for code in (500, 502, 503):
            api = Mock()
            api.request.side_effect = native.NativeHTTPError(code)
            with self.subTest(code=code), self.assertRaises(NativeOutcome) as stopped:
                research.select_chatgpt(api, None, Event(), Mock(), native.NativeHTTPError, research=False)
            self.assertEqual((stopped.exception.status, stopped.exception.diagnostic), ("paused", "dispatch_not_sent"))
            api.request.assert_called_once_with("GET", "/api/location")

    def test_first_research_preflight_retries_the_same_operation(self):
        calls = []
        api = Mock()
        api.request.side_effect = native.NativeHTTPError(504)

        def adapter(work, directory):
            if not work.task["run"]["generation"]:
                with patch.object(native, "_server", return_value=nullcontext(api)), patch.object(native, "_selected_skill"):
                    return native.run_opencode(work, directory)
            work.transition("session_ready", session_id="created-once")
            work.before_send(running=True)
            calls.append((work.task["operation_id"], work.prompt))
            raise NativeOutcome("paused", "outcome_unknown")

        runtime = self.runtime(adapter)
        paused = self.wait(runtime, self.launch(runtime, RESEARCH_ID, "preflight"), "paused")
        self.assertEqual(paused["diagnostic"], "dispatch_not_sent")
        api.request.assert_called_once_with("GET", "/api/location")
        body = dict(self.scope(self.harbor), task_id=paused["task_id"], operation_id="preflight",
                    generation=0, action="retry_unsent")
        task = self.wait(runtime, runtime.dispatch(CONTROL_ROUTE, self.index, body), "paused")
        self.assertEqual(task["run"]["generation"], 1)
        self.assertEqual(calls, [("preflight", "Fictional tide clock.")])

    def test_first_chat_and_research_wait_before_session_creation(self):
        for workflow, diagnostics in ((None, research.CHAT_AUTH_BLOCKERS),
                                      (SimpleNamespace(workflow=SimpleNamespace(id=RESEARCH_ID)),
                                       research.RESEARCH_AUTH_BLOCKERS)):
            for logged_in, reason in enumerate(diagnostics):
                api = Mock()
                connections = [{"type": "credential", "method": "oauth"}] if logged_in else []
                api.request.side_effect = [{}, {"id": "openai", "connections": connections}, []]
                work = SimpleNamespace(task={"session_id": None}, workflow=workflow,
                                       stop=Event(), check_stop=Mock(), before_send=Mock())
                with self.subTest(reason=reason), patch.object(native, "_server", return_value=nullcontext(api)), \
                     patch.object(native, "_selected_skill"), patch.object(research, "monotonic", side_effect=[1, 2, 99]), \
                     self.assertRaises(NativeOutcome) as rejected:
                    native.run_opencode(work, Path("fixture"))
                self.assertEqual(rejected.exception.diagnostic, reason)
                self.assertTrue(all(args[0] == "GET" for args, _ in api.request.call_args_list))
                work.before_send.assert_not_called()

    def test_research_auth_retry_retains_operation_prompt_and_checkpoint(self):
        sent = []
        for reason in research.RESEARCH_AUTH_BLOCKERS:
            def adapter(work, _):
                if work.task["run"]["generation"] == 0:
                    raise NativeOutcome("retryable", reason)
                work.transition("session_ready", session_id="created-once")
                work.before_send(running=True)
                sent.append((work.task["operation_id"], work.prompt))
                raise NativeOutcome("paused", "outcome_unknown")

            runtime = self.runtime(adapter)
            launch = self.launch(runtime, RESEARCH_ID, reason)
            original = self.wait(runtime, launch, "retryable")
            self.assertIsNone(original["session_id"])
            body = {**self.scope(self.harbor), "action": "recover", "operation_id": reason,
                    "task_id": original["task_id"], "generation": 0}
            from workbench.execution_results import artifact_key

            source = Path(original["directory"]) / (artifact_key(reason, 0) + ".input.txt")
            prompt = source.read_bytes()
            source.write_bytes(b"Changed")
            review = runtime.dispatch(CONTROL_ROUTE, self.index, body)
            self.assertEqual(review["write_review"]["reason"], "input_mismatch")
            source.write_bytes(prompt)
            restored = runtime.dispatch(CONTROL_ROUTE, self.index, body)
            self.assertEqual((restored["status"], restored["diagnostic"]), ("retryable", reason))
            self.assertEqual(restored["run"], original["run"])
            self.assertEqual(runtime.dispatch(CONTROL_ROUTE, self.index, body), restored)
            again = runtime.dispatch(CONTROL_ROUTE, self.index, {**body, "action": "retry_unsent"})
            self.assertEqual(again["run"]["generation"], 1)
            self.assertEqual(again["gds"]["checkpoint"], original["gds"]["checkpoint"])
            self.assertEqual(self.wait(runtime, again, "paused")["session_id"], "created-once")
        self.assertEqual(sent, [(reason, "Fictional tide clock.") for reason in research.RESEARCH_AUTH_BLOCKERS])


class InitialReplacementTests(unittest.TestCase):
    fixture = replacements.SessionReplacementTests
    setUp, adapter, dispatch = fixture.setUp, fixture.adapter, fixture.dispatch
    owner = staticmethod(fixture.owner)
    original, await_state = fixture.original, fixture.await_state

    def blocked(self, reason):
        old = self.original(self.harbor, "lost-history", "missing_session")

        def adapter(work, directory):
            if work.task["operation_id"] == "replacement" and not work.task["run"]["generation"]:
                work.transition("session_ready", session_id="same-native")
                raise NativeOutcome("paused", reason)
            return self.adapter(work, directory)

        self.runtime.adapters["opencode"] = adapter
        self.request = dict(task_id=old["task_id"], operation_id=old["operation_id"], session_id=old["session_id"])
        self.dispatch(REPLACE_ROUTE, self.harbor, **self.request, replacement_id="replacement")
        task = self.await_state(self.harbor, "replacement", "paused")
        self.assertEqual(task["run"]["dispatch_state"], "not_sent")
        self.retry = dict(task_id=task["task_id"], operation_id="replacement", generation=0, action="recover")
        with self.assertRaises(ProjectError) as denied:
            self.dispatch(RESUME_ROUTE, self.harbor, **{k: task[k] for k in _OWNER}, operation_id="other", prompt="New")
        self.assertEqual(denied.exception.code, "session_reopen_required")
        return task

    def check_retry(self, reason):
        task = self.blocked(reason)
        queued = self.dispatch(CONTROL_ROUTE, self.harbor, **self.retry)
        self.assertEqual(queued["run"]["generation"], 1)
        done = self.await_state(self.harbor, "replacement", "completed")
        self.assertEqual((done["task_id"], done["session_id"]), (task["task_id"], "same-native"))
        self.assertEqual(len(self.seen), 1)
        self.assertIsNotNone(self.seen[0][1])
        with self.assertRaises(ProjectError):
            self.dispatch(CONTROL_ROUTE, self.harbor, **self.retry)

    def test_login(self):
        self.check_retry(research.CHAT_LOGIN_REQUIRED)

    def test_model(self):
        self.check_retry(research.CHAT_MODEL_UNAVAILABLE)

    def test_stop(self):
        self.check_retry("dispatch_not_sent")

    def test_superseded_unsent_message_never_retries(self):
        self.blocked("dispatch_not_sent")
        self.dispatch(REPLACE_ROUTE, self.harbor, **self.request, replacement_id="new",
                      previous_replacement_id="replacement", generation=0)
        self.await_state(self.harbor, "new", "completed")
        old = self.await_state(self.harbor, "replacement", "paused")
        self.assertFalse(old["replacement"]["initial_retry"])
        with self.assertRaises(ProjectError) as denied:
            self.dispatch(CONTROL_ROUTE, self.harbor, **self.retry)
        self.assertEqual(denied.exception.code, "session_reopen_required")
        self.assertEqual(self.seen, [])


    def test_first_chat_login_before_session_creation_keeps_original_turn(self):
        from workbench import project_chat
        calls = []

        def adapter(work, _):
            operation = work.task["operation_id"]
            if operation == "missing":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if operation == "later":
                raise NativeOutcome("paused", "chat_context_changed")
            if operation == "replace" and not work.task["run"]["generation"]:
                raise NativeOutcome("paused", research.CHAT_LOGIN_REQUIRED)
            work.transition("session_ready", session_id="session-" + operation)
            work.before_send(running=True)
            calls.append((operation, work.prompt))
            return {"text": "Reply"}

        self.runtime.adapters["opencode"] = adapter
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Start", thread_id=None, operation_id="chat", base_revision=0)
        self.await_state(self.harbor, "chat", "completed")
        thread = self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="chat")["turn"]["thread_id"]
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Continue", thread_id=thread, previous_operation="chat",
                      operation_id="missing", base_revision=0)
        old = self.await_state(self.harbor, "missing", "missing_session")
        self.dispatch(REPLACE_ROUTE, self.harbor, task_id=old["task_id"], operation_id="missing",
                      session_id=old["session_id"], replacement_id="replace")
        paused = self.await_state(self.harbor, "replace", "paused")
        self.assertIsNone(paused["session_id"])
        self.dispatch(CONTROL_ROUTE, self.harbor, task_id=paused["task_id"], operation_id="replace",
                      generation=0, action="recover")
        self.await_state(self.harbor, "replace", "completed")
        turn = self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="missing")["turn"]
        self.assertEqual((turn["reply"], turn["task"]["operation_id"]), ("Reply", "replace"))
        self.assertEqual(calls, [("chat", "Start"), ("replace", "Continue")])
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Next", thread_id=thread,
                      previous_operation="missing", operation_id="later", base_revision=0)
        later = self.await_state(self.harbor, "later", "paused")
        self.assertNotIn("initial_retry", later["replacement"])
        cancelled = self.dispatch(CONTROL_ROUTE, self.harbor, task_id=later["task_id"], operation_id="later",
                                  generation=0, action="cancel_unsent")
        self.assertEqual(cancelled["status"], "cancelled")


class LookupRecoveryTests(unittest.TestCase):
    fixture = replacements.SessionReplacementTests
    setUp, adapter, dispatch = fixture.setUp, fixture.adapter, fixture.dispatch
    owner = staticmethod(fixture.owner)
    original, await_state = fixture.original, fixture.await_state

    def test_lookup_timeout_and_prior_unsent_record_retry_only_the_bound_operation(self):
        for op in ("lookup", "prior"):
            calls = []
            api = Mock()
            api.request.side_effect = TimeoutError

            def adapter(work, directory):
                if work.task["operation_id"] == op:
                    if work.task["run"]["generation"]:
                        calls.append((work.task["session_id"], work.prompt))
                    elif op == "prior":
                        raise NativeOutcome("paused", "outcome_unknown")
                    else:
                        with patch.object(native, "_server", return_value=nullcontext(api)):
                            return native.run_opencode(work, directory)
                return self.adapter(work, directory)

            self.runtime.adapters["opencode"] = adapter
            task = self.original(self.harbor, op, "paused")
            if op == "lookup":
                api.request.assert_called_once_with("GET", "/api/session/lookup-initial-native")
                self.assertEqual(task["diagnostic"], "dispatch_not_sent")
            self.assertEqual((task["run"]["dispatch_state"], calls), ("not_sent", []))
            self.dispatch(CONTROL_ROUTE, self.harbor, action="recover", generation=0,
                          task_id=task["task_id"], operation_id=op)
            done = self.await_state(self.harbor, op, "completed")
            self.assertEqual((done["task_id"], done["run"]["generation"]), (task["task_id"], 1))
            self.assertEqual(calls, [(op + "-initial-native", "Continue the verified design.")])

    draft = fixture.draft

    def test_replacement_uses_a_distinct_verified_revision_and_rechecks_its_digest(self):
        from workbench import project_chat
        calls = []

        def adapter(work, _):
            op = work.task["operation_id"]
            if op == "missing":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if op == "replacement" and not work.task["run"]["generation"]:
                raise NativeOutcome("paused", research.CHAT_MODEL_UNAVAILABLE)
            work.transition("session_ready", session_id="native-" + op)
            work.before_send(running=True)
            calls.append((op, work.prompt, work.model_prompt))
            return {"text": "Reply"}

        self.runtime.adapters["opencode"] = adapter
        self.draft(self.harbor, "old", "Old design")
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Start", thread_id=None, operation_id="chat", base_revision=1)
        self.await_state(self.harbor, "chat", "completed")
        thread = self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="chat")["turn"]["thread_id"]
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Continue", thread_id=thread, previous_operation="chat",
                      operation_id="missing", base_revision=1)
        old = self.await_state(self.harbor, "missing", "missing_session")
        self.assertEqual(old["run"]["dispatch_state"], "not_sent")
        new = self.draft(self.harbor, "new", "Current design")
        request = dict(task_id=old["task_id"], operation_id="missing", session_id=old["session_id"],
                       replacement_id="replacement")

        def digest(op, value=None):
            with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, _):
                if value is not None:
                    db.execute("UPDATE project_chat_input SET digest=? WHERE operation_id=?", (value, op))
                return db.execute("SELECT digest FROM project_chat_input WHERE operation_id=?", (op,)).fetchone()[0]

        saved = digest("missing")
        digest("missing", "invalid")
        with self.assertRaises(ProjectError) as rejected:
            self.dispatch(REPLACE_ROUTE, self.harbor, **request)
        self.assertEqual(rejected.exception.code, "chat_context_changed")
        self.assertEqual(self.await_state(self.harbor, "missing", "missing_session"), old)
        digest("missing", saved)
        self.dispatch(REPLACE_ROUTE, self.harbor, **request)
        first = self.await_state(self.harbor, "replacement", "paused")
        self.assertEqual((first["base_revision"], first["diagnostic"]), (2, research.CHAT_MODEL_UNAVAILABLE))
        self.assertEqual(digest("missing"), saved)
        current = digest("replacement")
        self.assertNotEqual(current, saved)
        retry = dict(task_id=first["task_id"], operation_id="replacement", generation=0, action="recover")
        digest("replacement", "invalid")
        with self.assertRaises(ProjectError) as changed:
            self.dispatch(CONTROL_ROUTE, self.harbor, **retry)
        self.assertEqual(changed.exception.code, "chat_context_changed")
        digest("replacement", current)
        self.dispatch(CONTROL_ROUTE, self.harbor, **retry)
        self.await_state(self.harbor, "replacement", "completed")
        self.assertEqual([(op, prompt) for op, prompt, _ in calls], [("chat", "Start"), ("replacement", "Continue")])
        self.assertIn(new["id"], calls[-1][2])
        self.assertEqual(self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="missing")["turn"]["reply"], "Reply")


class BoundResearchTests(unittest.TestCase):
    fixture = chat.ProjectChatTests
    setUp, service, post, project = fixture.setUp, fixture.service, fixture.post, fixture.project
    send, finished = fixture.send, fixture.finished

    def test_cli_and_service_cannot_supersede_a_bound_unsent_research_answer(self):
        import json
        from argparse import ArgumentParser
        from time import monotonic, sleep
        from workbench import execution_cli

        parser = ArgumentParser()
        execution_cli.add_execution_commands(parser.add_subparsers(dest="command"))
        sent = []

        def adapter(work, directory):
            op = work.task["operation_id"]
            if op in research.RESEARCH_AUTH_BLOCKERS and not work.task["run"]["generation"]:
                raise NativeOutcome("retryable", op)
            work.transition("session_ready", session_id="bound")
            work.before_send(running=True)
            sent.append(op)
            return {"text": json.dumps({
                "state": "awaiting_answer", "step": work.workflow.steps[0], "question": "Confirm scope?",
                "proposed_topic": work.workflow.initial_prompt, "choices": ["C"],
                    "stage_output": "## Game Domain Research Scope Confirmation\nPublic puzzle study.",
                "artifacts": [], "records": [], "citations": []})}

        with self.service(adapter) as api:
            scope = self.project(api, "Harbor")
            self.post(api, "/api/projects/options", **scope, scope="research", action="start",
                      operation_id="start", generation=0)
            self.send(api, scope, "initial", "Public puzzle conventions", kind="research", main=True)
            task = self.finished(api, scope, "initial")["activity"]

            def wait(op, status):
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    current = self.post(api, chat.EVENTS_ROUTE, **scope, operation_id=op)["task"]
                    if current["status"] == status:
                        return current
                    sleep(.04)
                self.fail(f"Expected {status}, saw {current['status']}")

            for op in research.RESEARCH_AUTH_BLOCKERS:
                answer = "Focus on tabletop puzzles."
                owner = {k: task[k] for k in _OWNER}
                self.post(api, RESUME_ROUTE, **scope, **owner, operation_id=op, prompt=answer,
                          checkpoint_id=task["gds"]["checkpoint"]["id"])
                blocked = wait(op, "retryable")
                self.assertEqual((blocked["session_id"], blocked["run"]["dispatch_state"]), ("bound", "not_sent"))
                checkpoint = blocked["gds"]["checkpoint"]["id"]
                args = parser.parse_args(["resume", "Harbor", task["task_id"], answer, "--checkpoint-id", checkpoint])
                with self.assertRaises(ProjectError) as denied:
                    execution_cli.run_execution_command(api, args, {})
                self.assertEqual(denied.exception.code, "task_pending")
                self.assertEqual(wait(op, "retryable"), blocked)
                command = ["recover-task", "Harbor", task["task_id"], op, "--generation", "0"]
                for _ in range(2):
                    execution_cli.run_execution_command(api, parser.parse_args(command + ["--check-only"]), {})
                    self.assertEqual(wait(op, "retryable"), blocked)
                args = parser.parse_args(command if op == research.RESEARCH_AUTH_BLOCKERS[0] else command + ["--retry-unsent"])
                execution_cli.run_execution_command(api, args, {})
                task = wait(op, "awaiting_answer")
                self.assertEqual((task["session_id"], task["run"]["generation"]), ("bound", 1))
            self.assertEqual(sent, ["initial", *research.RESEARCH_AUTH_BLOCKERS])
