"""Check chat recovery across project changes, cancellations and replacements (AD-8, ADR-0031)."""

from threading import Event
from unittest import TestCase

from workbench import execution_runs, project_chat
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native_task import NativeTask
from workbench.tests import test_reconcile as recovery, test_session_replacement as replacements
from workbench.session_replacement import REPLACE_ROUTE
from workbench.native import NativeOutcome


class ChatRevisionTests(TestCase):
    fixture = recovery.ReconcileTests
    setUp, runtime, store = fixture.setUp, fixture.runtime, fixture.store
    control, read = fixture.control, fixture.read

    def stale(self, stage):
        store = self.store("worker")
        sent = []

        def change():
            self.index.submit_intake("Harbor", self.project["id"], IntakeSubmission(
                "revision", 0, IntakeContent.chat("Updated inputs.")))

        def adapter(work, directory):
            if stage == "boundary":
                change()
            work.before_send()
            sent.append(work.prompt)

        runtime = self.runtime(adapter, "worker")
        turn = project_chat.send(store, {**self.scope, "operation_id": "first", "base_revision": 0,
                                        "thread_id": None, "text": "Old input"})[0]["turn"]
        task = turn["task"]
        if stage != "first":
            task = store.transition(store.start(task), "paused", execution_runs.NOT_SENT)
            task, _ = execution_runs.control(store, {**self.scope, "task_id": task["task_id"],
                                                   "operation_id": "first", "generation": 0, "action": "retry_unsent"})
        if stage != "boundary":
            change()
        runtime._execute(NativeTask(store, task, turn["text"], Event()))
        paused = self.read(runtime, task)
        self.assertEqual((paused["status"], paused["diagnostic"], paused["run"]["dispatch_state"]),
                         ("paused", "chat_context_changed", "not_sent"))
        self.assertEqual(self.control(runtime, paused, "cancel_unsent")["status"], "cancelled")
        new = project_chat.send(store, {**self.scope, "operation_id": "second", "base_revision": 1,
                                       "thread_id": turn["thread_id"], "previous_operation": "first",
                                       "text": "Current input"})[0]["turn"]
        self.assertEqual(new["thread_id"], turn["thread_id"])
        self.assertEqual(sent, [])

    def test_first_message(self):
        self.stale("first")

    def test_before_start(self):
        self.stale("queued")

    def test_at_dispatch(self):
        self.stale("boundary")


class ReplacementRevisionTests(TestCase):
    fixture = replacements.SessionReplacementTests
    setUp, draft, dispatch = fixture.setUp, fixture.draft, fixture.dispatch
    owner, await_state = staticmethod(fixture.owner), fixture.await_state

    def adapter(self, work, directory):
        op = work.task["operation_id"]
        if op == "missing":
            raise NativeOutcome("missing_session", "opencode_history_missing")
        if op == "blocked":
            raise NativeOutcome("paused", "opencode_chat_login_required")
        if op == "unsent":
            raise NativeOutcome("paused", execution_runs.NOT_SENT)
        work.transition("session_ready", session_id=work.task["session_id"] or "native-" + op)
        work.before_send(running=True)
        self.seen.append(op)
        return {"text": "Verified reply."}

    def start_thread(self):
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Start", thread_id=None,
                      operation_id="start", base_revision=0)
        self.await_state(self.harbor, "start", "completed")
        self.thread = self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="start")["turn"]["thread_id"]

    def follow(self, op, previous, status):
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Next", thread_id=self.thread,
                      previous_operation=previous, operation_id=op, base_revision=0)
        return self.await_state(self.harbor, op, status)

    def test_changed_first_replacement_requires_fresh_explicit_reopen(self):
        self.start_thread()
        missing = self.follow("missing", "start", "missing_session")
        request = dict(task_id=missing["task_id"], operation_id="missing", session_id=missing["session_id"])
        self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="blocked")
        first = self.await_state(self.harbor, "blocked", "paused")
        self.draft(self.harbor, "revision", "New version")
        result = self.dispatch(execution_runs.CONTROL_ROUTE, self.harbor, action="retry_unsent",
                               task_id=first["task_id"], operation_id="blocked", generation=0)
        self.assertEqual(result["diagnostic"], "replacement_context_changed")
        self.assertTrue(result["replacement"]["reopenable"])
        self.assertEqual(self.seen, ["start"])
        self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="new",
                      previous_replacement_id="blocked", generation=0)
        self.await_state(self.harbor, "new", "completed")
        self.assertEqual(self.seen, ["start", "new"])
        turn = self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="missing")["turn"]
        self.assertEqual((turn["thread_id"], turn["reply"]), (self.thread, "Verified reply."))

    def test_only_confirmed_unsent_cancellation_can_be_skipped_in_historical_proof(self):
        self.start_thread()
        paused = self.follow("unsent", "start", "paused")
        self.dispatch(execution_runs.CONTROL_ROUTE, self.harbor, task_id=paused["task_id"],
                      operation_id="unsent", generation=0, action="cancel_unsent")
        missing = self.follow("missing", "unsent", "missing_session")
        self.assertEqual(missing["history_gap"]["original_operation_id"], "start")
        self.assertEqual(self.seen, ["start"])
        self.dispatch(REPLACE_ROUTE, self.harbor, task_id=missing["task_id"],
                      operation_id="missing", session_id=missing["session_id"], replacement_id="restored")
        self.await_state(self.harbor, "restored", "completed")
        self.assertEqual(self.seen, ["start", "restored"])

    def test_observer_excludes_cancelled_text_attachment_and_automatic_title(self):
        from workbench import navigation, observations
        self.runtime.adapters["opencode"] = lambda *_: (_ for _ in ()).throw(
            NativeOutcome("paused", execution_runs.NOT_SENT))
        self.dispatch(project_chat.SEND_ROUTE, self.harbor, text="Cancelled words", thread_id=None,
                      attachment={"filename": "never.txt", "content_base64": "SGVsbG8="},
                      operation_id="first", base_revision=0)
        first = self.await_state(self.harbor, "first", "paused")
        self.dispatch(execution_runs.CONTROL_ROUTE, self.harbor, task_id=first["task_id"],
                      operation_id="first", generation=0, action="cancel_unsent")
        owner = self.dispatch(project_chat.HISTORY_ROUTE, self.harbor, operation_id="first")["turn"]
        self.assertEqual(owner["text"], "Cancelled words")
        self.thread = owner["thread_id"]
        self.runtime.adapters["opencode"] = self.adapter
        self.follow("second", "first", "completed")
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            scope = self.workspace.id, self.harbor["id"]
            observed = observations.conversation(db, scope, {"thread_id": self.thread})
            self.assertEqual([item["text"] for item in observed["turns"]], ["Next"])
            self.assertEqual(observed["threads"][0]["title"], "Next")
            self.assertNotIn("never.txt", str(observed))
            self.assertNotIn("Cancelled words", str(navigation.read(db, scope)))
