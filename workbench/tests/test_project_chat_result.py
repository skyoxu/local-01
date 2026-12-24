"""Result branches use only published output and the main prefix visible at completion. AD-3/8."""
import json
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from workbench import artifact_catalog as catalog, artifact_revisions as revisions
from workbench.execution import PARENT_RESULT_ROUTE
from workbench.paths import ProjectError
from workbench.project_chat import HISTORY_ROUTE
from workbench.project_chat_branch import ROUTE
from workbench.tests import test_project_chat as fixtures


class ResultForkTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service
    post = fixtures.ProjectChatTests.post
    project = fixtures.ProjectChatTests.project
    send = fixtures.ProjectChatTests.send
    finished = fixtures.ProjectChatTests.finished

    def adapter(self, work, directory):
        self.calls.append((work.prompt, work.model_prompt))
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.design_flow:
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                    workflow_id="gds-create-game-brief", mode="create", source_id=""))}
        if work.workflow:
            return {"text": json.dumps(dict(state="completed", step="SKILL.md", question="", choices=[],
                    records=[], artifacts=[dict(name="brief.md", markdown="# Brief\nFrozen tide")])),
                    "raw_tool_output": "PRIVATE_TRACE"}
        return {"text": "Answer " + work.prompt, "messages": [
            {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}

    def sample(self, api, prior):
        self.calls = []
        scope = self.project(api, "Harbor")
        self.post(api, "/api/projects/options", **scope, scope="research", action="skip",
                  operation_id="skip", generation=0)
        parent = None
        if prior:
            self.send(api, scope, "first", "Before", main=True)
            parent = self.finished(api, scope, "first")["thread_id"]
        self.send(api, scope, "design", "Turn that idea into a brief.", parent, kind="design", main=True,
                  previous_operation="first" if prior else None)
        end = monotonic() + 6
        while True:
            turn = self.finished(api, scope, "design")
            if turn.get("activity", {}).get("status") == "completed":
                break
            self.assertLess(monotonic(), end, str(turn.get("activity", turn["task"]))[:450])
            sleep(.05)
        result = self.post(api, PARENT_RESULT_ROUTE, **scope, task_id=turn["activity"]["task_id"])
        self.assertIn("result_digest", result)
        return scope, dict(thread_id=turn["thread_id"], operation_id="fork", anchor_operation="design",
                           result_digest=result["result_digest"])

    def test_exact_prefix_replay_and_nested_cutoff(self):
        with self.service(self.adapter) as api, patch("workbench.opencode_fork.fork") as fork:
            def seed(store, task, marker, thread, stop):
                (store.private_root / "tasks" / thread).mkdir()
                return "ses_fork_" + thread
            fork.side_effect = seed
            scope, args = self.sample(api, True)
            self.send(api, scope, "later", "Not copied", args["thread_id"], main=True, previous_operation="design")
            self.finished(api, scope, "later")
            for invalid in [dict(result_digest="a"*64), dict(anchor_operation="first"), dict(thread_id="a"*32)]:
                with self.assertRaises(ProjectError):
                    self.post(api, ROUTE, **scope, **dict(args, **invalid))
            with self.assertRaises(ProjectError):
                self.post(api, ROUTE, **self.project(api, "Other"), **args)
            count = len(self.calls)
            receipt = self.post(api, ROUTE, **scope, **args)
            self.assertEqual(receipt, self.post(api, ROUTE, **scope, **args))
            self.assertEqual(len(self.calls), count)
            self.assertEqual(fork.call_count, 1)
            self.assertEqual(fork.call_args.args[2], "msg_first")
            with self.assertRaises(ProjectError):
                self.post(api, ROUTE, **scope, **dict(args, result_digest="f"*64))
            thread = receipt["thread_id"]
            page = self.post(api, HISTORY_ROUTE, **scope, thread_id=thread)
            self.assertEqual([t["operation_id"] for t in page["turns"]], ["first"])
            self.assertEqual(page["skills"], [])
            self.assertNotIn("PRIVATE_TRACE", str(page))
            self.assertEqual(page["branch"]["results"][0]["artifacts"][0]["markdown"], "# Brief\nFrozen tide")
            self.send(api, scope, "answer", "Explain this", thread, previous_operation="design", main=True)
            self.assertEqual(self.finished(api, scope, "answer")["task"]["session_id"], "ses_fork_" + thread)
            data = json.loads(self.calls[-1][1].split("\n")[-1])
            self.assertEqual(data["branch_results"][0]["artifacts"][0]["markdown"], "# Brief\nFrozen tide")
            self.assertNotIn("PRIVATE_TRACE", self.calls[-1][1])
            for anchor in ("first", "answer"):
                branch = self.post(api, ROUTE, **scope, thread_id=thread, operation_id="nest-"+anchor,
                                   anchor_operation=anchor)
                page = self.post(api, HISTORY_ROUTE, **scope, thread_id=branch["thread_id"])
                self.assertEqual(bool(page["branch"].get("results")), anchor == "answer")

    def test_result_fork_copies_only_the_verified_brief_as_of_completion(self):
        # ADR-0055. A later edit in a parent cannot leak into an earlier message fork.
        with self.service(self.adapter) as api:
            scope, args = self.sample(api, False)
            original, = self.post(api, catalog.LIST_ROUTE, **scope)["artifacts"]
            changed = self.post(api, revisions.ROUTE, **scope, action="edit", operation_id="later",
                                thread_id=args["thread_id"], markdown="Later changes", **revisions._ref(original))
            receipt = self.post(api, ROUTE, **scope, **args)
            self.assertNotIn("edition_warning", receipt)
            self.assertEqual(receipt, self.post(api, ROUTE, **scope, **args))
            result = self.post(api, catalog.LIST_ROUTE, **scope)
            versions = {v["thread_id"]: v for v in result["versions"]}
            self.assertEqual(versions[args["thread_id"]]["brief"], changed["artifact"]["version_id"])
            detached = versions[receipt["thread_id"]]
            self.assertFalse(detached["brief_history"])
            self.assertNotEqual(detached["brief"], original["version_id"])
            self.assertIsNone(detached["gdd"])
            copy = self.post(api, catalog.READ_ROUTE, **scope, version_id=detached["brief"])["artifact"]
            self.assertIsNone(copy["parent"])
            self.assertEqual(copy["markdown"], "# Brief\nFrozen tide")
            self.assertEqual(len(self.calls), 2)

    def test_no_chat_first_send_after_reopen(self):
        with self.service(self.adapter) as api, patch("workbench.opencode_fork.fork") as fork:
            scope, args = self.sample(api, False)
            thread = self.post(api, ROUTE, **scope, **args)["thread_id"]
            fork.assert_not_called()
            self.assertEqual(len(self.calls), 2)
        with self.service(self.adapter) as api:
            page = self.post(api, HISTORY_ROUTE, **scope, thread_id=thread)
            self.assertEqual(page["turns"], [])
            self.assertIn("Frozen tide", str(page["branch"]))
            self.send(api, scope, "answer", "Discuss", thread, previous_operation="design", main=True)
            self.assertEqual(self.finished(api, scope, "answer")["task"]["status"], "completed")
            data = json.loads(self.calls[-1][1].split("\n")[-1])
            self.assertEqual(data["branch_results"][0]["artifacts"][0]["markdown"], "# Brief\nFrozen tide")
            self.send(api, scope, "again", "And?", thread, previous_operation="answer", main=True)
            self.assertEqual(self.finished(api, scope, "again")["task"]["status"], "completed")
            self.assertNotIn('"branch_results":', self.calls[-1][1])

    def test_public_research_only_after_publication_preserves_citations(self):
        from workbench.execution import RESUME_ROUTE
        from workbench.execution_intent import _OWNER
        from workbench.instance import PROJECTS_ROUTE
        from workbench.tests import test_guide_sources as research
        self.calls = []

        def respond(work, directory):
            return research.adapter(work, directory) if work.workflow else self.adapter(work, directory)

        with self.service(respond) as api:
            project = self.post(api, PROJECTS_ROUTE, name="Harbor", start_research=True)["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            parent = self.send(api, scope, "research", research.TOPIC, kind="research", main=True)["thread_id"]
            for step in range(7):
                end = monotonic() + 7
                while True:
                    child = self.finished(api, scope, "research")["activity"]
                    if child["gds"]["attempt"] == step + 1 and child["status"] in ("completed", "awaiting_answer"):
                        break
                    self.assertLess(monotonic(), end, child["status"])
                    sleep(.05)
                result = self.post(api, PARENT_RESULT_ROUTE, **scope, task_id=child["task_id"])
                if step < 6:
                    self.assertNotIn("result_digest", result)
                    self.post(api, RESUME_ROUTE, **scope, **{k: child[k] for k in _OWNER}, operation_id=f"step-{step}",
                              prompt="c", checkpoint_id=child["gds"]["checkpoint"]["id"])
            args = dict(thread_id=parent, operation_id="report", anchor_operation="research",
                        result_digest=result["result_digest"])
            thread = self.post(api, ROUTE, **scope, **args)["thread_id"]
            page = self.post(api, HISTORY_ROUTE, **scope, thread_id=thread)
            saved, = page["branch"]["results"]
            self.assertEqual(saved["history"][0]["citations"], [research.URL])
            self.assertEqual(saved["artifacts"][0]["markdown"], result["artifacts"][0]["markdown"])
            self.assertNotIn("checkpoint", saved)
            self.send(api, scope, "ask", "What about tides?", thread, main=True, previous_operation="research")
            self.assertEqual(self.finished(api, scope, "ask")["task"]["status"], "completed")
            prompt = json.loads(self.calls[-1][1].split("\n")[-1])
            self.assertEqual(prompt["branch_results"][0]["citations"], [research.URL])
            self.assertNotIn("task_id", str(prompt["branch_results"]))
