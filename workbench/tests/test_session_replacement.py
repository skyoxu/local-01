"""Verify exact missing-history evidence and project-bound replacement memory (AD-3, ADR-0031)."""

from contextlib import contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4
import json
import unittest

from workbench import interviews, opencode_native
from workbench.codex_skill_scope import CodexRequestError, MissingThreadRollout, verify_saved_thread
from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE, RUN_ROUTE
from workbench.execution_runtime import ExecutionRuntime
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.opencode_native import NativeHTTPError, _native_session
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.tests.gds_publication_fixture import DRAFT_BODY, fixture_store, link_brief, publish_brief
from workbench.session_replacement import REPLACE_ROUTE


class NativeHistoryTests(unittest.TestCase):
    def test_codex_requires_exact_metadata_error_and_absent_rollout(self):
        identity = str(uuid4())
        cwd = Path.cwd()

        @contextmanager
        def server(*_):
            request = Mock(side_effect=CodexRequestError(-32600, f"thread not loaded: {identity}"))
            yield request
            request.assert_called_once_with("thread/read", {"threadId": identity, "includeTurns": False})

        for unavailable, diagnostic in ((MissingThreadRollout("missing"), "codex_history_missing"),
                                        (PermissionError("unreadable"), "outcome_unknown"),
                                        (ValueError("ambiguous"), "outcome_unknown")):
            with self.subTest(diagnostic=diagnostic), patch("workbench.codex_skill_scope.codex_app_server", server), patch(
                "workbench.codex_skill_scope._rollout", side_effect=unavailable,
            ), self.assertRaises(NativeOutcome) as failure:
                verify_saved_thread(Path("codex.exe"), [], cwd, {}, identity)
            self.assertEqual(failure.exception.diagnostic, diagnostic)

    def test_codex_pinned_missing_sessions_and_foreign_working_directory(self):
        from workbench.codex_native import run_codex

        identity = str(uuid4())
        root = Path(self.enterContext(TemporaryDirectory(dir="logs", prefix="local01-codex-probe-"))).resolve()
        cwd = root / "task"
        cwd.mkdir()

        @contextmanager
        def missing(*_):
            yield Mock(side_effect=CodexRequestError(-32600, f"thread not loaded: {identity}"))

        with patch("workbench.codex_skill_scope.codex_app_server", missing), self.assertRaises(NativeOutcome) as absent:
            verify_saved_thread(Path("codex.exe"), [], cwd, {"CODEX_HOME": str(root)}, identity)
        self.assertEqual(absent.exception.diagnostic, "codex_history_missing")

        @contextmanager
        def other_task(*_):
            yield Mock(return_value={"thread": {"id": identity, "cwd": str(root), "turns": []}})

        work = SimpleNamespace(workflow=None, task={"session_id": identity}, check_stop=Mock(), before_send=Mock())
        with patch("workbench.codex_skill_scope.codex_app_server", other_task), patch(
            "workbench.codex_native._preflight", return_value=[],
        ), patch("workbench.codex_native.subprocess.Popen") as native, self.assertRaises(NativeOutcome) as foreign:
            run_codex(work, cwd)
        self.assertEqual(foreign.exception.diagnostic, "session_mismatch")
        native.assert_not_called()
        work.before_send.assert_not_called()

    def test_opencode_exact_known_session_404_is_distinct_from_connection_failure_and_foreign_history(self):
        identity = "a" * 32
        directory = Path.cwd()
        for code, expected in ((404, NativeOutcome), (403, NativeHTTPError), (500, NativeHTTPError)):
            api = Mock()
            api.request.side_effect = NativeHTTPError(code)
            with self.assertRaises(expected) as failure:
                _native_session(api, directory, identity)
            api.request.assert_called_once_with("GET", f"/api/session/{identity}")
            if code == 404:
                self.assertEqual(failure.exception.diagnostic, "opencode_history_missing")
        api = Mock()
        api.request.return_value = {"id": identity, "location": {"directory": str(directory.parent)}}
        with self.assertRaises(NativeOutcome) as foreign:
            _native_session(api, directory, identity)
        self.assertEqual(foreign.exception.diagnostic, "session_mismatch")


class SessionReplacementTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir="logs", prefix="local01-replacement-"))).resolve()
        private = root / "private"
        private.mkdir()
        self.workspace = SimpleNamespace(id=uuid4().hex + uuid4().hex, record=private / "service.json")
        self.index = ProjectIndex(root / "projects", self.workspace.id)
        self.harbor = self.index.create("Harbor")["project"]
        self.clock = self.index.create("Clock")["project"]
        self.seen = []
        self.runtime = ExecutionRuntime(self.workspace, "worker", {"opencode": self.adapter})
        self.addCleanup(self.runtime.close)

    def adapter(self, work, _):
        operation = work.task["operation_id"]
        if operation in ("lost-history", "uncertain-history"):
            diagnostic = "opencode_history_missing" if operation == "lost-history" else "executor_connection_failed"
            raise NativeOutcome("missing_session" if operation == "lost-history" else "paused", diagnostic)
        if operation == "replacement":
            self.seen.append((work.task, work.replacement_memory, work.model_prompt))
        work.transition("running", session_id=work.task["session_id"] or f"{operation}-native")
        return {"text": json.dumps({"records": [{"topic": "resource", "finding": "choice",
                                                   "decision": "decide", "source_lines": [1]}]})}

    @staticmethod
    def owner(project):
        return {"name": project["name"], "project_id": project["id"]}

    def dispatch(self, route, project, **selection):
        return self.runtime.dispatch(route, self.index, {**self.owner(project), **selection})

    def await_state(self, project, operation, status):
        deadline = monotonic() + 4
        while monotonic() < deadline:
            card = self.dispatch(EVENTS_ROUTE, project, operation_id=operation)["task"]
            if card["status"] == status:
                return card
            sleep(0.025)
        self.fail(f"{operation} stopped at {card['status']} ({card['diagnostic']}).")

    def draft(self, project, name, text):
        current = self.index.open(project["name"])["project"]
        self.index.submit_intake(project["name"], project["id"], IntakeSubmission(name, current["revision"],
                                 IntakeContent.txt(name + ".txt", text.encode())))
        return self.index.open(project["name"])["project"]["design_inputs"][-1]

    def original(self, project, operation, outcome):
        current = self.index.open(project["name"])["project"]
        first = operation + "-initial"
        self.dispatch(RUN_ROUTE, project, operation_id=first, base_revision=current["revision"], prompt="Design a tide clock.")
        original = self.await_state(project, first, "completed")
        fields = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        self.dispatch(RESUME_ROUTE, project, operation_id=operation, prompt="Continue the verified design.",
                      **{key: original[key] for key in fields})
        return self.await_state(project, operation, outcome)

    def memory(self, project, source, label):
        with self.index.project_transaction(project["name"], project["id"]) as (db, row):
            interviews._initialize(db)
            interviews.save(db, (self.workspace.id, project["id"]), {
                "id": uuid4().hex, "status": "active",
                "source": interviews._select_source(db, (self.workspace.id, project["id"]), source["id"]),
                "resolved": [],
                "asked": [{"id": label + "-answer", "decision": "Use tide-based feedback", "status": "answered",
                           "answer": label + "-CREATOR-ANSWER"},
                          {"id": label + "-pending", "status": "awaiting_answer", "topic": "G1",
                           "decision": "Choose departure rule", "question": label + "-TRUE-PENDING"}],
                "unresolved": [],
            })
            options = json.loads(row["options"])
            options.update(research="skipped", narrative="declined")
            db.execute("UPDATE project SET options=?", (json.dumps(options),))

    def test_replacement_uses_current_authority_without_other_projects_or_raw_history(self):
        self.draft(self.harbor, "old", "OLD-HARBOR-DRAFT")
        foreign_source = self.draft(self.clock, "foreign", "FOREIGN-CLOCK-DRAFT")
        self.memory(self.clock, foreign_source, "FOREIGN")
        original = self.original(self.harbor, "lost-history", "missing_session")
        new_source = self.draft(self.harbor, "new", "CURRENT-HARBOR-DRAFT")
        self.memory(self.harbor, new_source, "HARBOR")
        fields = {"task_id": original["task_id"], "operation_id": original["operation_id"],
                  "session_id": original["session_id"], "replacement_id": "replacement"}
        with self.assertRaises(ProjectError) as outside:
            self.dispatch(REPLACE_ROUTE, self.clock, **fields)
        self.assertEqual(outside.exception.code, "unknown_task")
        with self.assertRaises(ProjectError) as wrong:
            self.dispatch(REPLACE_ROUTE, self.harbor, **{**fields, "session_id": "foreign-native"})
        self.assertEqual(wrong.exception.code, "session_mismatch")
        accepted = self.dispatch(REPLACE_ROUTE, self.harbor, **fields)
        newest = self.await_state(self.harbor, "replacement", "completed")
        self.assertNotEqual(accepted["task_id"], original["task_id"])
        self.assertEqual(self.dispatch(REPLACE_ROUTE, self.harbor, **fields), newest)
        followup = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        self.dispatch(RESUME_ROUTE, self.harbor, operation_id="followup-after-replacement", prompt="Continue this draft.",
                      **{key: newest[key] for key in followup})
        self.await_state(self.harbor, "followup-after-replacement", "completed")
        self.assertEqual(self.dispatch(REPLACE_ROUTE, self.harbor, **fields), newest)
        self.assertEqual(newest["replacement"]["original_session_id"], original["session_id"])
        self.assertEqual(newest["replacement"]["memory_revision"], new_source["revision"])
        self.assertEqual(len(self.seen), 1)
        card, memory, prompt = self.seen[0]
        self.assertIsNone(card["session_id"])
        self.assertEqual(memory["project_options"], {"research": "skipped", "narrative": "declined"})
        self.assertEqual(memory["design_sources"][0]["source_id"], new_source["id"])
        self.assertGreater(memory["last_checkpoint"]["cursor"], 0)
        for marker in ("CURRENT-HARBOR-DRAFT", "HARBOR-CREATOR-ANSWER", "HARBOR-TRUE-PENDING"):
            self.assertIn(marker, prompt)
        for marker in ("FOREIGN", "OLD-HARBOR-DRAFT"):
            self.assertNotIn(marker, prompt)

    def test_replacement_carries_the_saved_gds_answer_and_checkpoint_without_old_thread(self):
        from test_gds_execution import SyntheticRegistry, native_text

        self.runtime.gds = SyntheticRegistry()
        seen = []

        def gds(work, _):
            operation = work.task["operation_id"]
            if operation == "gds-native-lost":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if operation == "gds-initial":
                work.transition("running", session_id="gds-original-native")
                return native_text("awaiting_answer", "discovery", question="Choose a mode.",
                                   choices=("Express", "Facilitative"))
            seen.append((work.task["session_id"], work.workflow.saved_checkpoint.copy(), work.prompt))
            work.transition("running", session_id="gds-replacement-native")
            return native_text("completed", "finalize", artifacts=("gdd.md", "epics.md", "decision-log.md"))

        self.runtime.adapters["opencode"] = gds
        publish_brief(fixture_store(self), 0)
        self.dispatch(RUN_ROUTE, self.harbor, operation_id="gds-initial", base_revision=0, prompt="Design a tide clock.",
                      workflow_id="gds-gdd", mode="interactive")
        old = self.await_state(self.harbor, "gds-initial", "awaiting_answer")
        fields = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        self.dispatch(RESUME_ROUTE, self.harbor, operation_id="gds-native-lost", prompt="Express",
                      checkpoint_id=old["gds"]["checkpoint"]["id"], **{key: old[key] for key in fields})
        gap = self.await_state(self.harbor, "gds-native-lost", "missing_session")
        saved = gap["history_gap"]["last_checkpoint"]["gds"]
        self.assertEqual(saved["id"], old["gds"]["checkpoint"]["id"])
        self.dispatch(REPLACE_ROUTE, self.harbor, task_id=gap["task_id"], operation_id=gap["operation_id"],
                      session_id=gap["session_id"], replacement_id="new-gds-session")
        done = self.await_state(self.harbor, "new-gds-session", "completed")
        self.assertEqual(done["session_id"], "gds-replacement-native")
        native_before, checkpoint, prompt = seen[0]
        self.assertIsNone(native_before)
        self.assertNotEqual(checkpoint["id"], saved["id"])
        self.assertEqual(checkpoint["working_mode"], "express")
        self.assertEqual((checkpoint["pending_reply"], prompt), ("Express", "Express"))

    def test_still_current_exact_workflow_source_survives_chat_but_not_a_changed_draft(self):
        from test_gds_execution import SyntheticRegistry, native_text

        self.runtime.gds = SyntheticRegistry()
        def workflow(work, _):
            operation = work.task["operation_id"]
            if operation == "anchored-missing":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if operation == "anchored-then-stop":
                work.transition("session_ready", session_id="anchored-native")
                raise NativeOutcome("retryable", "fixture_waiting")
            work.before_send(running=True)
            work.transition("running", session_id="replacement-native")
            return native_text("completed", "SKILL.md", artifacts=("DESIGN.md", "EXPERIENCE.md"))

        self.runtime.adapters["opencode"] = workflow
        source = self.draft(self.harbor, "source", "# Harbor\n" + DRAFT_BODY)
        link_brief(fixture_store(self), source)
        self.dispatch(RUN_ROUTE, self.harbor, operation_id="anchored-then-stop", base_revision=1,
                      workflow_id="gds-ux", source_id=source["id"], prompt="Inspect the current design.")
        previous = self.await_state(self.harbor, "anchored-then-stop", "retryable")
        owner = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        self.dispatch(RESUME_ROUTE, self.harbor, operation_id="anchored-missing", prompt="Retry the current design.",
                      checkpoint_id=previous["gds"]["checkpoint"]["id"], **{key: previous[key] for key in owner})
        missing = self.await_state(self.harbor, "anchored-missing", "missing_session")
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "chat", 1, IntakeContent.chat("This conversation leaves the selected draft current."),
        ))
        request = {"task_id": missing["task_id"], "operation_id": missing["operation_id"],
                   "session_id": missing["session_id"]}
        self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="anchored-current")
        completed = self.await_state(self.harbor, "anchored-current", "completed")
        self.assertEqual(completed["replacement"]["memory_revision"], 2)
        self.assertEqual(completed["base_revision"], 1)
        self.assertEqual(completed["gds"]["source_id"], source["id"])

        # Check the same exact source decision after an actual alternate design supersedes it.
        from workbench.session_replacement import _workflow
        self.draft(self.harbor, "new-source", "# Changed Harbor")
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (connection, project):
            scope = (self.workspace.id, self.harbor["id"])
            row = connection.execute("SELECT * FROM executor_task WHERE task_id=?", (missing["task_id"],)).fetchone()
            with self.assertRaises(ProjectError) as retired:
                _workflow(connection, scope, project, row)
            self.assertEqual(retired.exception.code, "session_replacement_denied")

    def test_first_dispatch_rechecks_design_decisions_and_a_legacy_unsent_attempt_can_reopen(self):
        from threading import Event
        from workbench.execution_runs import CONTROL_ROUTE

        entered = Event()
        release = Event()
        sent = []

        def adapter(work, directory):
            operation = work.task["operation_id"]
            if operation == "old-replacement":
                entered.set()
                self.assertTrue(release.wait(4))
                work.before_send()
                sent.append(operation)
            return self.adapter(work, directory)

        self.runtime.adapters["opencode"] = adapter
        self.draft(self.harbor, "draft", "An accepted harbor design.")
        old = self.original(self.harbor, "lost-history", "missing_session")
        request = {"task_id": old["task_id"], "operation_id": old["operation_id"],
                   "session_id": old["session_id"], "replacement_id": "old-replacement"}
        pending = self.dispatch(REPLACE_ROUTE, self.harbor, **request)
        try:
            self.assertTrue(entered.wait(3))
            with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, row):
                options = json.loads(row["options"])
                options["research"] = "skipped"
                db.execute("UPDATE project SET options=?", (json.dumps(options),))
                db.execute("DELETE FROM executor_replacement_attempt WHERE replacement_task_id=?", (pending["task_id"],))
        finally:
            release.set()
        paused = self.await_state(self.harbor, "old-replacement", "paused")
        self.assertEqual(paused["diagnostic"], "replacement_context_changed")
        self.assertTrue(paused["replacement"]["reopenable"])
        self.assertEqual(paused["base_revision"], pending["base_revision"])
        self.assertEqual(sent, [])
        control = {"task_id": paused["task_id"], "operation_id": paused["operation_id"], "generation": 0, "action": "recover"}
        self.assertEqual(self.dispatch(CONTROL_ROUTE, self.harbor, **control), paused)
        self.dispatch(REPLACE_ROUTE, self.harbor, **{**request, "replacement_id": "replacement",
                      "previous_replacement_id": "old-replacement", "generation": 0})
        self.await_state(self.harbor, "replacement", "completed")
        self.assertEqual(self.seen[0][1]["project_options"]["research"], "skipped")
        history = self.dispatch(REPLACE_ROUTE, self.harbor, **request)
        self.assertEqual(history, {**paused, "replacement": {**paused["replacement"], "reopenable": False}})

    def test_replacement_that_crossed_a_native_boundary_cannot_reopen(self):
        def adapter(work, directory):
            if work.task["operation_id"] == "possibly-sent":
                work.transition("session_ready", session_id="possibly-active-native")
                work.before_send(running=True)
                raise NativeOutcome("paused", "outcome_unknown")
            return self.adapter(work, directory)

        self.runtime.adapters["opencode"] = adapter
        old = self.original(self.harbor, "lost-history", "missing_session")
        request = {"task_id": old["task_id"], "operation_id": old["operation_id"], "session_id": old["session_id"]}
        self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="possibly-sent")
        uncertain = self.await_state(self.harbor, "possibly-sent", "paused")
        self.assertEqual(uncertain["run"]["dispatch_state"], "uncertain")
        self.assertFalse(uncertain["replacement"]["reopenable"])
        with self.assertRaises(ProjectError) as denied:
            self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="replacement",
                          previous_replacement_id="possibly-sent", generation=0)
        self.assertEqual(denied.exception.code, "session_replacement_denied")
        self.assertEqual(self.seen, [])

    def test_proven_unsent_opencode_startup_failure_can_explicitly_reopen(self):
        pid, created = 41234, 12345

        def adapter(work, directory):
            if work.task["operation_id"] != "startup-failed":
                return self.adapter(work, directory)
            process = Mock(pid=pid)
            process.poll.return_value = 1
            with (patch.object(opencode_native, "_installed_executable", return_value=nullcontext(Path("fixture.exe"))),
                  patch.object(opencode_native, "_environment", return_value={}),
                  patch.object(opencode_native.subprocess, "Popen", return_value=process),
                  patch("workbench.native_task.process_identity", return_value=(created, True)),
                  patch.object(opencode_native, "_verified_api") as api):
                try:
                    return opencode_native.run_opencode(work, directory)
                finally:
                    api.assert_not_called()

        self.runtime.adapters["opencode"] = adapter
        old = self.original(self.harbor, "lost-history", "missing_session")
        request = {"task_id": old["task_id"], "operation_id": old["operation_id"], "session_id": old["session_id"]}
        self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="startup-failed")
        failed = self.await_state(self.harbor, "startup-failed", "unavailable")
        self.assertEqual(failed["diagnostic"], "executor_start_failed")
        self.assertEqual(failed["run"]["dispatch_state"], "not_sent")
        self.assertEqual(failed["run"]["native_pid"], pid)
        self.assertIsNone(failed["session_id"])

        refresh = {**request, "replacement_id": "replacement", "previous_replacement_id": "startup-failed"}
        with self.assertRaises(ProjectError) as stale:
            self.dispatch(REPLACE_ROUTE, self.harbor, **refresh, generation=1)
        self.assertEqual(stale.exception.code, "operation_conflict")
        for process in (Mock(return_value=(created, True)), Mock(side_effect=OSError)):
            with patch("workbench.native_process.process_identity", process):
                with self.assertRaises(ProjectError) as denied:
                    self.dispatch(REPLACE_ROUTE, self.harbor, **refresh, generation=0)
            process.assert_called_once_with(pid)
            self.assertEqual(denied.exception.code, "session_replacement_denied")

        with patch("workbench.native_process.process_identity", return_value=(created, False)) as exited:
            self.dispatch(REPLACE_ROUTE, self.harbor, **refresh, generation=0)
            exited.assert_called_once_with(pid)
        replacement = self.await_state(self.harbor, "replacement", "completed")
        self.assertNotEqual(replacement["task_id"], failed["task_id"])
        self.assertEqual(len(self.seen), 1)
        history = self.dispatch(REPLACE_ROUTE, self.harbor, **request, replacement_id="startup-failed")
        self.assertEqual(history, {**failed, "replacement": {**failed["replacement"], "reopenable": False}})

    def test_inconclusive_original_history_never_starts_a_replacement(self):
        original = self.original(self.harbor, "uncertain-history", "paused")
        with self.assertRaises(ProjectError) as unverified:
            self.dispatch(REPLACE_ROUTE, self.harbor, task_id=original["task_id"], operation_id=original["operation_id"],
                          session_id=original["session_id"], replacement_id="replacement")
        self.assertEqual(unverified.exception.code, "session_replacement_denied")
        self.assertEqual(self.seen, [])
