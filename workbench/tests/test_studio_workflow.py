"""Studio progress is scoped to verified material (AD-6/8/10, ADR-0031/35)."""

import json
from threading import Event
import unittest

from types import SimpleNamespace
from unittest.mock import Mock, patch

from workbench import artifact_revisions, guide_inputs, project_chat
from workbench.paths import ProjectError
from workbench.execution import EVENTS_ROUTE
from workbench.tests import test_project_chat as fixtures
from workbench.tests.test_artifact_catalog import CatalogFixture
from workbench.tests.test_guided_design import DRAFT


class StudioWorkflowTests(CatalogFixture):
    def test_same_revision_has_independent_visual_and_brief_evidence(self):
        self.start(ready=True)
        self.release("brief")
        self.release("draft", "gds-gdd")
        root, = [row for row in self.items() if row["native_name"] == "gdd.md"]
        original = {key: root[key] for key in ("version_id", "sha256", "filename")}
        initial, = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["drafts"]
        self.assertEqual(initial["version_id"], root["version_id"])
        self.assertFalse(initial["direction_ready"])
        updated = self.request(artifact_revisions.ROUTE, **original, operation_id="add-direction",
                               markdown=DRAFT + "\nVisual: Red icons.\nInteraction: Tap to turn.")["artifact"]
        before = list(self.calls)
        drafts = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["drafts"]
        self.assertEqual({row["version_id"]: row["direction_ready"] for row in drafts},
                         {updated["version_id"]: True})
        self.assertNotEqual(initial["source_id"], drafts[0]["source_id"])
        self.assertTrue(all(row["brief_verified"] and row["ready"] for row in drafts))
        self.assertTrue(all(row["stage_status"] == "ready" and not row["missing_fields"] for row in drafts))
        self.assertFalse(any(row["narrative_ready"] for row in drafts))
        current = {key: updated[key] for key in original}
        self.request(artifact_revisions.ROUTE, **current, operation_id="partial",
                     markdown="### 核心玩法循环（Core Gameplay Loop）\n旋转、观察、重试。")
        latest = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["drafts"]
        pending, = [row for row in latest if row["stage_status"] == "needs_content"]
        self.assertFalse(pending["ready"])
        self.assertFalse(pending["direction_ready"])
        self.assertEqual(pending["missing_fields"], ["experience", "mechanics"])
        self.assertEqual(self.calls, before)


class DelegationTests(unittest.TestCase):
    def test_parallel_or_legacy_ux_request_ignores_only_display_fields(self):
        draft = dict(source_id="selected", version_id="v1", filename="gdd.md", sha256="hash",
                     brief_verified=True, ready=True)
        current = dict(draft, narrative_ready=True, direction_ready=True)
        request = SimpleNamespace(id="gds-ux", source_id="selected")
        guide = dict(target=request.id)
        with patch("workbench.project_chat_context.read", return_value={"guide": guide}), \
                patch.object(guide_inputs, "choices", return_value={"drafts": [current]}):
            for saved in (draft, dict(draft, narrative_ready=False, direction_ready=False)):
                guide["draft"] = saved
                self.assertIsNone(guide_inputs.delegated_brief(Mock(), ("w", "p"), "pending", request))
            for key in draft:
                with self.subTest(key=key), self.assertRaises(ProjectError):
                    guide["draft"] = {**draft, key: False if draft[key] is True else "other"}
                    guide_inputs.delegated_brief(Mock(), ("w", "p"), "pending", request)


class StudioChildTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    project = fixtures.ProjectChatTests.project
    send = fixtures.ProjectChatTests.send
    finished = fixtures.ProjectChatTests.finished

    def test_bound_and_external_history_return_only_owning_preview_and_no_raw_payload(self):
        started, finish = Event(), Event()

        def adapter(work, _):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            if work.workflow:
                return {"text": json.dumps(dict(state="awaiting_answer", step=work.workflow.steps[0],
                        choices=["C"], question="Confirm scope?", artifacts=[], records=[], citations=[],
                        proposed_topic=work.workflow.initial_prompt,
                        stage_output="## Game Domain Research Scope Confirmation\nPublic sample."))}
            work.reply_delta("Part one")
            started.set()
            self.assertTrue(finish.wait(10))
            return {"text": "Final answer"}

        with self.service(adapter) as api:
            scope = self.project(api, "Harbor")
            self.post(api, "/api/projects/options", **scope, scope="research", action="start",
                      generation=0, operation_id="start")
            self.send(api, scope, "topic", "Puzzle games", kind="research", main=True)
            research = self.finished(api, scope, "topic")
            task = research["task"]["task_id"]
            self.send(api, scope, "ask", "Explain", research["thread_id"], child_task_id=task)
            try:
                self.assertTrue(started.wait(5))
                bound = self.post(api, project_chat.HISTORY_ROUTE, **scope, operation_id="topic")["turn"]
                external = self.post(api, EVENTS_ROUTE, **scope, task_id=task, cursor=0)
                self.assertEqual(external["discussion"], bound["discussion"])
                self.assertEqual(external["discussion"][0]["preview"], "Part one")
                self.assertIsNone(bound["preview"])
                self.assertNotIn("Part one", str(external["events"]))
                self.assertNotIn("Part one", str(self.post(api, EVENTS_ROUTE, **scope, cursor=0)))
            finally:
                finish.set()
            self.assertEqual(self.finished(api, scope, "ask")["reply"], "Final answer")
