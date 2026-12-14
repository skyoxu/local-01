"""Reject lost or changed references before explicit retry or handoff (AD-8, ADR-0031)."""

from contextlib import closing
import sqlite3
from threading import Event
import unittest

from workbench.execution_runs import CONTROL_ROUTE
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.projects import DATABASE
from workbench.tests import test_artifact_chat_context as references


class OriginalInputTests(unittest.TestCase):
    fixture = references.ChildReferenceTests
    setUp, service, post, project = fixture.setUp, fixture.service, fixture.post, fixture.project
    send, finished, design = fixture.send, fixture.finished, fixture.design

    def test_missing_input_proof_never_authorizes_retry_and_allows_unsent_exit(self):
        self.prompts = {}
        calls = []

        def adapter(work, directory):
            calls.append(work.task["operation_id"])
            if work.prompt == "Blocked":
                raise NativeOutcome("paused", "opencode_chat_login_required")
            return self.fixture.adapter(self, work, directory)

        with self.service(adapter) as api:
            owner = self.project(api, "Harbor")
            self.send(api, owner, "first", "Blocked", main=True)
            original = self.finished(api, owner, "first")
            task = original["task"]
            body = dict(owner, operation_id="first", task_id=task["task_id"], action="retry_unsent", generation=0)
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                db.execute("DELETE FROM project_chat_input WHERE operation_id='first'")
                db.commit()
                refused = self.post(api, CONTROL_ROUTE, **body)
                self.assertEqual((refused["diagnostic"], refused["run"]), ("chat_context_changed", task["run"]))
                for action in ("recover", "retry_unsent"):
                    with self.assertRaises(ProjectError) as rejection:
                        self.post(api, CONTROL_ROUTE, **{**body, "action": action})
                    self.assertEqual(rejection.exception.code, "chat_context_changed")
                self.assertIsNone(db.execute("SELECT 1 FROM project_chat_input WHERE operation_id='first'").fetchone())
            self.assertEqual(calls, ["first"])
            self.post(api, CONTROL_ROUTE, **{**body, "action": "cancel_unsent"})
            self.send(api, owner, "second", "New input", original["thread_id"], previous_operation="first", main=True)
            self.assertEqual(self.finished(api, owner, "second")["reply"], "Scoped reply.")
            self.assertEqual(self.finished(api, owner, "first")["text"], "Blocked")
            self.assertEqual(calls, ["first", "second"])

    def test_reference_loss_cannot_silently_change_the_original_request(self):
        self.prompts = {}
        configured, release = Event(), Event()
        attempted = []

        def adapter(work, directory):
            if work.task["operation_id"] == "ask":
                if work.task["run"]["generation"] == 0:
                    raise NativeOutcome("paused", "dispatch_not_sent")
                configured.set()
                self.assertTrue(release.wait(5))
                work.before_send(running=True)
                attempted.append(work.prompt)
            return self.fixture.adapter(self, work, directory)

        with self.service(adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            _, child = self.design("original", "main")
            self.send(self.api, self.owner, "ask", "What is the tide clock?", self.thread,
                      previous_operation="original", skill_reference="original", main=True)
            task = self.finished(self.api, self.owner, "ask")["task"]
            body = dict(self.owner, operation_id="ask", task_id=task["task_id"], action="recover", generation=0)
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                row = db.execute("SELECT * FROM project_chat_reference WHERE operation_id='ask'").fetchone()
                for sql in ("DELETE FROM project_chat_reference WHERE operation_id='ask'",
                            "UPDATE project_chat_reference SET snapshot='{}' WHERE operation_id='ask'"):
                    db.execute(sql)
                    db.commit()
                    with self.assertRaises(ProjectError) as rejection:
                        self.post(self.api, CONTROL_ROUTE, **body)
                    self.assertEqual(rejection.exception.code, "chat_context_changed")
                    db.execute("INSERT OR REPLACE INTO project_chat_reference VALUES (?,?,?,?,?)", row)
                    db.commit()
                try:
                    self.assertEqual(self.post(self.api, CONTROL_ROUTE, **body)["run"]["generation"], 1)
                    self.assertTrue(configured.wait(4))
                    original = db.execute("SELECT markdown FROM executor_gds_candidate WHERE task_id=?", (child,)).fetchone()[0]
                    db.execute("UPDATE executor_gds_candidate SET markdown='changed' WHERE task_id=?", (child,))
                    db.commit()
                finally:
                    release.set()
            stopped = self.finished(self.api, self.owner, "ask")["task"]
            self.assertEqual((stopped["diagnostic"], stopped["run"]["dispatch_state"]), ("chat_context_changed", "not_sent"))
            self.assertEqual(attempted, [])

            body["generation"] = 1
            with self.assertRaises(ProjectError) as changed:
                self.post(self.api, CONTROL_ROUTE, **body)
            self.assertEqual(changed.exception.code, "chat_context_changed")
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                db.execute("UPDATE executor_gds_candidate SET markdown=? WHERE task_id=?", (original, child))
                db.commit()
            retry = self.post(self.api, CONTROL_ROUTE, **body)
            self.assertEqual((retry["operation_id"], retry["run"]["generation"]), ("ask", 2))
            self.assertEqual(self.finished(self.api, self.owner, "ask")["task"]["status"], "completed")
            self.assertEqual(attempted, ["What is the tide clock?"])
            with self.assertRaises(ProjectError):
                self.post(self.api, CONTROL_ROUTE, **{**body, "generation": 2, "action": "cancel_unsent"})

    def test_delegated_child_rechecks_the_selected_evidence_at_handoff_and_retry(self):
        from time import monotonic, sleep
        from workbench.execution import EVENTS_ROUTE

        self.prompts = {}
        ready, release = Event(), Event()
        sent = []

        def adapter(work, directory):
            delegated = work.workflow and work.prompt == "forward tide clock"
            if delegated:
                ready.set()
                self.assertTrue(release.wait(5))
            result = self.fixture.adapter(self, work, directory)
            if delegated:
                sent.append(work.design_context["creator_selected_child_context"])
            return result

        def settled(identity):
            deadline = monotonic() + 5
            while monotonic() < deadline:
                task = self.post(self.api, EVENTS_ROUTE, **self.owner, cursor=0, task_id=identity)["task"]
                if task["status"] not in ("queued", "starting", "session_ready", "running"):
                    return task
                sleep(.05)
            self.fail("The delegated operation did not settle.")

        with self.service(adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            _, prior = self.design("original", "main")
            self.send(self.api, self.owner, "forward", "forward tide clock", self.thread, main=True,
                      previous_operation="original", kind="design", skill_reference="original")
            child = self.finished(self.api, self.owner, "forward")["delegation"]["child_task_id"]
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                try:
                    self.assertTrue(ready.wait(4))
                    text = db.execute("SELECT markdown FROM executor_gds_candidate WHERE task_id=?", (prior,)).fetchone()[0]
                    db.execute("UPDATE executor_gds_candidate SET markdown='changed' WHERE task_id=?", (prior,))
                    db.commit()
                finally:
                    release.set()
                task = settled(child)
                self.assertEqual((task["diagnostic"], task["run"]["dispatch_state"]), ("chat_context_changed", "not_sent"))
                body = dict(self.owner, operation_id=task["operation_id"], task_id=child, action="recover", generation=0)
                with self.assertRaises(ProjectError) as changed:
                    self.post(self.api, CONTROL_ROUTE, **body)
                self.assertEqual(changed.exception.code, "chat_context_changed")
                self.assertEqual(sent, [])
                db.execute("UPDATE executor_gds_candidate SET markdown=? WHERE task_id=?", (text, prior))
                db.commit()
            self.assertEqual(self.post(self.api, CONTROL_ROUTE, **body)["run"]["generation"], 1)
            self.assertEqual(settled(child)["status"], "completed")
            self.assertEqual([item["operation_id"] for item in sent], ["original"])
            self.assertEqual(sent[0]["artifacts"][0]["excerpt"], text)

    def test_failed_preflight_can_be_explicitly_cancelled_without_losing_the_turn(self):
        self.prompts = {}

        def adapter(work, directory):
            if work.prompt == "Blocked":
                raise NativeOutcome("paused", "chat_context_changed")
            return self.fixture.adapter(self, work, directory)

        with self.service(adapter) as api:
            owner = self.project(api, "Harbor")
            self.send(api, owner, "first", "Blocked", main=True)
            original = self.finished(api, owner, "first")
            task, thread = original["task"], original["thread_id"]
            self.assertIsNone(task["session_id"])
            body = dict(owner, operation_id="first", task_id=task["task_id"], action="cancel_unsent", generation=0)
            with self.assertRaises(ProjectError):
                self.send(api, owner, "next", "Continue", thread, previous_operation="first", main=True)
            with self.assertRaises(ProjectError):
                self.post(api, CONTROL_ROUTE, **{**body, "generation": 1})
            from argparse import ArgumentParser
            from workbench import execution_cli

            parser = ArgumentParser()
            execution_cli.add_execution_commands(parser.add_subparsers(dest="command"))
            args = parser.parse_args(["cancel-unsent", "Harbor", task["task_id"], "first", "--generation", "0"])
            cancelled = execution_cli.run_execution_command(api, args, {})
            self.assertEqual(cancelled, self.post(api, CONTROL_ROUTE, **body))
            self.assertEqual(cancelled, self.post(api, CONTROL_ROUTE, **{**body, "action": "recover"}))
            self.assertEqual((cancelled["status"], cancelled["diagnostic"]), ("cancelled", "unsent_cancelled"))
            self.send(api, owner, "next", "Continue", thread, previous_operation="first", main=True)
            self.assertEqual(self.finished(api, owner, "next")["reply"], "Scoped reply.")
            history = self.finished(api, owner, "first")
            self.assertEqual((history["task"], history["text"]), (cancelled, "Blocked"))
            self.assertEqual(list(self.prompts), ["next"])
            self.assertEqual(self.finished(api, owner, "next")["task"]["task_id"], task["task_id"])
            self.api, self.owner, self.thread = api, owner, thread
            _, child = self.design("design", "next")
            from workbench import project_chat_context

            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                db.row_factory = sqlite3.Row
                context = project_chat_context.read(db, (self.workspace.id, owner["project_id"]), child)
                self.assertEqual([item["text"] for item in context["creator_inputs"]], ["Continue"])

    def test_replacement_memory_excludes_unrequested_child_records_and_generated_sources(self):
        from workbench.session_replacement import REPLACE_ROUTE
        from workbench import execution_choice, session_memory
        from unittest.mock import patch

        self.prompts, observed = {}, []

        def adapter(work, directory):
            if work.task["operation_id"] == "missing":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if work.task["operation_id"] == "replacement":
                work.transition("session_ready", session_id="replacement-session")
                work.before_send(running=True)
                observed.append((work.replacement_memory, work.model_prompt))
                return {"text": "Recovered"}
            return self.fixture.adapter(self, work, directory)

        with self.service(adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            _, child = self.design("hidden", "main")
            self.send(self.api, self.owner, "missing", "Continue", self.thread,
                      previous_operation="hidden", main=True)
            task = self.finished(self.api, self.owner, "missing")["task"]
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                db.row_factory = sqlite3.Row
                scope = self.workspace.id, self.owner["project_id"]
                project = db.execute("SELECT * FROM project").fetchone()
                from workbench.execution_intent import _ROLE
                self.assertIn(child, dict(execution_choice.main_records(db, scope, project, 0, _ROLE)))
                with patch.object(session_memory, "current_design_inputs",
                                  return_value=[{"id": "child-source", "kind": "generated", "task_id": child}]):
                    self.assertEqual(session_memory._sources(db, scope, None, allowed_sources=set()), [])
            self.post(self.api, REPLACE_ROUTE, **self.owner, task_id=task["task_id"], operation_id="missing",
                      session_id=task["session_id"], replacement_id="replacement")
            self.assertEqual(self.finished(self.api, self.owner, "missing")["reply"], "Recovered")
            (memory, prompt), = observed
            self.assertEqual(memory["verified_design_records"], [])
            self.assertNotIn(child, prompt)
            self.assertNotIn("hidden tide clock", prompt)
            self.assertIn("A harbor", prompt)

    def test_replacement_refuses_a_lost_selection_before_changing_the_thread(self):
        from workbench.session_replacement import REPLACE_ROUTE

        self.prompts = {}

        def adapter(work, directory):
            if work.task["operation_id"] == "missing":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            return self.fixture.adapter(self, work, directory)

        with self.service(adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            self.design("original", "main")
            self.send(self.api, self.owner, "missing", "What is the tide clock?", self.thread,
                      previous_operation="original", skill_reference="original", main=True)
            task = self.finished(self.api, self.owner, "missing")["task"]
            self.assertEqual(task["status"], "missing_session")
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                db.execute("DELETE FROM project_chat_reference WHERE operation_id='missing'")
                db.commit()
                with self.assertRaises(ProjectError) as rejected:
                    self.post(self.api, REPLACE_ROUTE, **self.owner, task_id=task["task_id"], operation_id="missing",
                              session_id=task["session_id"], replacement_id="blocked")
                self.assertEqual(rejected.exception.code, "chat_context_changed")
                self.assertEqual(db.execute("SELECT task_id FROM project_chat_thread WHERE thread_id=?",
                                            (self.thread,)).fetchone()[0], task["task_id"])
                self.assertIsNone(db.execute("SELECT 1 FROM executor_attempt WHERE operation_id='blocked'").fetchone())
