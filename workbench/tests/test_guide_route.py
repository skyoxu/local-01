"""AD-9, ADR-0035. A saved view transition owns one offer and an explicit discussion slot."""

import unittest

from workbench import conversation_state, project_chat
from workbench.instance import PROJECTS_ROUTE, project_root_for
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.service import WorkspaceHandler
from workbench.tests import test_project_chat as fixtures
from workbench.tests.test_conversation_state import draft, view


class GuideRouteTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    send = fixtures.ProjectChatTests.send
    finished = fixtures.ProjectChatTests.finished

    def test_decision_and_discussion(self):
        calls = []

        def adapter(work, _):
            calls.append(work.task["role"])
            work.transition("session_ready", session_id="native-" + work.task["task_id"])
            work.before_send(running=True)
            return {"text": "Discussion only"}

        with self.service(adapter) as instance:
            project = self.post(instance, PROJECTS_ROUTE, name="Harbor", start_research=True)["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            history = lambda: self.post(instance, project_chat.HISTORY_ROUTE, **scope)
            self.assertFalse(history()["research_suggested"])
            self.assertFalse(history()["research_suggested"])
            address = dict(**scope, thread_id="", root_id=WorkspaceHandler._root_binding(ProjectIndex(project_root_for(self.root))))
            active = view(mode="design", drafts=[draft("keep"), draft("Discuss combat", slot="design")])
            self.post(instance, conversation_state.ROUTE, **address, remember=True)
            self.post(instance, conversation_state.ROUTE, **address, revision=0, view=active)
            self.assertTrue(history()["research_suggested"])
            self.assertEqual(calls, [])
            turn = self.send(instance, scope, "talk", "Discuss combat", main=True,
                             view_guard=dict(thread_id="", revision=1, discussion_slot="design"))
            self.assertEqual(self.finished(instance, scope, "talk")["task"]["status"], "completed")
            address["thread_id"] = turn["thread_id"]
            saved = self.post(instance, conversation_state.ROUTE, **address)["view"]
            self.assertEqual(saved["drafts"], [draft("keep")])
            self.assertEqual(saved["mode"], "design")
            self.assertTrue(history()["research_suggested"])
            self.assertEqual(calls, ["project-chat"])

    def test_guarded_ambiguous_design_never_dispatches(self):
        calls = []
        with self.service(lambda *_: calls.append(True)) as api:
            project = self.post(api, PROJECTS_ROUTE, name="Harbor", skip_research=True)["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            address = dict(**scope, thread_id="", root_id=WorkspaceHandler._root_binding(ProjectIndex(project_root_for(self.root))))
            for rev, goal in enumerate(("创建", "Generate", "简报和头脑风暴哪个合适", "帮我设计",
                                        "先不要生成简报，只讨论核心循环", "先不写简报", "只讨论简报结构",
                                        "Don't generate the brief, just discuss the loop")):
                draft_view = view(mode="design", drafts=[draft(goal, slot="design")])
                self.post(api, conversation_state.ROUTE, **address, revision=rev, view=draft_view)
                extra = dict(attachment={"filename": "notes.txt", "content_base64": "dHh0"}) if goal == "帮我设计" else {}
                with self.assertRaises(ProjectError) as error:
                    self.send(api, scope, "ambiguous", goal, kind="design", main=True, **extra,
                              view_guard=dict(thread_id="", revision=rev + 1))
                self.assertEqual(error.exception.code, "design_target_required")
                self.assertEqual(self.post(api, conversation_state.ROUTE, **address)["view"], draft_view)
            self.assertEqual(self.post(api, project_chat.HISTORY_ROUTE, **scope)["turns"], [])
            self.assertEqual(calls, [])
