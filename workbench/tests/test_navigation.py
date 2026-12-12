"""Check navigation against actual scoped Windows chat records (ADR-0031, ADR-0035)."""

from unittest import TestCase

from workbench import navigation
from workbench.instance import OPEN_ROUTE, project_root_for
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.project_chat import HISTORY_ROUTE
from workbench.service import WorkspaceHandler
from workbench.tests import test_project_chat as fixtures
from workbench.tests import test_project_chat_branch as branches


class NavigationTests(TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    project = fixtures.ProjectChatTests.project
    send = fixtures.ProjectChatTests.send
    finished = fixtures.ProjectChatTests.finished

    def test_scoped_names_pins_recency_and_non_destructive_removal(self):
        index = ProjectIndex(project_root_for(self.root), self.workspace.id)
        with self.service(branches.BranchTests.adapter) as instance:
            alpha = self.project(instance, "Alpha")
            beta = self.project(instance, "Beta")
            self.send(instance, alpha, "a1", "Original", main=True)
            first = self.finished(instance, alpha, "a1")
            self.send(instance, alpha, "a2", "Second")
            second = self.finished(instance, alpha, "a2")
            self.send(instance, alpha, "a3", "Resumed", first["thread_id"], previous_operation="a1", main=True)
            latest = self.finished(instance, alpha, "a3")
            projects = index.scan(visible_only=True)
            projects[0]["status"] = "recoverable"
            navigation.attach(index, projects)
            info = projects[0]["navigation"]
            self.assertFalse(info["pending"])
            self.assertEqual(info["main_thread_id"], first["thread_id"])
            self.assertEqual([t["last_reply"] for t in info["threads"]],
                             [latest["task"]["updated_utc"], second["task"]["updated_utc"]])
            self.assertEqual(projects[1]["navigation"]["threads"], [])
            self.assertNotIn("reply", info["threads"][0])
            params = dict(alpha, root_id=WorkspaceHandler._root_binding(index), thread_id=None)
            def edit(action, value, **updates):
                return self.post(instance, navigation.ROUTE, **{**params, **updates}, action=action, value=value)
            self.assertEqual(edit("rename", "Alias")["title"], "Alias")
            self.assertTrue(edit("pin", True)["pinned"])
            self.assertFalse(edit("pin", False)["pinned"])
            params["thread_id"] = first["thread_id"]
            edit("rename", "Thread name")
            data = edit("pin", True)
            self.assertEqual(data["threads"][0]["title"], "Thread name")
            self.assertTrue(data["threads"][0]["pinned"])
            for wrong in [beta, {"root_id": "stale"}, {"project_id": beta["project_id"]}, {"thread_id": None}]:
                with self.assertRaises(ProjectError):
                    edit("hide", True, **wrong)
            for invalid in ["", "x" * 101, "bad\nname"]:
                with self.assertRaises(ProjectError):
                    edit("rename", invalid)
            self.assertEqual(edit("hide", True)["hidden"], [first["thread_id"]])
            self.assertEqual(self.post(instance, HISTORY_ROUTE, **alpha)["thread_id"], second["thread_id"])
            again = index.scan(visible_only=True)
            navigation.attach(index, again)
            self.assertEqual(again[0]["navigation"]["title"], "Alias")
            self.assertEqual(len(again[0]["navigation"]["threads"]), 1)
            self.assertEqual(self.finished(instance, alpha, "a1")["reply"], first["reply"])
            self.assertEqual(self.post(instance, OPEN_ROUTE, name="Alpha")["project"]["revision"], 0)
            edit("hide", True, thread_id=second["thread_id"])
            self.assertIsNone(self.post(instance, HISTORY_ROUTE, **alpha)["main_thread_id"])
            self.send(instance, alpha, "fresh", "Fresh main", main=True)
            fresh = self.finished(instance, alpha, "fresh")
            self.assertEqual(self.post(instance, HISTORY_ROUTE, **alpha)["main_thread_id"], fresh["thread_id"])
            index.remove_from_workbench("Alpha", again[0]["directory_id"])
            self.assertEqual([p["name"] for p in index.scan(visible_only=True)], ["Beta"])
            with self.assertRaises(ProjectError):
                edit("pin", True)
