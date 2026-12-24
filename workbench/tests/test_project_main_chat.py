"""The project main thread and in-chat research reuse durable task ownership (AD-1, AD-3, AD-4)."""

from base64 import b64encode
from contextlib import closing
from http.client import HTTPConnection
import json
from time import monotonic, sleep
import unittest

from workbench.execution import RESUME_ROUTE
from workbench.execution_intent import _OWNER
from workbench.gds_research import RESEARCH_ID, RESEARCH_UNAVAILABLE
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.project_chat import HISTORY_ROUTE
from workbench.tests import test_project_chat as fixtures


class ProjectMainConversationTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    project = fixtures.ProjectChatTests.project
    send = fixtures.ProjectChatTests.send
    finished = fixtures.ProjectChatTests.finished

    def test_child_discussion_keeps_its_native_session_and_txt_out_of_the_project_thread(self):
        prompts = []

        def adapter(work, directory):
            work.transition("session_ready", session_id=work.task["session_id"] or "native-" + work.task["task_id"])
            work.before_send(running=True)
            if work.workflow:
                return {"text": json.dumps({
                    "state": "awaiting_answer", "step": work.workflow.steps[0], "question": "Confirm the scope?",
                    "proposed_topic": work.workflow.initial_prompt, "choices": ["C"],
                    "stage_output": "## Game Domain Research Scope Confirmation\nFixture scope.",
                    "artifacts": [], "records": [], "citations": [],
                })}
            prompts.append(json.loads(work.model_prompt.rsplit("\n", 1)[1]))
            return {"text": "Saved discussion response."}

        with self.service(adapter) as instance:
            project = self.project(instance, "Harbor")
            self.post(instance, "/api/projects/options", **project, scope="research", action="start",
                      operation_id="explicit-research", generation=0)
            self.send(instance, project, "research", "Public tide clocks", kind="research", main=True)
            skill = self.finished(instance, project, "research")
            thread, owner = skill["thread_id"], skill["task"]["task_id"]
            file = {"filename": "notes.txt", "content_base64": b64encode(b"Confidential fixture").decode()}
            with self.assertRaises(ProjectError):
                self.send(instance, project, "wrong-file", "", thread, child_task_id=owner,
                          attachment={**file, "filename": "notes.pdf"})
            with self.assertRaises(ProjectError):
                self.send(instance, project, "wrong-owner", "Hello", "a" * 32, child_task_id=owner)
            self.send(instance, project, "discussion", "", thread, child_task_id=owner, attachment=file)
            first = self.finished(instance, project, "discussion")
            self.assertEqual(first["task"]["status"], "completed")
            self.assertNotEqual(first["task"]["task_id"], owner)
            self.assertEqual(prompts[0]["creator_attachment"]["text"], "Confidential fixture")
            self.assertIn("Fixture scope", prompts[0]["workflow"]["draft_excerpt"])
            self.send(instance, project, "discussion", "", thread, child_task_id=owner, attachment=file)
            self.send(instance, project, "follow-up", "Explain this.", thread, child_task_id=owner,
                      previous_operation="discussion")
            follow = self.finished(instance, project, "follow-up")
            self.assertEqual(follow["task"]["session_id"], first["task"]["session_id"])
            self.assertEqual(len(prompts), 2)
            self.send(instance, project, "ordinary", "A separate thought.", thread, main=True, previous_operation="research")
            self.finished(instance, project, "ordinary")
            self.assertNotIn("Confidential fixture", str(prompts[-1]))
            self.assertNotIn("requested_child_context", prompts[-1])
            self.send(instance, project, "read", "读取子会话「Public tide clocks」", thread, main=True, previous_operation="ordinary")
            ref = self.finished(instance, project, "read")["skill_reference"]
            self.assertEqual(ref["point"], skill["activity"]["gds"]["checkpoint"]["id"])
            context = prompts[-1]["requested_child_context"]
            self.assertIn("Fixture scope", context["draft"])
            self.assertTrue(context["can_propose"])
            self.assertEqual(context["recent_discussion"][-1]["reply"], "Saved discussion response.")
            self.assertNotIn("Confidential fixture", str(context))
        with self.service(adapter) as instance:
            history = self.post(instance, HISTORY_ROUTE, **project)
            self.assertEqual(len(history["threads"]), 1)
            self.assertEqual([row["operation_id"] for row in history["turns"]], ["research", "ordinary", "read"])
            saved = history["turns"][0]
            self.assertEqual(saved["activity"]["status"], "awaiting_answer")
            self.assertEqual([row["operation_id"] for row in saved["discussion"]], ["discussion", "follow-up"])
            self.assertEqual(saved["discussion"][0]["attachment"]["filename"], "notes.txt")

    def test_old_threads_remain_and_first_thread_stays_main_after_service_reopen(self):
        def adapter(work, _directory):
            work.transition("session_ready", session_id="fixture-" + work.task["task_id"])
            work.before_send(running=True)
            return {"text": "Reply from the isolated test adapter."}

        with self.service(adapter) as instance:
            harbor = self.project(instance, "Harbor")
            first = self.send(instance, harbor, "original", "First conversation.")
            self.finished(instance, harbor, "original")
            self.assertEqual(self.send(instance, harbor, "original", "First conversation.", main=True)["thread_id"],
                             first["thread_id"])
            second = self.send(instance, harbor, "archive", "Another conversation.")
            self.finished(instance, harbor, "archive")
            with self.assertRaises(ProjectError) as stale:
                self.send(instance, harbor, "wrong", "Stale empty default.", main=True)
            self.assertEqual(stale.exception.code, "session_mismatch")
            # ADR-0055. Each selected conversation can now send as main. Only its own turn can resume.
            with self.assertRaises(ProjectError) as foreign:
                self.send(instance, self.project(instance, "Other"), "wrong", "Different project.",
                          second["thread_id"], previous_operation="archive", main=True)
            self.assertEqual(foreign.exception.code, "unknown_chat_thread")
            with self.assertRaises(ProjectError) as mixed:
                self.send(instance, harbor, "mixed", "Different thread.", second["thread_id"],
                          previous_operation="original", main=True)
            self.assertEqual(mixed.exception.code, "session_mismatch")
            continued = self.send(instance, harbor, "resume", "Continue here.", second["thread_id"],
                                  previous_operation="archive", main=True)
            self.assertEqual(continued["task"]["task_id"], second["task"]["task_id"])
            self.assertEqual(self.finished(instance, harbor, "resume")["task"]["status"], "completed")
            replay = self.send(instance, harbor, "archive", "Another conversation.", main=True)
            self.assertEqual(replay["thread_id"], second["thread_id"])
            with self.assertRaises(ProjectError) as reused:
                self.send(instance, harbor, "archive", "Different content.", main=True)
            self.assertEqual(reused.exception.code, "operation_conflict")
        with self.service(adapter) as instance:
            active = self.post(instance, HISTORY_ROUTE, **harbor)
            self.assertEqual(active["main_thread_id"], first["thread_id"])
            self.assertEqual(active["thread_id"], active["main_thread_id"])
            self.assertEqual([turn["operation_id"] for turn in active["turns"]], ["original"])
            self.assertEqual({row["thread_id"] for row in active["threads"]}, {first["thread_id"], second["thread_id"]})
            archive = self.post(instance, HISTORY_ROUTE, **harbor, thread_id=second["thread_id"])
            self.assertEqual([turn["operation_id"] for turn in archive["turns"]], ["archive", "resume"])

    def test_fresh_http_service_delivers_the_chat_scripts_linked_by_the_workbench(self):
        with self.service(None) as instance, closing(HTTPConnection("127.0.0.1", instance.port, timeout=5)) as http:
            http.request("GET", "/")
            response = http.getresponse()
            self.assertEqual(response.status, 200)
            html = response.read()
            for path, binding in (
                ("/project-chat-guide.js", b"bindProjectChatGuide"),
                ("/project-chat-composer.js", b"bindProjectChatComposer"),
            ):
                self.assertIn(f'src="{path}"'.encode(), html)
                http.request("GET", path)
                response = http.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn("javascript", response.getheader("Content-Type"))
                self.assertIn(binding, response.read())

    def test_research_renders_initial_and_resumed_receipts_in_original_thread(self):
        advice = "Narrow the scope to tabletop puzzle conventions."

        def adapter(work, _directory):
            self.assertEqual(work.workflow.workflow.id, RESEARCH_ID)
            work.transition("session_ready", session_id=work.task["session_id"] or "fixture-research")
            work.before_send(running=True)
            if work.prompt == "continue":
                self.assertEqual(work.workflow.steps[0], "domain-steps/step-02-domain-analysis.md")
                self.assertEqual(work.workflow.saved_checkpoint["confirmed_topic"], "Tabletop puzzle conventions")
                raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)
            text = "Test scope."
            if work.prompt == advice:
                self.assertEqual(work.workflow.steps[0], "domain-steps/step-01-init.md")
                self.assertFalse(work.workflow.research_search)
                work.workflow.files.update({work.workflow.steps[0]: b"fixture", "research.template.md": b"fixture"})
                self.assertIn(advice, work.model_prompt)
                self.assertIn("draft_under_revision", work.model_prompt)
                self.assertNotIn("completed", work.output_schema["properties"]["state"]["enum"])
                text = "Revised tabletop scope."
            end = {"state": "awaiting_answer", "step": work.workflow.steps[0], "question": "Confirm the scope?",
                   "proposed_topic": "Tabletop puzzle conventions" if work.prompt == advice else work.workflow.initial_prompt,
                   "choices": ["C"], "stage_output": "## Game Domain Research Scope Confirmation\n" + text,
                   "artifacts": [], "records": [], "citations": []}
            return {"text": json.dumps(end)}

        with self.service(adapter) as instance:
            harbor = self.project(instance, "Harbor")
            with self.assertRaises(ProjectError) as unavailable:
                self.send(instance, harbor, "before-choice", "Public puzzle conventions", kind="research", main=True)
            self.assertEqual(unavailable.exception.code, "research_skipped")
            self.post(instance, "/api/projects/options", **harbor, scope="research", action="start",
                      operation_id="explicit-research", generation=0)
            for index, command in enumerate(("C", " continue ", "继续")):
                with self.assertRaises(ProjectError) as missing:
                    self.send(instance, harbor, f"unbound-{index}", command, kind="research", main=True)
                self.assertEqual(missing.exception.code, "research_topic_required")
            start = self.send(instance, harbor, "research-first", "Public puzzle conventions", kind="research", main=True)
            waiting = self.finished(instance, harbor, "research-first")["activity"]
            self.assertEqual(waiting["status"], "awaiting_answer")
            self.assertEqual(waiting["gds"]["workflow_id"], RESEARCH_ID)
            self.assertEqual(waiting["gds"]["checkpoint"]["choices"], ["C"])
            history = self.post(instance, HISTORY_ROUTE, **harbor)
            self.assertEqual(history["main_thread_id"], start["thread_id"])
            self.assertIsNone(history["native_task"])
            self.assertEqual(history["research"], {"choice": "enabled", "generation": 1})
            owner = {key: waiting[key] for key in _OWNER}
            first_checkpoint = waiting["gds"]["checkpoint"]["id"]
            self.post(instance, RESUME_ROUTE, **harbor, **owner, operation_id="research-revise", prompt=advice,
                      checkpoint_id=first_checkpoint)
            deadline = monotonic() + 5
            while monotonic() < deadline:
                revised, = self.post(instance, HISTORY_ROUTE, **harbor)["turns"]
                activity = revised["activity"]
                if activity["operation_id"] == "research-revise" and activity["status"] == "awaiting_answer":
                    break
                sleep(0.05)
            self.assertIn("Revised tabletop scope.", activity["gds"]["stage_draft"])
            original = waiting["gds"]["stage_draft"] + "\n\n" + waiting["gds"]["checkpoint"]["question"]
            self.assertEqual(activity["replies"], [{"operation_id": "research-revise", "text": advice,
                                                    "prior_response": original}])
            self.assertNotIn(advice, str(activity["main_answers"]))
            with self.assertRaises(ProjectError) as stale:
                self.post(instance, RESUME_ROUTE, **harbor, **owner, operation_id="old-checkpoint", prompt="c",
                          checkpoint_id=first_checkpoint)
            self.assertEqual(stale.exception.code, "gds_checkpoint_mismatch")
            self.post(instance, RESUME_ROUTE, **harbor, **owner, operation_id="research-next", prompt="continue",
                      checkpoint_id=activity["gds"]["checkpoint"]["id"])
            deadline = monotonic() + 5
            while monotonic() < deadline:
                returned, = self.post(instance, HISTORY_ROUTE, **harbor)["turns"]
                if returned["activity"]["status"] == "retryable":
                    break
                sleep(0.05)
            self.assertEqual(returned["operation_id"], "research-first")
            self.assertEqual(returned["activity"]["task_id"], waiting["task_id"])
            self.assertEqual(returned["activity"]["operation_id"], "research-next")
            self.assertEqual(returned["activity"]["session_id"], waiting["session_id"])
            self.assertEqual(returned["activity"]["diagnostic"], RESEARCH_UNAVAILABLE)
            self.assertEqual([reply["text"] for reply in returned["activity"]["replies"]], [advice, "continue"])
