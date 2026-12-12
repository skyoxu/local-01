"""Exercise project chat through the real Windows HTTP service with controlled native adapters (AD-1, AD-3, AD-4)."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench.design_flow import DESIGN_FLOW_ROLE
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, RESUME_ROUTE, RUN_ROUTE
from workbench.execution_answers import ROUTE as DETAILS_ROUTE
from workbench.execution_intent import _OWNER, _json
from workbench.execution_runs import CONTROL_ROUTE
from workbench.instance import OPEN_ROUTE, PROJECTS_ROUTE, Workspace
from workbench.gds_registry import CATALOG_ROUTE
from workbench.intake import INTAKE_ROUTE
from workbench.native import NativeOutcome
from workbench.opencode_research import CHAT_LOGIN_REQUIRED
from workbench.paths import ProjectError
from workbench.project_chat import HISTORY_ROUTE, SEND_ROUTE
from workbench.projects import DATABASE
from workbench.service import WorkspaceServer
from workbench.session_replacement import REPLACE_ROUTE
from workbench.tests.test_gds_execution import SyntheticRegistry, native_text


class ChatFixtureRegistry(SyntheticRegistry):
    def load(self, workflow_id):
        return self.require(workflow_id), {"customize.toml": b"fixture", "assets/brief-template.md": b"fixture"}


class ProjectChatTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="logs", prefix="local01-chat-"))).resolve()
        self.private = self.root / "private"
        self.private.mkdir()
        self.workspace = Workspace(self.root, uuid4().hex, self.private / "service.json")

    @contextmanager
    def service(self, adapter):
        with WorkspaceServer(self.workspace, 0) as server:
            server.execution.adapters = {"opencode": adapter}
            server.execution.gds = ChatFixtureRegistry()
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                yield server.instance
            finally:
                server.shutdown()
                worker.join(5)
                self.assertFalse(worker.is_alive())

    def post(self, instance, route, **payload):
        return instance.request("POST", route, payload)

    def project(self, instance, name):
        project = self.post(instance, PROJECTS_ROUTE, name=name)["project"]
        return {"name": project["name"], "project_id": project["id"]}

    def send(self, instance, scope, operation, text, thread=None, **extra):
        return self.post(instance, SEND_ROUTE, **scope, operation_id=operation, text=text, thread_id=thread,
                         base_revision=0, **extra)["turn"]

    def finished(self, instance, scope, operation):
        deadline = monotonic() + 5
        while monotonic() < deadline:
            turn = self.post(instance, HISTORY_ROUTE, **scope, operation_id=operation)["turn"]
            if turn["task"]["status"] not in ("queued", "starting", "session_ready", "running"):
                return turn
            sleep(0.05)
        self.fail("The controlled native turn did not finish.")

    def test_txt_chat_attachment_keeps_its_original_scope_and_sends_readable_text(self):
        seen = {}
        original = "方案：用潮汐钟解谜。\n<literal>"
        payload = {"filename": "Notes.TXT", "content_base64": b64encode(original.encode("gb18030")).decode("ascii")}

        def adapter(work, _directory):
            work.transition("session_ready", session_id=work.task["session_id"] or "native-" + work.task["task_id"])
            work.before_send(running=True)
            seen[work.task["operation_id"]] = json.loads(work.model_prompt.rsplit("\n", 1)[1])
            return {"text": "Read the text attachment."}

        with self.service(adapter) as instance:
            harbor = self.project(instance, "Harbor")
            clock = self.project(instance, "Clock")
            for filename, content, code in (
                ("notes.md", b"plain text", "unsupported_format"),
                ("notes.pdf", b"plain text", "unsupported_format"),
                ("..\\notes.txt", b"plain text", "invalid_txt_name"),
                ("renamed.txt", b"%PDF-1.7", "unsupported_format"),
                ("binary.txt", b"PK\x03\x04", "invalid_txt"),
                ("blank.txt", b" \n", "invalid_txt"),
                ("oversize.txt", b"a" * (1024 * 1024 + 1), "input_too_large"),
            ):
                with self.subTest(filename=filename), self.assertRaises(ProjectError) as failure:
                    self.send(instance, harbor, "invalid-file", "", main=True, attachment={
                        "filename": filename, "content_base64": b64encode(content).decode("ascii"),
                    })
                self.assertEqual(failure.exception.code, code)
            with self.assertRaises(ProjectError) as rejected:
                self.send(instance, harbor, "research-file", "Public title", main=True, kind="research", attachment=payload)
            self.assertEqual(rejected.exception.code, "research_attachment_unsupported")
            self.assertEqual(self.post(instance, HISTORY_ROUTE, **harbor)["turns"], [])

            first = self.send(instance, harbor, "chat-file", "", main=True, attachment=payload)
            completed = self.finished(instance, harbor, "chat-file")
            metadata = {"filename": "Notes.TXT", "byte_count": len(original.encode("gb18030"))}
            self.assertEqual(first["attachment"], metadata)
            self.assertEqual(completed["attachment"], metadata)
            self.assertEqual(seen["chat-file"]["creator_message"], "")
            self.assertEqual(seen["chat-file"]["creator_attachment"], {"filename": "Notes.TXT", "text": original})
            self.assertEqual(self.send(instance, harbor, "chat-file", "", main=True, attachment=payload)["task"]["task_id"],
                             first["task"]["task_id"])
            with self.assertRaises(ProjectError) as conflict:
                self.send(instance, harbor, "chat-file", "", main=True, attachment={**payload, "content_base64": "YQ=="})
            self.assertEqual(conflict.exception.code, "operation_conflict")

            self.send(instance, clock, "no-file", "Continue in this project.", main=True)
            self.finished(instance, clock, "no-file")
            self.assertNotIn("creator_attachment", seen["no-file"])
            self.assertIsNone(self.post(instance, HISTORY_ROUTE, **clock, operation_id="chat-file")["turn"])
            project = self.post(instance, OPEN_ROUTE, name="Harbor")["project"]
            self.assertEqual(project["revision"], 0)
            self.assertEqual(project["sources"], [])

    def test_chatgpt_retry_sends_the_original_turn_once_after_login(self):
        dispatched = []

        def adapter(work, _directory):
            session = work.task["session_id"] or "native-chat"
            work.transition("session_ready", session_id=session)
            if work.task["run"]["generation"] == 0 and work.task["operation_id"] == "first":
                raise NativeOutcome("paused", CHAT_LOGIN_REQUIRED)
            work.before_send(running=True)
            dispatched.append((work.prompt, session))
            return {"text": "Synthetic reply."}

        with self.service(adapter) as instance:
            project = self.project(instance, "Harbor")
            self.send(instance, project, "first", "Original text")
            first = self.finished(instance, project, "first")
            task = first["task"]
            self.assertEqual(task["diagnostic"], CHAT_LOGIN_REQUIRED)
            self.assertEqual(task["run"]["dispatch_state"], "not_sent")
            self.assertEqual(dispatched, [])
            request = {**project, "task_id": task["task_id"], "operation_id": "first",
                       "action": "recover", "generation": task["run"]["generation"]}
            self.post(instance, CONTROL_ROUTE, **request)
            after = self.finished(instance, project, "first")
            self.assertEqual((after["source_id"], after["thread_id"]), (first["source_id"], first["thread_id"]))
            self.assertEqual(after["reply"], "Synthetic reply.")
            with self.assertRaises(ProjectError):
                self.post(instance, CONTROL_ROUTE, **request)
            self.send(instance, project, "follow-up", "Second text", first["thread_id"], previous_operation="first")
            self.finished(instance, project, "follow-up")
            self.assertEqual(dispatched, [("Original text", "native-chat"), ("Second text", "native-chat")])

    def test_scope_recovery_only_retries_the_saved_unsent_chat(self):
        attempts = []

        def adapter(work, _):
            project = work.store.name
            generation = work.task["run"]["generation"]
            attempts.append((project, generation))
            work.transition("session_ready", session_id="fixture-session")
            if generation or project == "Uncertain":
                work.before_send(running=True)
            if not generation:
                raise NativeOutcome("unavailable", "executor_scope_unverified")
            return {"text": "Synthetic reply."}

        with self.service(adapter) as instance:
            for name, dispatch in (("Before Handoff", "not_sent"), ("Uncertain", "uncertain")):
                scope = self.project(instance, name)
                self.send(instance, scope, "original", "Original message.")
                turn = self.finished(instance, scope, "original")
                task = turn["task"]
                self.assertEqual((task["status"], task["diagnostic"], task["run"]["dispatch_state"]),
                                 ("unavailable", "executor_scope_unverified", dispatch))
                receipt = self.post(instance, CONTROL_ROUTE, **scope, task_id=task["task_id"],
                                    operation_id=turn["operation_id"], action="recover",
                                    generation=task["run"]["generation"])
                self.assertEqual(receipt["run"]["generation"], int(dispatch == "not_sent"))
                checked = self.finished(instance, scope, "original")
                self.assertEqual((checked["source_id"], checked["thread_id"]), (turn["source_id"], turn["thread_id"]))
                self.assertEqual(checked["reply"], "Synthetic reply." if dispatch == "not_sent" else None)
                history = self.post(instance, HISTORY_ROUTE, **scope)
                self.assertEqual([saved["operation_id"] for saved in history["turns"]], ["original"])
        self.assertEqual(attempts, [("Before Handoff", 0), ("Before Handoff", 1), ("Uncertain", 0)])

    def test_stream_and_two_turns_survive_restart_and_cli_resume(self):
        started, release = Event(), Event()
        calls = []

        def adapter(work, _directory):
            calls.append((work.task["operation_id"], work.task["session_id"], work.model_prompt, work.output_schema))
            prior = work.task["session_id"] or "native-harbor"
            work.transition("session_ready", session_id=prior)
            work.before_send(running=True)
            work.reply_delta("<b>first")
            started.set()
            release.wait(6)
            return {"text": "<b>first</b>\nSecond line." if len(calls) == 1 else "Follow-up answer."}

        original = "  潮汐钟 <b>创意</b>\r\n第二行  "
        with self.service(adapter) as instance:
            harbor = self.project(instance, "Harbor")
            clock = self.project(instance, "Clock")
            try:
                with ThreadPoolExecutor(2) as clients:
                    responses = [clients.submit(self.send, instance, harbor, "first", original) for _ in range(2)]
                    first, duplicate = [response.result() for response in responses]
                self.assertEqual(first["thread_id"], duplicate["thread_id"])
                self.assertEqual(first["source_id"], duplicate["source_id"])
                self.assertTrue(started.wait(5))
                history = self.post(instance, HISTORY_ROUTE, **harbor, thread_id=first["thread_id"])
                self.assertEqual(history["turns"][0]["preview"], "<b>first")
                self.assertIsNone(history["turns"][0]["reply"])
                self.assertEqual(self.post(instance, DETAILS_ROUTE, **harbor)["answers"], [])
                self.assertEqual(self.post(instance, HISTORY_ROUTE, **clock)["turns"], [])
                with self.assertRaises(ProjectError) as other:
                    self.post(instance, HISTORY_ROUTE, **clock, thread_id=first["thread_id"])
                self.assertEqual(other.exception.code, "unknown_chat_thread")
                with self.assertRaises(ProjectError) as pending:
                    self.send(instance, harbor, "too-soon", "Second", first["thread_id"], previous_operation="first")
                self.assertEqual(pending.exception.code, "task_pending")
                with self.assertRaises(ProjectError) as conflict:
                    self.send(instance, harbor, "first", "Changed input")
                self.assertEqual(conflict.exception.code, "operation_conflict")
            finally:
                release.set()
            first = self.finished(instance, harbor, "first")
            self.assertEqual(first["task"]["status"], "completed")
            self.assertEqual(first["reply"], "<b>first</b>\nSecond line.")
            self.assertEqual(first["text"], original)
            self.assertIsNone(first["preview"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][:2], ("first", None))
            self.assertIsNone(calls[0][3])

        database = self.root / "gdd-projects" / "Harbor" / DATABASE
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("ALTER TABLE project_chat_turn DROP COLUMN kind")
        with self.service(adapter) as instance:
            reopened = self.post(instance, HISTORY_ROUTE, **harbor)
            self.assertEqual(reopened["turns"], [first])
            owner = {key: first["task"][key] for key in _OWNER}
            self.post(instance, RESUME_ROUTE, **harbor, **owner, operation_id="second", prompt="Follow up.")
            second = self.finished(instance, harbor, "second")
            self.assertEqual(second["task"]["status"], "completed")
            self.assertEqual(second["thread_id"], first["thread_id"])
            self.assertEqual(second["task"]["task_id"], first["task"]["task_id"])
            self.assertEqual(second["task"]["session_id"], "native-harbor")
            self.assertEqual(calls[1][:2], ("second", "native-harbor"))
            self.assertEqual(second["reply"], "Follow-up answer.")
            self.assertEqual(self.post(instance, HISTORY_ROUTE, **harbor)["turns"], [first, second])
            with patch("workbench.project_chat.PAGE_SIZE", 1):
                recent = self.post(instance, HISTORY_ROUTE, **harbor)
                older = self.post(instance, HISTORY_ROUTE, **harbor, thread_id=first["thread_id"], before=recent["before"])
                self.assertEqual((older["turns"], recent["turns"]), ([first], [second]))
            self.assertEqual(self.post(instance, PARENT_RESULT_ROUTE, **harbor, task_id=owner["task_id"])["history"], [])
            another = self.send(instance, harbor, "fresh", "Different story.")
            self.assertNotEqual(another["thread_id"], first["thread_id"])
            self.assertNotEqual(another["task"]["task_id"], first["task"]["task_id"])
            self.assertEqual(self.finished(instance, harbor, "fresh")["task"]["status"], "completed")

    def test_design_action_uses_same_creator_text_and_separate_child_context(self):
        calls = []
        child_done = Event()
        sentinel = "PRIVATE_CHILD_OUTPUT"
        foreign_sentinel = "FOREIGN_PROJECT_CREATOR"
        assistant_sentinel = "RAW_ASSISTANT_MESSAGE"
        idea = "A brass tide clock changes which harbor paths are safe."

        def adapter(work, directory):
            calls.append((work.task["role"], work.task["session_id"], work.task["task_id"], directory, work.prompt))
            native = work.task["session_id"] or "native-" + work.task["task_id"]
            work.transition("session_ready", session_id=native)
            work.before_send(running=True)
            if work.design_flow is not None:
                self.assertIn(idea, work.model_prompt)
                self.assertNotIn(assistant_sentinel, work.model_prompt)
                self.assertNotIn(foreign_sentinel, work.model_prompt)
                self.assertEqual(work.design_flow.creator_context["accepted_decision_refs"]["options"]["research"]["choice"],
                                 "skipped")
                proposal = {"project_id": work.store.project_id, "base_revision": work.task["base_revision"],
                            "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": ""}
                if work.prompt == "Request an excluded workflow.":
                    proposal["workflow_id"] = "gds-game-architecture"
                return {"text": json.dumps(proposal)}
            if work.workflow is not None:
                self.assertIn(idea, work.model_prompt)
                self.assertIn("TXT fixture context", work.model_prompt)
                self.assertNotIn(assistant_sentinel, work.model_prompt)
                self.assertNotIn(foreign_sentinel, work.model_prompt)
                self.assertIn('"choice": "skipped"', work.model_prompt)
                result = {"text": json.dumps({"state": "completed", "step": "SKILL.md", "question": "", "choices": [],
                                              "records": [], "artifacts": [{"name": "brief.md", "markdown": "# Brief\n" + idea}]})}
                result["raw_tool_output"] = sentinel
                child_done.set()
                return result
            self.assertNotIn(sentinel, work.model_prompt)
            return {"text": assistant_sentinel}

        errors = []

        def checked_adapter(work, directory):
            try:
                return adapter(work, directory)
            except (AssertionError, KeyError) as error:
                errors.append(repr(error))
                raise NativeOutcome("invalid_result", "controlled_adapter_assertion") from error

        with self.service(checked_adapter) as instance:
            harbor = self.project(instance, "Harbor")
            self.post(instance, "/api/projects/options", **harbor, scope="research", action="skip",
                      operation_id="accepted-choice", generation=0)
            clock = self.project(instance, "Clock")
            self.send(instance, clock, "foreign-source", foreign_sentinel)
            self.finished(instance, clock, "foreign-source")
            text = "  Turn that idea into a brief. "
            self.send(instance, harbor, "initial", idea)
            first = self.finished(instance, harbor, "initial")
            attachment = {"filename": "design.txt", "content_base64": b64encode(b"TXT fixture context").decode("ascii")}
            self.send(instance, harbor, "design", text, first["thread_id"], previous_operation="initial",
                      kind="design", attachment=attachment)
            design = self.finished(instance, harbor, "design")
            self.assertEqual(design["task"]["status"], "completed", errors)
            self.assertTrue(child_done.wait(5), errors)
            self.assertEqual(design["kind"], "design")
            self.assertEqual(design["task"]["role"], DESIGN_FLOW_ROLE)
            self.assertEqual(design["text"], text)
            self.assertIsNone(design["reply"])
            child_id = design["delegation"]["child_task_id"]
            child = self.post(instance, EVENTS_ROUTE, **harbor, task_id=child_id, cursor=0)["task"]
            self.assertNotEqual(child["directory"], design["task"]["directory"])
            self.assertNotEqual(child["session_id"], design["task"]["session_id"])
            self.assertEqual(child["project_id"], harbor["project_id"])
            deadline = monotonic() + 5
            while child["status"] != "completed" and monotonic() < deadline:
                sleep(0.05)
                child = self.post(instance, EVENTS_ROUTE, **harbor, task_id=child_id, cursor=0)["task"]
            self.assertEqual(child["status"], "completed")
            result = self.post(instance, PARENT_RESULT_ROUTE, **harbor, task_id=child_id)
            self.assertEqual([(item["name"], item["markdown"]) for item in result["artifacts"]],
                             [("brief.md", "# Brief\n" + idea)])
            self.assertEqual((calls[3][2], calls[3][4]), (child_id, text))
            self.assertEqual(calls[2][4], text)
            history = self.post(instance, HISTORY_ROUTE, **harbor)
            self.assertNotIn(sentinel, str(history))
            self.assertEqual([turn["kind"] for turn in history["turns"]], ["chat", "design"])
            self.assertNotIn(foreign_sentinel, str(history))

            owner = {field: first["task"][field] for field in _OWNER}
            self.post(instance, RESUME_ROUTE, **harbor, **owner, operation_id="continued", prompt="Continue the idea.")
            followup = self.finished(instance, harbor, "continued")
            self.assertEqual(followup["task"]["session_id"], first["task"]["session_id"])
            self.assertEqual(followup["thread_id"], first["thread_id"])
            self.send(instance, harbor, "denied", "Request an excluded workflow.", first["thread_id"],
                      previous_operation="continued", kind="design")
            denied = self.finished(instance, harbor, "denied")
            self.assertEqual(denied["task"]["diagnostic"], "main_proposal_denied")
            self.assertIsNone(denied["delegation"])

            catalog = instance.request("GET", CATALOG_ROUTE)
            self.assertEqual(len(catalog["entries"]), 7)
            txt = self.post(instance, INTAKE_ROUTE, **harbor, operation_id="txt", kind="txt",
                            filename="source.txt", content_base64="b3JpZ2luYWwgdGV4dA==", base_revision=0)
            self.assertEqual(txt["source"]["text"], "original text")
            project = self.post(instance, OPEN_ROUTE, name="Harbor")["project"]
            self.assertEqual(project["revision"], 1)
            self.assertEqual([source["kind"] for source in project["sources"]], ["txt"])
            self.assertEqual(len(self.post(instance, HISTORY_ROUTE, **harbor)["turns"]), 4)

    def test_native_chat_does_not_wait_for_a_separate_skill_task(self):
        design_running, release = Event(), Event()

        def adapter(work, _directory):
            native = work.task["session_id"] or "native-" + work.task["task_id"]
            work.transition("session_ready", session_id=native)
            work.before_send(running=True)
            if work.design_flow is not None:
                design_running.set()
                if not release.wait(10):
                    raise NativeOutcome("paused", "fixture_timed_out")
                raise NativeOutcome("paused", "fixture_paused")
            return {"text": "Chat reply: " + work.prompt}

        with self.service(adapter) as instance:
            project = self.project(instance, "Harbor")
            self.send(instance, project, "initial", "First chat.")
            initial = self.finished(instance, project, "initial")
            thread = initial["thread_id"]
            design = self.send(instance, project, "design", "Design something.", thread,
                               previous_operation="initial", kind="design")
            try:
                self.assertTrue(design_running.wait(5))
                self.send(instance, project, "ordinary", "continue design", thread, previous_operation="design")
                verified = self.finished(instance, project, "ordinary")
                self.assertEqual(verified["kind"], "chat")
                self.assertEqual(verified["reply"], "Chat reply: continue design")
                self.assertEqual(verified["task"]["session_id"], initial["task"]["session_id"])
                self.assertEqual(verified["task"]["task_id"], initial["task"]["task_id"])
                skill = self.post(instance, HISTORY_ROUTE, **project, operation_id="design")["turn"]
                self.assertEqual(skill["task"]["task_id"], design["task"]["task_id"])
                self.assertEqual(skill["task"]["status"], "running")
                history = self.post(instance, HISTORY_ROUTE, **project, thread_id=thread)
                self.assertEqual([(item["operation_id"], item["kind"]) for item in history["skills"]],
                                 [("design", "design")])
                next_page = self.post(instance, HISTORY_ROUTE, **project, thread_id=thread,
                                      skills_before=history["skills"][0]["sequence"])
                self.assertEqual(next_page["skills"], [])
                self.assertEqual(next_page["turns"], [])
            finally:
                release.set()

    def test_main_chat_reads_one_requested_child_and_can_forward_it_to_design(self):
        prompts = {}
        source = "Fixture guidance from the harbor child."

        def adapter(work, _directory):
            work.transition("session_ready", session_id=work.task["session_id"] or "native-" + work.task["task_id"])
            work.before_send(running=True)
            if work.design_flow is not None:
                prompts[work.task["operation_id"]] = work.design_flow.creator_context
                return {"text": json.dumps({"project_id": work.store.project_id, "base_revision": work.task["base_revision"],
                                            "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": ""})}
            if work.workflow is not None:
                prompts[work.prompt] = work.design_context
                artifact = source if work.prompt == "Harbor geometry" else "Independent design result."
                return {"text": json.dumps({"state": "completed", "step": "SKILL.md", "question": "", "choices": [],
                                            "records": [], "artifacts": [{"name": "brief.md", "markdown": "# Brief\n" + artifact}]})}
            context = json.loads(work.model_prompt.rsplit("\n", 1)[1])
            prompts[work.task["operation_id"]] = context
            return {"text": "Reply with scoped evidence."}

        with self.service(adapter) as instance:
            project = self.project(instance, "Harbor")
            self.send(instance, project, "main", "The project features tides.", main=True)
            thread = self.finished(instance, project, "main")["thread_id"]
            self.send(instance, project, "child", "Harbor geometry", thread, previous_operation="main", kind="design", main=True)
            child = self.finished(instance, project, "child")["delegation"]["child_task_id"]
            deadline = monotonic() + 5
            while self.post(instance, EVENTS_ROUTE, **project, task_id=child, cursor=0)["task"]["status"] != "completed":
                self.assertLess(monotonic(), deadline)
                sleep(.05)
            self.send(instance, project, "normal", "How are you?", thread, previous_operation="child", main=True)
            normal = self.finished(instance, project, "normal")
            self.assertNotIn("skill_reference", normal)
            self.assertNotIn("requested_child_context", prompts["normal"])
            self.assertNotIn(source, json.dumps(prompts["normal"]))

            self.send(instance, project, "ask", "What are the Harbor geometry findings?", thread,
                      previous_operation="normal", main=True)
            reply = self.finished(instance, project, "ask")
            self.assertEqual(reply["skill_reference"]["operation_id"], "child")
            reference = prompts["ask"]["requested_child_context"]
            self.assertEqual(reference["status"], "completed")
            self.assertIn(source, reference["artifacts"][0]["excerpt"])

            self.send(instance, project, "sibling", "Independent controls", thread,
                      previous_operation="ask", main=True, kind="design")
            self.assertEqual(self.finished(instance, project, "sibling")["task"]["status"], "completed")
            self.assertNotIn("Harbor geometry", json.dumps(prompts["sibling"]))
            self.assertNotIn(source, json.dumps(prompts["sibling"]))

            with self.assertRaisesRegex(ProjectError, "does not belong"):
                self.send(instance, project, "wrong", "Summarize this.", thread, main=True,
                          previous_operation="sibling", skill_reference="other-thread")
            sent = self.send(instance, project, "forward", "Build an alternate brief.", thread, main=True, kind="design",
                             previous_operation="sibling", skill_reference="child")
            forwarded = self.finished(instance, project, "forward")
            self.assertEqual(sent["skill_reference"], reply["skill_reference"])
            self.assertEqual(forwarded["skill_reference"]["operation_id"], "child")
            self.assertIn(source, json.dumps(prompts["forward"]["creator_selected_child_context"]))
            same = self.send(instance, project, "forward", "Build an alternate brief.", thread, main=True, kind="design",
                             previous_operation="sibling", skill_reference="child")
            self.assertEqual(same["task"]["task_id"], sent["task"]["task_id"])
            with self.assertRaisesRegex(ProjectError, "already belongs"):
                self.send(instance, project, "forward", "Build an alternate brief.", thread, main=True, kind="design",
                          previous_operation="sibling", skill_reference="sibling")

    def test_legacy_and_current_chat_receipts_cannot_be_reused_by_generic_run(self):
        def adapter(work, _directory):
            work.transition("session_ready", session_id="native-" + work.task["task_id"])
            work.before_send(running=True)
            raise NativeOutcome("unavailable", "controlled_test")

        message = "Same original task text."
        with self.service(adapter) as instance:
            harbor = self.project(instance, "Harbor")
            task = self.send(instance, harbor, "chat", message)
            saved = self.finished(instance, harbor, "chat")
            self.assertEqual(saved["task"]["task_id"], task["task"]["task_id"])
            for old_fingerprint in (False, True):
                if old_fingerprint:
                    database = self.root / "gdd-projects" / "Harbor" / DATABASE
                    with closing(sqlite3.connect(database)) as connection, connection:
                        legacy = sha256(_json((0, None, message)).encode()).hexdigest()
                        connection.execute("UPDATE executor_attempt SET fingerprint=? WHERE operation_id='chat'", (legacy,))
                with self.assertRaises(ProjectError) as generic:
                    self.post(instance, RUN_ROUTE, **harbor, base_revision=0, operation_id="chat", prompt=message)
                self.assertEqual(generic.exception.code, "operation_conflict")
                self.assertEqual(self.send(instance, harbor, "chat", message)["task"]["role"], "project-chat")

            body = {**harbor, "base_revision": 0, "operation_id": "generic", "prompt": message}
            first = self.post(instance, RUN_ROUTE, **body)
            self.assertEqual(self.post(instance, RUN_ROUTE, **body)["task_id"], first["task_id"])
            with self.assertRaises(ProjectError) as chat:
                self.send(instance, harbor, "generic", message)
            self.assertEqual(chat.exception.code, "operation_conflict")

    def test_missing_history_replacement_keeps_original_turn_and_exact_native_roles(self):
        calls = []
        creator_context = "The brass tide clock protects a secret harbor route."
        prior_reply = "PRIOR_ASSISTANT_PRIVATE_REPLY"
        observed_memory = []

        def adapter(work, _directory):
            operation = work.task["operation_id"]
            calls.append((operation, work.task["session_id"], work.prompt))
            if operation == "lost":
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if operation == "replace":
                observed_memory.append(work.model_prompt)
            native = work.task["session_id"] or ("original-native" if operation == "initial" else "new-native")
            work.transition("session_ready", session_id=native)
            work.before_send(running=True)
            if operation == "uncertain":
                raise NativeOutcome("paused", "outcome_unknown")
            return {"text": prior_reply if operation == "initial" else "Reply from " + native}

        with self.service(adapter) as instance:
            harbor = self.project(instance, "Harbor")
            clock = self.project(instance, "Clock")
            self.send(instance, harbor, "initial", creator_context)
            first = self.finished(instance, harbor, "initial")
            self.send(instance, harbor, "lost", "Carry on with that idea.", first["thread_id"], previous_operation="initial")
            gap = self.finished(instance, harbor, "lost")
            task = gap["task"]
            self.assertEqual(task["status"], "missing_session")
            self.assertEqual(task["run"]["dispatch_state"], "not_sent")
            self.assertEqual(task["history_gap"]["original_session_id"], "original-native")
            request = {"task_id": task["task_id"], "operation_id": "lost", "session_id": "original-native",
                       "replacement_id": "replace"}
            with self.assertRaises(ProjectError) as foreign:
                self.post(instance, REPLACE_ROUTE, **clock, **request)
            self.assertEqual(foreign.exception.code, "unknown_task")
            with self.assertRaises(ProjectError) as mismatch:
                self.post(instance, REPLACE_ROUTE, **harbor, **{**request, "session_id": "foreign-native"})
            self.assertEqual(mismatch.exception.code, "session_mismatch")

            queued = self.post(instance, REPLACE_ROUTE, **harbor, **request)
            self.assertNotEqual(task["task_id"], queued["task_id"])
            replacement = self.finished(instance, harbor, "lost")
            self.assertEqual(replacement["task"]["status"], "completed")
            self.assertEqual(replacement["task"]["session_id"], "new-native")
            self.assertEqual(replacement["original_task"]["session_id"], "original-native")
            self.assertEqual(replacement["text"], gap["text"])
            self.assertEqual(replacement["reply"], "Reply from new-native")
            self.assertEqual(replacement["source_id"], gap["source_id"])
            self.assertEqual(self.post(instance, REPLACE_ROUTE, **harbor, **request)["task_id"], queued["task_id"])
            with self.assertRaises(ProjectError) as duplicate:
                self.post(instance, REPLACE_ROUTE, **harbor, **{**request, "replacement_id": "another"})
            self.assertEqual(duplicate.exception.code, "operation_conflict")
            self.assertEqual([call for call in calls if call[0] == "replace"], [("replace", None, gap["text"])])
            self.assertIn(creator_context, observed_memory[0])
            self.assertNotIn(prior_reply, observed_memory[0])
            self.assertEqual(self.post(instance, HISTORY_ROUTE, **harbor)["turns"], [first, replacement])

            owner = {key: replacement["task"][key] for key in _OWNER}
            self.post(instance, RESUME_ROUTE, **harbor, **owner, operation_id="continued", prompt="Continue.")
            continued = self.finished(instance, harbor, "continued")
            self.assertEqual(continued["thread_id"], first["thread_id"])
            self.assertEqual(continued["task"]["session_id"], "new-native")
            self.assertEqual(calls[-1][:2], ("continued", "new-native"))

            self.send(instance, clock, "uncertain", "Keep the original unknown request.")
            unknown = self.finished(instance, clock, "uncertain")["task"]
            with self.assertRaises(ProjectError) as paused:
                self.post(instance, REPLACE_ROUTE, **clock, task_id=unknown["task_id"], operation_id="uncertain",
                          session_id=unknown["session_id"], replacement_id="unverified")
            self.assertEqual(paused.exception.code, "session_replacement_denied")
            self.assertNotIn("unverified", [call[0] for call in calls])

    def test_unknown_outcome_stays_on_original_operation(self):
        calls = []

        def adapter(work, _directory):
            calls.append(work.task["operation_id"])
            work.transition("session_ready", session_id="native-once")
            work.before_send(running=True)
            raise NativeOutcome("paused", "outcome_unknown")

        with self.service(adapter) as instance:
            scope = self.project(instance, "Harbor")
            self.send(instance, scope, "timed-out", "Design a sailing route.")
            saved = self.finished(instance, scope, "timed-out")
            self.assertEqual(saved["task"]["diagnostic"], "outcome_unknown")
            self.assertEqual(self.send(instance, scope, "timed-out", saved["text"]), saved)
            with self.assertRaises(ProjectError) as pending:
                self.send(instance, scope, "another", "Continue.", saved["thread_id"], previous_operation="timed-out")
            self.assertEqual(pending.exception.code, "task_pending")
            self.assertEqual(calls, ["timed-out"])
