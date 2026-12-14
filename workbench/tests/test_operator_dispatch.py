"""Exercise admission order across HTTP, retrieval and native workers. ADR-0035."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench import operation_rounds, opencode_research, project_chat
from workbench.execution import RUN_ROUTE
from workbench.instance import PROJECTS_ROUTE
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests import test_project_chat as fixtures


class DispatchTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    project = fixtures.ProjectChatTests.project

    def release(self, instance):
        instance.request("POST", operation_rounds.END, {"action": "end"})
        self.assertEqual(instance.request("GET", operation_rounds.STATUS)["role"], "operator")

    def test_write_body_arrives_after_release(self):
        from workbench import operation_access
        ready, go = Event(), Event()
        original = operation_access.before_command

        def wait(handler):
            if handler.path == PROJECTS_ROUTE:
                ready.set()
                self.assertTrue(go.wait(5))
            original(handler)

        with self.service(None) as instance, ThreadPoolExecutor(1) as pool, patch.object(
                operation_access, "before_command", wait):
            future = pool.submit(instance.request, "POST", PROJECTS_ROUTE, {"name": "Old"})
            self.assertTrue(ready.wait(5))
            self.release(instance)
            go.set()
            with self.assertRaises(ProjectError) as raised:
                future.result(timeout=5)
            self.assertEqual(raised.exception.code, "round_ended")
            self.assertEqual(instance.request("GET", PROJECTS_ROUTE)["projects"], [])

    def test_prior_round_workers_pause_before_dispatch_and_keep_sent_receipts(self):
        ready, go = Event(), Event()
        dispatched = []

        def adapter(work, directory):
            work.transition("session_ready", session_id="session-" + work.task["task_id"])
            if work.prompt == "sent":
                work.before_send(running=True)
                dispatched.append(work.prompt)
                ready.set()
            self.assertTrue(go.wait(5))
            if work.prompt != "sent":
                work.before_send(running=True)
                dispatched.append(work.prompt)
            return {"text": "Published answer"}

        with self.service(adapter) as instance:
            projects = []
            for prompt in ("sent", "waiting", "queued"):
                scope = self.project(instance, prompt)
                projects.append(scope)
                instance.request("POST", project_chat.SEND_ROUTE, dict(
                    **scope, operation_id=uuid4().hex, base_revision=0, thread_id=None, main=True, text=prompt))
            self.assertTrue(ready.wait(5))
            self.release(instance)
            go.set()
            from time import monotonic, sleep
            until = monotonic() + 5
            while monotonic() < until:
                turns = [instance.request("POST", project_chat.HISTORY_ROUTE, scope)["turns"][0]
                         for scope in projects]
                if all(turn["task"]["status"] in {"completed", "paused"} for turn in turns):
                    break
                sleep(0.03)
            self.assertEqual(dispatched, ["sent"])
            self.assertEqual(turns[0]["reply"], "Published answer")
            for turn in turns[1:]:
                self.assertEqual(turn["task"]["diagnostic"], "dispatch_not_sent")
                self.assertEqual(turn["task"]["run"]["dispatch_state"], "not_sent")

    def test_retrieval_rechecks_permission_between_provider_and_search(self):
        calls = []
        workflow = SimpleNamespace(initial_prompt="Tide clock", steps=["step-02-domain-analysis.md"])
        ready = Event()

        def adapter(work, directory):
            def request(method, *args, **kwargs):
                calls.append(method)
                self.release(instance)
                return [{"id": "tinyfish"}]

            try:
                opencode_research.collect_public_sources(SimpleNamespace(request=request), workflow, Event(), OSError,
                                                         before_search=work.before_send)
            except NativeOutcome as failure:
                if failure.diagnostic == "dispatch_not_sent":
                    ready.set()
                raise

        with self.service(adapter) as instance:
            scope = self.project(instance, "Research")
            instance.request("POST", RUN_ROUTE, dict(**scope, operation_id="search", base_revision=0,
                                                    prompt="Design a tide clock."))
            self.assertTrue(ready.wait(5))
            self.assertEqual(calls, ["GET"])
