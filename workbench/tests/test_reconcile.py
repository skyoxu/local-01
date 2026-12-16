"""Operation-bound recovery against controlled native responses (ADR-0034, AD-8)."""

from contextlib import nullcontext
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import Mock, patch

from workbench import execution_results, opencode_native, opencode_research, project_chat
from workbench.execution import EVENTS_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission

from workbench import opencode_receipts
from workbench.native import NativeOutcome
from workbench.native_task import NativeTask
from workbench.tests import test_execution_control as controls


class ReconcileTests(unittest.TestCase):
    setUp = controls.ExecutionControlTests.setUp
    store = controls.ExecutionControlTests.store
    register = controls.ExecutionControlTests.register
    runtime = controls.ExecutionControlTests.runtime
    control = controls.ExecutionControlTests.control
    read = controls.ExecutionControlTests.read

    def test_acknowledgement_is_private_and_bound_to_the_queued_attempt(self):
        store = self.store("worker")
        task = store.start(self.register("receipt-owned", store))
        work = NativeTask(store, task, "Design a tide clock.", Event())
        work.transition("session_ready", session_id="native-session")
        work.before_send(running=True)
        opencode_receipts.record(work, "native-user", {"old-id"}, [{"url": "https://example.com/"}])
        with self.assertRaises(NativeOutcome):
            opencode_receipts.record(work, "new-user", {"old-id"}, [])
        work.transition("paused", "outcome_unknown")
        self.assertNotIn("native-user", str(work.task))
        self.assertEqual(opencode_receipts.lookup(store, work.task),
                         (work.prompt, "native-user", {"old-id"}, ["https://example.com/"]))
        for key in ("session_id", "directory", "executor", "project_id", "base_revision"):
            with self.subTest(key=key), self.assertRaises(NativeOutcome):
                opencode_receipts.lookup(store, {**work.task, key: "changed"})

    def test_recovery_uses_recorded_model_and_depth_after_preferences_change(self):
        store = self.store("worker")
        task = store.start(self.register("model-receipt", store))
        work = NativeTask(store, task, "Design a tide clock.", Event())
        work.bound_model = {"providerID":"openai","id":"gpt-6.1-sol","variant":"medium"}
        work.transition("session_ready", session_id="native-session")
        work.before_send(running=True)
        self.assertEqual(opencode_receipts.previous(work),work.bound_model)
        opencode_receipts.prepare(work,"Synthetic",set(),None)
        opencode_receipts.record(work,"native-user",set(),None)
        work.transition("paused","outcome_unknown")
        self.assertEqual(opencode_receipts.lookup(store,work.task,include_model=True)[-1],work.bound_model)

    def chat(self, adapter):
        runtime = self.runtime(adapter, "worker")
        store = self.store("worker")
        turn = project_chat.send(store, {**self.scope, "operation_id": "first", "base_revision": 0,
                                          "thread_id": None, "text": "A tide clock."})[0]["turn"]
        work = NativeTask(store, turn["task"], turn["text"], Event())
        # Simulate a non-default dispatch independently of the machine's current configuration.
        with patch.object(opencode_native.opencode_api,"resolve",return_value=(None,
                {"providerID":"openai","id":"gpt-6.1-sol","variant":"medium"})):
            runtime._execute(work)
        return runtime, work

    def audit(self, runtime, task):
        return runtime.dispatch(EVENTS_ROUTE, self.index, {**self.scope, "task_id": task["task_id"], "cursor": 0})

    def test_stopping_after_dispatch_preserves_private_late_result_until_explicit_review(self):
        def adapter(work, directory):
            work.transition("session_ready", session_id="original")
            work.before_send(running=True)
            from workbench import execution_runs
            execution_runs.control(work.store, {**self.scope, "task_id": work.task["task_id"],
                                   "operation_id": "first", "action": "stop", "generation": 0})
            return {"text": "Late V1 result."}

        runtime, work = self.chat(adapter)
        paused = self.read(runtime, work.task)
        self.assertEqual(paused["diagnostic"], "stopped_outcome_unknown")
        self.assertTrue((Path(work.task["directory"]) / (work.artifact_key + ".result.json")).is_file())
        self.index.submit_intake("Harbor", self.project["id"], IntakeSubmission(
            "later", 0, IntakeContent.chat("A new version.")))
        # A historical input digest is not needed to publish a proven, staged receipt.
        with self.index.project_transaction("Harbor", self.project["id"]) as (connection, _):
            connection.execute("DELETE FROM project_chat_input WHERE operation_id='first'")
        before = self.audit(runtime, paused)
        completed = self.control(runtime, paused, "recover")
        self.assertEqual((completed["status"], completed["base_revision"]), ("completed", 0))
        self.assertEqual(self.control(runtime, paused, "stop"), completed)
        self.assertEqual(self.control(runtime, paused, "recover"), completed)
        self.assertEqual(work.store.transition(paused, "paused", "outcome_unknown"), completed)
        self.assertEqual(execution_results.review(work.store, paused, {"reason": "stale"}), completed)
        after = self.audit(runtime, paused)
        self.assertEqual(after["cursor"], before["cursor"] + 1)
        self.assertEqual(after["project_revision"], before["project_revision"])
        self.assertGreater(after["project_revision"], completed["base_revision"])
        turn = runtime.dispatch(project_chat.HISTORY_ROUTE, self.index, {**self.scope, "operation_id": "first"})["turn"]
        self.assertEqual(turn["reply"], "Late V1 result.")

    def disconnected(self, diagnostic="outcome_unknown"):
        def adapter(work, directory):
            work.transition("session_ready", session_id="original")
            work.before_send(running=True)
            opencode_receipts.record(work, "sent", {"old"}, None)
            raise NativeOutcome("paused", diagnostic)
        runtime, work = self.chat(adapter)
        runtime.adapters["opencode"] = Mock(side_effect=AssertionError("Unexpected dispatch"))
        return runtime, work

    def transcript(self, work, messages, model=None):
        api = Mock()
        session = {"id": "original", "location": {"directory": work.task["directory"]},
                   "model": model or opencode_receipts.model(work)}
        def request(method, path):
            self.assertEqual(method, "GET")
            return {"/api/session/original": session, "/api/plugin": [{"id": "opencode.config.policy"}],
                    "/api/skill": [], "/api/session/original/message?limit=100": messages}[path]
        api.request.side_effect = request
        return patch.object(opencode_native, "_server", return_value=nullcontext(api))

    def test_sent_contract_failure_rechecks_original_response_only(self):
        runtime, work = self.disconnected("executor_contract_unverified")
        task = self.read(runtime, work.task)
        user = {"type": "user", "id": "sent"}
        done = {"type": "idle", "outcome": "succeeded", "id": "idle"}
        reply = {"type": "assistant", "finish": "stop", "id": "reply", "model": opencode_research.CHATGPT_MODEL}
        with self.transcript(work, [done, reply, user]):
            refused = self.control(runtime, task, "recover")
            self.assertEqual(refused["write_review"]["reason"], "executor_contract_unverified")
        reply["content"] = [{"type": "text", "text": "Recovered."}]
        with self.transcript(work, [done, reply, user]):
            restored = self.control(runtime, refused, "recover")
            self.assertEqual((restored["status"], restored["run"]), ("completed", task["run"]))
        runtime.adapters["opencode"].assert_not_called()

    def test_sent_skill_failure_still_requires_the_original_skill(self):
        runtime, work = self.disconnected("opencode_native_skill_unverified")
        task = self.read(runtime, work.task)
        messages = [{"type": "idle", "outcome": "succeeded", "id": "idle"},
                    {"type": "assistant", "finish": "stop", "id": "reply", "model": opencode_research.CHATGPT_MODEL,
                     "content": [{"type": "text", "text": "Incomplete."}]}, {"type": "user", "id": "sent"}]
        with self.transcript(work, messages), patch.object(opencode_native, "_ready_scope", return_value="required skill"):
            refused = self.control(runtime, task, "recover")
            self.assertEqual(refused["write_review"]["reason"], "opencode_native_skill_unverified")
            self.assertEqual((refused["status"], refused["run"]), ("paused", task["run"]))
        runtime.adapters["opencode"].assert_not_called()

    def test_readback_accepts_only_original_ack_and_no_native_post(self):
        runtime, work = self.disconnected()
        task = self.read(runtime, work.task)
        user = {"type": "user", "id": "sent"}
        done = {"type": "idle", "outcome": "succeeded", "id": "idle"}
        reply = {"type": "assistant", "finish": "stop", "id": "reply", "model": opencode_research.CHATGPT_MODEL,
                 "content": [{"type": "text", "text": "Verified."}]}
        for invalid in ([done, {**reply, "parentID": "wrong"}, user],
                        [done, reply, {**reply, "id": "second"}, user],
                        [reply, done, user], [done, user, reply], [done, user],
                        [done, {"id": "old"}, reply, user], [user], [done, reply, {**user, "id": "different"}], [done, reply, user, done],
                        [done, {**reply, "sessionID": "other"}, user], [done, reply, user, {"id": "extra", "type": "user"}]):
            with self.subTest(invalid=invalid), self.transcript(work, invalid):
                self.assertEqual(self.control(runtime, task, "recover"), task)
        with self.transcript(work, [done, reply, user], {"id": "other"}):
            rejected = self.control(runtime, task, "recover")
            self.assertEqual(rejected["write_review"]["reason"], "opencode_model_mismatch")
        with self.transcript(work, [done, reply, user, {**done, "id": "old"}]) as server:
            completed = self.control(runtime, task, "recover")
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(completed, self.control(runtime, task, "recover"))
            server.assert_called_once()
        runtime.adapters["opencode"].assert_not_called()
        self.assertNotIn("Verified.", str(self.audit(runtime, task)))
        turn = runtime.dispatch(project_chat.HISTORY_ROUTE, self.index, {**self.scope, "operation_id": "first"})["turn"]
        self.assertEqual(turn["reply"], "Verified.")

    def test_live_wait_rejects_wrong_parent_multiple_finals_and_scrambled_end(self):
        user = {"id": "sent", "type": "user"}
        idle = {"id": "done", "type": "idle", "outcome": "succeeded"}
        reply = {"type": "assistant", "id": "result", "finish": "stop", "parentID": "sent",
                 "content": [{"type": "text", "text": "OK"}]}
        api = Mock()
        for invalid in ([idle, {**reply, "parentID": "different"}, user], [idle, reply, {**reply, "id": "two"}, user],
                        [reply, idle, user], [idle, user, reply], [user, idle, reply],
                        [idle, {"id": "later", "type": "assistant"}, reply, user]):
            api.request.return_value = invalid
            with self.subTest(invalid=invalid):
                with self.assertRaises(NativeOutcome) as refused:
                    opencode_native._await_result(api, Mock(stop=Event()), "session", set(), "sent")
                self.assertEqual(refused.exception.diagnostic, "outcome_unknown")
        api.request.return_value = [idle, reply, {"id": "tool", "type": "assistant", "finish": "tool-calls"}, user]
        self.assertEqual(opencode_native._await_result(api, Mock(stop=Event()), "session", set(), "sent")["text"], "OK")

    def test_ack_body_must_agree_with_prepared_text_on_live_and_readback_paths(self):
        api, sent = Mock(), []
        done = {"id": "done", "type": "idle", "outcome": "succeeded"}
        reply = {"id": "reply", "type": "assistant", "finish": "stop", "model": opencode_research.CHATGPT_MODEL,
                 "content": [{"type": "text", "text": "Recovered."}]}
        user = {"type": "user", "id": "sent"}

        def request(method, path, payload=None):
            if path == "/api/session/original/prompt":
                sent.append(payload["text"])
                return {"sessionID": "original", "id": "sent"}
            if path.endswith("/wait"):
                return None
            self.assertEqual(method, "GET")
            return [done, reply, {**user, "text": "Different"}] if sent else []

        api.request.side_effect = request
        with patch.object(opencode_native, "_server", return_value=nullcontext(api)), \
             patch.object(opencode_research, "select_chatgpt", return_value="original"), \
             patch.object(opencode_native, "_ready_scope", return_value=None), \
             patch.object(opencode_native, "reply_stream", return_value=nullcontext()):
            runtime, work = self.chat(opencode_native.run_opencode)
        reply["model"] = opencode_receipts.model(work)
        task = self.read(runtime, work.task)
        self.assertEqual(task["diagnostic"], "outcome_unknown")
        self.assertEqual(len(sent), 1)
        self.assertNotIn(sent[0], str(self.audit(runtime, task)))
        for invalid in ({"text": work.prompt}, {"content": [{"type": "text", "text": "Different"}]},
                        {"text": sent[0], "content": "Different"}):
            with self.transcript(work, [done, reply, {**user, **invalid}]):
                self.assertEqual(self.control(runtime, task, "recover"), task)
        ack = opencode_receipts.lookup(work.store, task)[1]
        for valid in (user, {**user, "text": sent[0]}):
            self.assertEqual(opencode_native._parse_messages([done, reply, valid], "original", set(), ack)["text"],
                             "Recovered.")
        with self.transcript(work, [done, reply, {**user, "content": [{"type": "text", "text": sent[0]}]}]):
            self.assertEqual(self.control(runtime, task, "recover")["status"], "completed")
        self.assertEqual(len(sent), 1)

    def test_ack_lost_after_post_uses_only_one_verified_native_turn(self):
        sent = []
        api = Mock()

        def disconnect(method, path, payload):
            self.assertEqual((method, path), ("POST", "/api/session/original/prompt"))
            sent.append(payload["text"])
            raise ConnectionError("No ACK")

        api.request.side_effect = disconnect
        with patch.object(opencode_native, "_server", return_value=nullcontext(api)), \
             patch.object(opencode_research, "select_chatgpt", return_value="original"), \
             patch.object(opencode_native, "_ready_scope", return_value=None), \
             patch.object(opencode_native, "_messages", return_value=[{"id": "earlier"}]), \
             patch.object(opencode_native, "reply_stream", return_value=nullcontext()):
            runtime, work = self.chat(opencode_native.run_opencode)
        task = self.read(runtime, work.task)
        self.assertEqual(task["diagnostic"], "outcome_unknown")
        self.assertEqual(len(sent), 1)
        self.assertNotIn(sent[0], str(self.audit(runtime, task)))
        old = {"id": "earlier"}
        user = {"sessionID": "original", "id": "user", "type": "user",
                "content": [{"type": "text", "text": sent[0]}]}
        done = {"sessionID": "original", "id": "idle", "type": "idle", "outcome": "succeeded"}
        reply = {"sessionID": "original", "id": "reply", "type": "assistant", "finish": "stop",
                 "model": opencode_receipts.model(work), "content": [{"type": "text", "text": "Recovered."}]}
        for invalid in ([done, reply, user], [done, reply, user, {**user, "id": "duplicate"}, old],
                        [done, reply, {**user, "sessionID": "other"}, old], [done, {**reply, "parentID": "other"}, user, old],
                        [done, reply, {**user, "content": [{"type": "text", "text": work.prompt}]}, old],
                        [done, reply, {**user, "content": None}, old], [done, reply, {**reply, "id": "two"}, user, old],
                        [done, reply, old, user], [done, reply, {**user, "sessionID": None}, old]):
            with self.transcript(work, invalid):
                self.assertEqual(self.control(runtime, task, "recover"), task)
        with self.transcript(work, [done, reply, user, old]) as server:
            completed = self.control(runtime, task, "recover")
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(self.control(runtime, task, "recover"), completed)
            server.assert_called_once()
        self.assertEqual(len(sent), 1)

    def test_confirmed_cancel_is_distinct_from_unresolved_stop(self):
        runtime, work = self.disconnected()
        task = self.read(runtime, work.task)
        self.index.submit_intake("Harbor", self.project["id"], IntakeSubmission(
            "later", 0, IntakeContent.chat("A later version.")))
        revision = self.audit(runtime, task)["project_revision"]
        self.assertGreater(revision, task["base_revision"])
        with self.transcript(work, [{"type": "idle", "id": "seen", "outcome": "cancelled"},
                                    {"type": "user", "id": "sent"}]):
            cancelled = self.control(runtime, task, "recover")
            self.assertEqual((cancelled["status"], cancelled["diagnostic"]), ("cancelled", "native_cancelled"))
            self.assertEqual(cancelled, self.control(runtime, task, "recover"))
        self.assertEqual(work.store.transition(task, "paused", "outcome_unknown"), cancelled)
        self.assertEqual(cancelled["base_revision"], task["base_revision"])
        self.assertEqual(self.audit(runtime, task)["project_revision"], revision)

    def test_settled_checkpoint_cannot_regress_to_timeout_after_a_late_failure(self):
        store = self.store("worker")
        task = store.start(self.register("checkpoint", store))
        original = store.transition(task, "running", session_id="native")
        saved = store.transition(original, "awaiting_answer")
        before = store.read({**self.scope, "cursor": 0})
        self.assertEqual(store.transition(original, "paused", "outcome_unknown"), saved)
        self.assertEqual(store.read({**self.scope, "cursor": before["cursor"]})["events"], [])

    def test_quota_filter_and_provider_failure_are_distinct_verified_outcomes(self):
        for category, expected in (("provider.free-limit", "provider_free_limit"),
                                   ("provider.content-filter", "provider_content_filtered"),
                                   ("provider.unavailable", "model_call_failed")):
            with self.subTest(category=category), self.assertRaises(NativeOutcome) as outcome:
                opencode_native._parse_messages([
                    {"type": "idle", "outcome": "failed", "id": "idle", "error": {"type": category}},
                    {"type": "user", "id": "sent"},
                ], "original", set(), "sent")
            self.assertEqual((outcome.exception.status, outcome.exception.diagnostic), ("unavailable", expected))

    def test_unsent_auth_blocker_on_stale_revision_can_exit_without_sending(self):
        from workbench.paths import ProjectError

        def adapter(work, directory):
            raise NativeOutcome("paused", opencode_research.CHAT_LOGIN_REQUIRED)

        runtime, work = self.chat(adapter)
        self.index.submit_intake("Harbor", self.project["id"], IntakeSubmission(
            "later", 0, IntakeContent.chat("A new revision.")))
        with patch.object(runtime, "_schedule") as schedule:
            changed = self.control(runtime, work.task, "retry_unsent")
            self.assertEqual((changed["diagnostic"], changed["run"]), ("chat_context_changed", work.task["run"]))
            with self.assertRaises(ProjectError) as denied:
                self.control(runtime, changed, "retry_unsent")
            self.assertEqual(denied.exception.code, "invalid_revision")
            self.assertEqual(self.control(runtime, changed, "cancel_unsent")["status"], "cancelled")
            schedule.assert_not_called()

    def test_unsent_review_must_clear_before_explicit_retry(self):
        def pause(work, directory):
            raise NativeOutcome("paused", "dispatch_not_sent")

        from workbench.paths import ProjectError

        runtime, work = self.chat(pause)
        task = self.read(runtime, work.task)
        source = Path(task["directory"]) / (work.artifact_key + ".input.txt")
        source.write_text("Changed", encoding="utf-8")
        with patch.object(runtime, "_schedule", side_effect=lambda store, task, prompt: task) as schedule:
            review = self.control(runtime, task, "recover")
            self.assertEqual(review["write_review"]["reason"], "input_mismatch")
            self.assertEqual(self.control(runtime, review, "recover"), review)
            with self.assertRaises(ProjectError):
                self.control(runtime, review, "cancel_unsent")
            absent = source.rename(source.with_suffix(".bak"))
            self.assertEqual(self.control(runtime, review, "recover"), review)
            absent.rename(source)
            source.write_text(work.prompt, encoding="utf-8")
            restored = self.control(runtime, review, "reconcile")
            self.assertEqual((restored["diagnostic"], restored["run"]), ("dispatch_not_sent", task["run"]))
            self.assertNotIn("write_review", restored)
            schedule.assert_not_called()
            for action in ("reconcile", "recover", "reconcile"):
                self.assertEqual(self.control(runtime, review, action), restored)
            schedule.assert_not_called()
            queued = self.control(runtime, restored, "retry_unsent")
            with self.assertRaises(ProjectError) as stale:
                self.control(runtime, review, "reconcile")
            self.assertEqual(stale.exception.code, "operation_conflict")
            self.assertEqual(queued["run"]["generation"], 1)
            schedule.assert_called_once()
            self.assertEqual(schedule.call_args.args[2], work.prompt)

    def test_changed_input_rejected_before_native_inspection(self):
        runtime, work = self.disconnected()
        task = self.read(runtime, work.task)
        (Path(task["directory"]) / (work.artifact_key + ".input.txt")).write_text("Changed", encoding="utf-8")
        with patch.object(opencode_native, "_server") as server:
            refused = self.control(runtime, task, "recover")
            self.assertEqual(refused["write_review"]["reason"], "input_mismatch")
            server.assert_not_called()

    def test_unsent_auth_scope_and_context_reviews_restore_only_the_original_permission(self):
        from workbench.paths import ProjectError

        for index, (status, reason) in enumerate((
            ("paused", opencode_research.CHAT_LOGIN_REQUIRED),
            ("paused", opencode_research.CHAT_MODEL_UNAVAILABLE),
            ("paused", "chat_context_changed"),
            ("unavailable", "executor_scope_unverified"),
        )):
            op = "review-" + str(index)

            def pause(work, directory):
                raise NativeOutcome(status, reason)

            store = self.store("previous")
            task = project_chat.send(store, {**self.scope, "operation_id": op, "base_revision": 0,
                                            "thread_id": None, "text": "Check the tide."})[0]["turn"]["task"]
            work = NativeTask(store, task, "Check the tide.", Event())
            self.runtime(pause, "previous")._execute(work)
            runtime = self.runtime(Mock(), "next")
            task = self.read(runtime, task)
            source = Path(task["directory"]) / (work.artifact_key + ".input.txt")
            source.write_text("Changed", encoding="utf-8")
            with self.subTest(reason=reason), patch.object(runtime, "_schedule", side_effect=lambda s, t, p: t) as schedule:
                review = self.control(runtime, task, "recover")
                self.assertEqual(review["write_review"]["reason"], "input_mismatch")
                self.assertEqual(self.control(runtime, review, "recover"), review)
                with self.assertRaises(ProjectError):
                    self.control(runtime, review, "cancel_unsent")
                source.write_text(work.prompt, encoding="utf-8")
                restored = self.control(runtime, review, "recover")
                self.assertEqual((restored["status"], restored["diagnostic"]), (status, reason))
                if reason != "chat_context_changed":
                    with self.assertRaises(ProjectError):
                        self.control(runtime, restored, "cancel_unsent")
                absent = source.rename(source.with_suffix(".bak"))
                review = self.control(runtime, restored, "recover")
                self.assertEqual(review["write_review"]["reason"], "input_mismatch")
                absent.rename(source)
                restored = self.control(runtime, review, "recover")
                schedule.assert_not_called()
                self.assertEqual(self.control(runtime, restored, "retry_unsent")["run"]["generation"], 1)
                schedule.assert_called_once()
