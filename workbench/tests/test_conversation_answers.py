"""Bounded answer pages for a reopened GDS task. AD-8, ADR-0031 and ADR-0035."""

import unittest

from workbench import shared_tests
from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE
from workbench.execution_intent import _OWNER
from workbench.invited_tests import GatewayFixture
from workbench.paths import ProjectError
from workbench.tests.artifact_catalog_edge import until
from workbench.tests.operation_edge import seed_standalone
from workbench.tests.test_gds_execution import native_text
from workbench.tests import test_conversation_state as conversation


class AnswerHistoryTests(GatewayFixture, unittest.TestCase):
    prepare = shared_tests.SharedTests.prepare
    seed = conversation.ConversationStateTests.seed

    def test_thirteen_answers_exclude_bootstrap_and_discussions_and_never_dispatch_on_read(self):
        self.seed()
        task_id, _ = seed_standalone(self.desktop, self.scope, self.calls)
        scope = dict(**self.scope, task_id=task_id)

        def adapter(work, _):
            work.transition("session_ready", session_id=work.task["session_id"])
            work.before_send(running=True)
            self.calls.append(work.prompt)
            # ADR-0042. The fixture must follow the active group while the history grows.
            return native_text("awaiting_answer", work.workflow.steps[0], question="Another idea?")

        def read(**kwargs):
            return self.instance.request("POST", EVENTS_ROUTE, dict(scope, **kwargs))

        self.desktop.execution.adapters = {"opencode": adapter}
        answers = ["Facilitative", *(f"Concept {number}" for number in range(2, 14))]
        for i, prompt in enumerate(answers, 1):
            card = read(cursor=0)["task"]
            self.instance.request("POST", RESUME_ROUTE, dict(
                **self.scope, **{k: card[k] for k in _OWNER}, operation_id=f"answer-{i}", prompt=prompt,
                checkpoint_id=card["gds"]["checkpoint"]["id"]))
            until(lambda: not self.desktop.execution.running)
        self.assertEqual(self.calls[-13:], answers)
        before = list(self.calls)
        result = read(cursor=0)
        self.assertEqual([r["text"] for r in result["task"]["replies"]], answers[1:])
        anchor = result["task"]["replies_before"]
        self.assertEqual(anchor, "answer-2")
        self.assertEqual([r["text"] for r in result["discussion"]], ["Standalone discussion"])
        older = read(answers_before=anchor)
        self.assertEqual(older["task_id"], task_id)
        self.assertEqual(older["answers_before"], anchor)
        self.assertEqual(older["replies"], [dict(operation_id="answer-1", text=answers[0])])
        self.assertIsNone(older["replies_before"])
        self.assertEqual(older, read(answers_before=anchor))
        clock = self.desktop.project_index().open("Clock")["project"]
        for extra in [dict(answers_before="independent-start"), dict(answers_before="independent-message"),
                      dict(answers_before=anchor, task_id="f"*32), dict(answers_before=anchor, cursor=0),
                      dict(answers_before=anchor, name="Clock", project_id=clock["id"])]:
            with self.assertRaises(ProjectError) as denied:
                read(**extra)
            self.assertIn(denied.exception.code, ("invalid_cursor", "unknown_task", "invalid_request"))
        self.assertEqual(self.calls, before)

    def test_uncreated_main_is_recoverable_after_a_legacy_new_chat_created_the_first_thread(self):
        self.seed()
        target = dict(name="Clock", project_id=self.desktop.project_index().open("Clock")["project"]["id"])

        def state(thread, **kwargs):
            return conversation.ConversationStateTests.state(self, **target, thread_id=thread, **kwargs)

        original = conversation.draft("Retain this", slot="design")
        state("", revision=0, view=conversation.view(drafts=[original]))
        state(None, revision=0, view=conversation.view(drafts=[conversation.draft("Tide B")]))
        turn = self.instance.request("POST", conversation.project_chat.SEND_ROUTE, dict(
            **target, thread_id=None, base_revision=0, text="Tide B", operation_id="new-first",
            view_guard={"thread_id": None, "revision": 1}))["turn"]
        until(lambda: not self.desktop.execution.running)
        main = turn["thread_id"]
        self.assertEqual(state(main)["retained"], [original])
        current = conversation.view(drafts=[conversation.draft("Other tab")])
        state(main, revision=1, view=current)
        self.assertEqual(state(main)["retained"], [original])
        self.assertEqual(state(main)["view"], current)
        self.assertNotIn("retained", state(None))
        self.assertNotIn("retained", self.instance.request("POST", conversation.views.ROUTE, self.address))

    def test_research_registration_preserves_a_late_edit_only_at_its_verified_former_checkpoint(self):
        from collections import Counter
        from workbench.tests.resume_edge import adapter
        from workbench.instance import PROJECTS_ROUTE
        from workbench.project_chat import HISTORY_ROUTE, SEND_ROUTE
        from workbench.native import NativeOutcome
        from workbench.gds_research import RESEARCH_UNAVAILABLE

        self.seed()
        counts = Counter()
        self.desktop.execution.adapters = {"opencode": adapter(counts)}
        project = self.instance.request("POST", PROJECTS_ROUTE, dict(name="Coast", start_research=True))["project"]
        scope = dict(name="Coast", project_id=project["id"])
        thread = self.instance.request("POST", SEND_ROUTE, dict(**scope, main=True, kind="research",
            text="Harbor", thread_id=None, operation_id="research", base_revision=0))["turn"]["thread_id"]
        until(lambda: not self.desktop.execution.running)

        def state(**kwargs):
            return conversation.ConversationStateTests.state(self, **scope, thread_id=thread, **kwargs)

        def task():
            return self.instance.request("POST", HISTORY_ROUTE, dict(**scope, operation_id="research"))["turn"]["activity"]

        def unavailable(work, _):
            self.calls.append(work.task["operation_id"])
            raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)

        start = task()
        point = start["gds"]["checkpoint"]["id"]
        answer = conversation.draft("C", [], "child", "research", point)
        self.assertEqual(start["status"], "awaiting_answer")
        state(revision=0, view=conversation.view(selected="research", panel="child", drafts=[answer]))
        self.desktop.execution.adapters = {"opencode": unavailable}
        body = dict(**scope, **{k: start[k] for k in _OWNER}, operation_id="continue", prompt="C",
                    checkpoint_id=point, view_guard=dict(thread_id=thread, child="research", checkpoint=point, revision=1))
        receipt = self.instance.request("POST", RESUME_ROUTE, body)
        self.assertNotEqual(receipt["gds"]["checkpoint"]["id"], point)
        self.assertNotEqual(receipt["gds"]["checkpoint"]["step"], start["gds"]["checkpoint"]["step"])
        until(lambda: not self.desktop.execution.running)
        self.assertEqual(receipt["view_revision"], 2)
        self.assertEqual(state()["view"]["drafts"], [])
        old = dict(answer, text="Still typing")
        current = conversation.draft("Keep main")
        updated = conversation.view(right_open=False, selected="research", drafts=[current, old])
        for change, code in [(dict(revision=1, view=updated), "operation_conflict"),
                             (dict(revision=2, view=conversation.view(drafts=[dict(old, checkpoint="fake")])),
                              "gds_checkpoint_mismatch")]:
            with self.assertRaises(ProjectError) as error:
                state(**change)
            self.assertEqual(error.exception.code, code)
        stored = state(revision=2, view=updated)
        self.assertIn("step_changed", stored["issues"])
        self.assertEqual(state(), stored)
        self.assertEqual(state(revision=2, view=updated), stored)
        with self.assertRaises(ProjectError) as error:
            state(revision=3, view=conversation.view(drafts=[dict(old, text="Changed after recovery")]))
        self.assertEqual(error.exception.code, "gds_checkpoint_mismatch")
        with self.assertRaises(ProjectError) as error:
            self.instance.request("POST", RESUME_ROUTE, dict(body, operation_id="wrong", prompt=old["text"],
                                  view_guard=dict(body["view_guard"], revision=3)))
        self.assertEqual(error.exception.code, "session_mismatch")
        self.assertEqual(state(), stored)
        self.assertEqual(self.calls.count("continue"), 1)
