"""Conversation fork ownership and native boundary tests (AD-1, AD-3, ADR-0034)."""

import json
import unittest
from unittest.mock import patch

from workbench.paths import ProjectError
from workbench.project_chat import HISTORY_ROUTE
from workbench.project_chat_branch import ROUTE
from workbench.tests import test_project_chat as fixtures


class BranchTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    project = fixtures.ProjectChatTests.project
    send = fixtures.ProjectChatTests.send
    finished = fixtures.ProjectChatTests.finished

    @staticmethod
    def adapter(work, directory):
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.workflow:
            return {"text": json.dumps({
                "state": "awaiting_answer", "step": work.workflow.steps[0], "question": "Confirm scope?",
                "choices": ["C"], "stage_output": "## Game Domain Research Scope Confirmation\nFixture scope.",
                "artifacts": [], "records": [], "citations": [],
            })}
        return {"text": "Answer " + work.prompt, "messages": [
            {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}

    def test_snapshot_is_inclusive_idempotent_and_owns_only_its_new_children(self):
        with self.service(self.adapter) as instance, patch("workbench.opencode_fork.fork") as fork:
            def seed(store, task, marker, thread, stop):
                (store.private_root / "tasks" / thread).mkdir()
                return "ses_branch_" + thread
            fork.side_effect = seed
            scope = self.project(instance, "Branch")
            other = self.project(instance, "Other")
            self.post(instance, "/api/projects/options", **scope, scope="research", action="start",
                      operation_id="enable", generation=0)
            self.send(instance, scope, "one", "Same", main=True)
            first = self.finished(instance, scope, "one")
            parent = first["thread_id"]
            self.send(instance, scope, "skill", "Only original", parent, previous_operation="one", kind="research", main=True)
            self.finished(instance, scope, "skill")
            self.send(instance, scope, "two", "Same", parent, previous_operation="skill", main=True)
            self.finished(instance, scope, "two")
            self.send(instance, scope, "three", "Later", parent, previous_operation="two", main=True)
            self.finished(instance, scope, "three")
            params = dict(thread_id=parent, anchor_operation="two", operation_id="request")
            with self.assertRaises(ProjectError):
                self.post(instance, ROUTE, **other, **params)
            with self.assertRaises(ProjectError):
                self.post(instance, ROUTE, **scope, **{**params, "anchor_operation": "skill"})
            result = self.post(instance, ROUTE, **scope, **params)
            self.assertEqual(result, self.post(instance, ROUTE, **scope, **params))
            self.assertEqual(fork.call_count, 1)
            self.assertEqual(fork.call_args.args[2], "msg_two")
            branch = result["thread_id"]
            with self.assertRaises(ProjectError):
                self.post(instance, ROUTE, **scope, **{**params, "anchor_operation": "one"})
            with self.assertRaises(ProjectError):
                self.post(instance, ROUTE, **scope, thread_id=branch, anchor_operation="three", operation_id="bad")
            page = self.post(instance, HISTORY_ROUTE, **scope, thread_id=branch)
            self.assertEqual(page["branch"]["parent_thread_id"], parent)
            self.assertEqual(page["skills"], [])
            self.assertEqual([row["operation_id"] for row in page["turns"]], ["one", "two"])
            self.assertTrue(all(row["inherited"] and row["thread_id"] == branch for row in page["turns"]))
            self.assertEqual(page["turns"][0]["task"]["updated_utc"], first["task"]["updated_utc"])
            self.assertEqual(page["threads"][0]["thread_id"], branch)
            with self.assertRaises(ProjectError):
                self.send(instance, scope, "wrong", "Look up", branch, previous_operation="two",
                          main=True, skill_reference="skill")
            self.send(instance, scope, "new", "Branch only", branch, previous_operation="two", main=True)
            answer = self.finished(instance, scope, "new")
            self.assertEqual(answer["task"]["status"], "completed")
            self.assertEqual(answer["task"]["session_id"], "ses_branch_" + branch)
            self.assertNotEqual(answer["task"]["directory"], first["task"]["directory"])
            self.send(instance, scope, "more", "Continue", branch, previous_operation="new", main=True)
            self.assertEqual(self.finished(instance, scope, "more")["task"]["session_id"], answer["task"]["session_id"])
            self.send(instance, scope, "child", "Own topic", branch, previous_operation="more", main=True, kind="research")
            self.finished(instance, scope, "child")
            nested = self.post(instance, ROUTE, **scope, thread_id=branch, anchor_operation="new", operation_id="nested")
            earlier = self.post(instance, ROUTE, **scope, thread_id=branch, anchor_operation="one", operation_id="prior")
        with self.service(self.adapter) as instance:
            page = self.post(instance, HISTORY_ROUTE, **scope, thread_id=branch)
            self.assertEqual([s["operation_id"] for s in page["skills"]], ["child"])
            parent_page = self.post(instance, HISTORY_ROUTE, **scope)
            self.assertEqual([s["operation_id"] for s in parent_page["skills"]], ["skill"])
            self.assertEqual(parent_page["turns"][-1]["operation_id"], "three")
            nested_page = self.post(instance, HISTORY_ROUTE, **scope, thread_id=nested["thread_id"])
            self.assertEqual([t["operation_id"] for t in nested_page["turns"]], ["one", "two", "new"])
            self.assertEqual(nested_page["skills"], [])
            self.assertEqual(len(self.post(instance, HISTORY_ROUTE, **scope, thread_id=earlier["thread_id"])["turns"]), 1)
            with patch("workbench.project_chat.PAGE_SIZE", 1):
                last = self.post(instance, HISTORY_ROUTE, **scope, thread_id=nested["thread_id"])
                prior = self.post(instance, HISTORY_ROUTE, **scope, thread_id=nested["thread_id"], before=last["before"])
                self.assertEqual(prior["turns"][0]["operation_id"], "two")

    def test_unverified_original_cannot_produce_empty_branch(self):
        with self.service(self.adapter) as instance, patch("workbench.opencode_fork.fork") as fork:
            scope = self.project(instance, "Missing")
            self.send(instance, scope, "one", "First")
            turn = self.finished(instance, scope, "one")
            with patch("workbench.execution_results._read_bytes", return_value=b"unverified"):
                with self.assertRaises(ProjectError) as rejected:
                    self.post(instance, ROUTE, **scope, thread_id=turn["thread_id"], anchor_operation="one",
                              operation_id="fork")
            self.assertEqual(rejected.exception.code, "chat_fork_unverified")
            fork.assert_not_called()
            self.assertEqual(len(self.post(instance, HISTORY_ROUTE, **scope)["threads"]), 1)
