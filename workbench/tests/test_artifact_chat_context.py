"""Check original chat references on registration, replay and forwarding (AD-3, AD-6, ADR-0031)."""

from contextlib import closing
import json
import sqlite3
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from workbench import artifact_lineage, execution_choice, project_chat_context as context
from workbench.design_projection import gds_evidence_result
from workbench.execution import EVENTS_ROUTE, ExecutionIntent, ExecutionStore
from workbench.execution_intent import _ROLE
from workbench.paths import ProjectError
from workbench.tests.test_artifact_reuse import request as reuse_request
from workbench.tests.test_artifact_catalog import CatalogFixture
from workbench.projects import DATABASE
from workbench.tests import test_project_chat as chat, test_conversation_state as conversation
from workbench.invited_tests import GatewayFixture


class HistoryReferenceTests(GatewayFixture, unittest.TestCase):
    prepare = conversation.ConversationStateTests.prepare
    seed = conversation.ConversationStateTests.seed
    state = conversation.ConversationStateTests.state

    def test_bad_digest_degrades_one_turn_but_never_authorizes_replay_or_branch(self):
        from workbench import artifact_catalog, project_chat, project_chat_branch
        from workbench.tests.artifact_catalog_edge import until
        from workbench.tests.operation_edge import seed_standalone

        self.seed()
        adapters = self.desktop.execution.adapters
        seed_standalone(self.desktop, self.scope, self.calls)
        self.desktop.execution.adapters = adapters
        post = lambda route, **body: self.instance.request("POST", route, dict(self.scope, **body))
        item, = post(artifact_catalog.LIST_ROUTE)["artifacts"]
        thread = self.threads["A"]
        pin = {k: item[k] for k in ("version_id", "sha256")}
        draft = conversation.draft("Review A", [pin["version_id"]])
        self.state(revision=0, view=conversation.view(drafts=[draft]))
        message = dict(thread_id=thread, previous_operation="seed-A", text=draft["text"], base_revision=0,
                       operation_id="cited", view_guard=dict(thread_id=thread, revision=1, mentions=[pin]))
        post(project_chat.SEND_ROUTE, **message)
        until(lambda: not self.desktop.execution.running)
        history = lambda: post(project_chat.HISTORY_ROUTE, thread_id=thread)["turns"]
        prior, verified = history()
        self.assertEqual(verified["mentions"], [pin])
        self.assertEqual(verified["reply"], "Answer A")
        calls = list(self.calls)
        with self.desktop.project_index().project_transaction("Harbor", self.scope["project_id"]) as (db, _):
            db.execute("UPDATE composer_reference SET digest='damaged' WHERE operation_id='cited'")
        intact, damaged = history()
        self.assertEqual(intact, prior)
        self.assertEqual(damaged, post(project_chat.HISTORY_ROUTE, operation_id="cited")["turn"])
        self.assertEqual(damaged["mention_error"], "artifact_changed")
        self.assertNotIn("mentions", damaged)
        self.assertNotIn(pin["version_id"], str(damaged))
        self.assertEqual(damaged["reply"], verified["reply"])
        with patch("workbench.opencode_fork.boundary") as fork:
            for route, fields in ((project_chat.SEND_ROUTE, message),
                                  (project_chat_branch.ROUTE, dict(thread_id=thread, anchor_operation="cited", operation_id="fork"))):
                with self.assertRaises(ProjectError) as refused:
                    post(route, **fields)
                self.assertEqual(refused.exception.code, "artifact_changed")
            fork.assert_not_called()
        self.assertEqual(history(), [intact, damaged])
        self.assertEqual(self.calls, calls)


class ResearchReferenceTests(CatalogFixture):
    def test_report_remains_available_when_optional_citation_metadata_differs(self):
        self.start()
        self.change("UPDATE project SET options=json_set(options,'$.research','enabled')")
        self.release("brief")
        self.release("design", "gds-gdd")
        target, = (item for item in self.items() if item["native_name"] == "gdd.md")
        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "fixture-worker")
        owner = self.scope(self.harbor)
        payload = {**owner, "operation_id": "report", "base_revision": 0, "prompt": "Public harbors",
                   "workflow_id": "gds-domain-research"}
        task, _ = store.register(ExecutionIntent.from_payload(payload, resume=False))
        task = store.transition(task, "running", session_id="synthetic-research")
        link = "https://example.com/harbor/%401"
        result = {**gds_evidence_result(task, [], []), "citations": [link], "workflow_step": "final"}
        store.complete(task, result, (("domain-research.md", f"See [harbor]({link})."),))
        task_id = task["task_id"]
        report, = (item for item in self.items() if item["task_id"] == task_id)
        fields = reuse_request(target, report, "verified")
        self.assertIn(report["version_id"], self.original(target)["lineage"]["choices"])
        receipt = self.request(artifact_lineage.REUSE_ROUTE, **fields)["receipt"]
        self.assertEqual(self.original(target)["lineage"]["reuses"], [receipt])

        def main():
            with self.index.project_observation("Harbor", self.harbor["id"]) as (db, project, *_):
                return dict(execution_choice.main_records(db, store.scope, project, 0, _ROLE))

        self.assertIn(task_id, main())
        for invalid in ([], [link, link], ["https://example.com/other"], ["https://example.com/harbor/@1"],
                        [None], "invalid", None):
            with self.subTest(invalid=invalid):
                self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.citations',json(?)) "
                            "WHERE task_id=?", (json.dumps(invalid), task_id))
                self.assertIn(report, self.items())
                self.assertIn(task_id, main())
                lineage = self.original(target)["lineage"]
                self.assertEqual(lineage["reuses"], [receipt])
                self.assertEqual(lineage["unverified_count"], 0)
                self.assertNotIn(report["version_id"], lineage["choices"])  # Already linked.
                audit = store.parent_history({**owner, "task_id": task_id})
                self.assertTrue(audit["history"][0]["current_revision"])
                self.assertEqual(audit["artifacts"][0]["markdown"], f"See [harbor]({link}).")
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.citations',json(?)) WHERE task_id=?",
                    (json.dumps([link]), task_id))
        self.assertEqual(self.original(target)["lineage"]["reuses"], [receipt])
        self.assertEqual(self.request(artifact_lineage.REUSE_ROUTE, **fields)["receipt"], receipt)


    def test_raw_report_visible_but_unobserved_links_are_not_lookup_inputs(self):
        self.change("UPDATE project SET options=json_set(options,'$.research','enabled')")
        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "fixture-worker")
        request = {**self.scope(self.harbor), "operation_id": "research", "base_revision": 0,
                   "prompt": "Coastal geography", "workflow_id": "gds-domain-research"}
        task, _ = store.register(ExecutionIntent.from_payload(request, resume=False))
        task = store.transition(task, "running", session_id="synthetic-research")
        choice = {"operation_id": "research", "task_id": task["task_id"], "child_task_id": None,
                  "kind": "research", "base_revision": 0, "title": request["prompt"]}

        def current(**overrides):
            with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
                return context._reference_context(db, store.scope, {**choice, **overrides})

        self.assertEqual(current()["status"], "running")
        self.assertIn("step", current())
        link = "https://example.com/coastal"
        result = {**gds_evidence_result(task, [], []), "citations": [link], "workflow_step": "final"}
        store.complete(task, result, (("domain-research.md", f"See [study]({link})."),))
        self.assertEqual(current()["citations"], [link])
        self.assertIn(link, current()["artifacts"][0]["excerpt"])
        self.assertNotIn("artifacts", current(operation_id="wrong"))
        self.change("UPDATE project SET options=json_set(options,'$.research','skipped')")
        self.assertEqual(current()["status"], "unavailable")
        self.change("UPDATE project SET options=json_set(options,'$.research','enabled')")
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.citations[0]',?)",
                    ("https://example.com/other",))
        self.assertEqual(current()["artifacts"][0]["excerpt"], f"See [study]({link}).")
        self.assertEqual(current()["citations"], [])
        self.change("UPDATE executor_parent_result SET payload=json_set(payload,'$.citations[0]',?,"
                    "'$.observed_citations',json('[]'))", (link,))
        self.assertEqual(current()["citations"], [])
        self.assertIn(link, current()["artifacts"][0]["excerpt"])


class ChildReferenceTests(unittest.TestCase):
    setUp = chat.ProjectChatTests.setUp
    service = chat.ProjectChatTests.service
    post = chat.ProjectChatTests.post
    project = chat.ProjectChatTests.project
    send = chat.ProjectChatTests.send
    finished = chat.ProjectChatTests.finished

    def adapter(self, work, directory):
        work.transition("session_ready", session_id=work.task["session_id"] or "native-" + work.task["task_id"])
        work.before_send(running=True)
        if work.design_flow:
            return {"text": json.dumps({"project_id": work.store.project_id, "base_revision": 0,
                                        "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": ""})}
        if work.workflow:
            return {"text": json.dumps({"state": "completed", "step": "SKILL.md", "question": "", "choices": [],
                                        "records": [], "artifacts": [{"name": "brief.md", "markdown": "# " + work.prompt}]})}
        self.prompts[work.task["operation_id"]] = json.loads(work.model_prompt.rsplit("\n", 1)[1])
        return {"text": "Scoped reply."}

    def design(self, operation, previous, *, reference=None):
        fields = {"skill_reference": reference} if reference else {}
        self.send(self.api, self.owner, operation, operation + " tide clock", self.thread,
                  main=True, previous_operation=previous, kind="design", **fields)
        turn = self.finished(self.api, self.owner, operation)
        child = turn["delegation"]["child_task_id"]
        deadline = monotonic() + 5
        while self.post(self.api, EVENTS_ROUTE, **self.owner, cursor=0, task_id=child)["task"]["status"] != "completed":
            self.assertLess(monotonic(), deadline)
            sleep(.05)
        return turn["task"]["task_id"], child

    def ask(self, operation, previous):
        self.send(self.api, self.owner, operation, "Summarize it.", self.thread,
                  previous_operation=previous, skill_reference="original", main=True)
        self.assertEqual(self.finished(self.api, self.owner, operation)["reply"], "Scoped reply.")
        return self.prompts[operation].get("requested_child_context", {})

    def test_observer_merges_only_verified_attached_discussion_on_original_visible_turn(self):
        from base64 import b64encode
        from workbench import navigation, observations, project_chat
        from workbench.projects import ProjectIndex

        self.prompts = {}
        with self.service(self.adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            parent, child = self.design("original", "main")
            self.send(self.api, self.owner, "later", "Later", self.thread, main=True, previous_operation="original")
            self.finished(self.api, self.owner, "later")
            for n, target in enumerate((parent, child, parent)):
                extra = {"previous_operation": "reply0"} if n == 2 else {}
                attachment = {"filename": str(n) + ".txt", "content_base64": b64encode(b"private").decode()}
                self.send(self.api, self.owner, "reply" + str(n), str(n), self.thread if target == parent else None,
                          child_task_id=target, attachment=attachment, **extra)
                self.finished(self.api, self.owner, "reply" + str(n))

        index = ProjectIndex(self.root / "gdd-projects", self.workspace.id)
        scope = self.workspace.id, self.owner["project_id"]
        with index.project_observation("Harbor") as (db, *_), patch.object(project_chat, "PAGE_SIZE", 1):
            page = observations.conversation(db, scope, {})
            self.assertNotIn("discussion", page["turns"][0])
            older = observations.conversation(db, scope, {"before": page["before"]})
            discussion = older["turns"][0]["discussion"]
            self.assertEqual([row["text"] for row in discussion], ["0", "1", "2"])
            self.assertEqual([row["reply"] for row in discussion], ["Scoped reply."] * 3)
            self.assertEqual([row["attachment"] for row in discussion],
                             [{"filename": str(n) + ".txt", "byte_count": 7} for n in range(3)])
            for private in ("private", attachment["content_base64"], child, parent, "reply0"):
                self.assertNotIn(private, str(older))
        with index.project_transaction("Harbor", scope[1]) as (db, _):
            db.execute("UPDATE executor_parent_result SET payload='{}' WHERE task_id=?", (parent,))
            rows = observations.conversation(db, scope, {})["turns"][1]["discussion"]
            self.assertEqual([row["text"] for row in rows], ["0", "2"])
        navigation.change(index, dict(self.owner, root_id="fixture", thread_id=self.thread, action="hide", value=True))
        with index.project_observation("Harbor") as (db, *_):
            with self.assertRaises(ProjectError) as failure:
                observations.conversation(db, scope, {"thread_id": self.thread})
            self.assertEqual(failure.exception.code, "unknown_chat_thread")
            self.assertNotIn("discussion", str(observations.execution_history.progress(db, scope, observations._discussion)))

    def test_integrity_loss_closes_new_prompts_cached_references_and_delegated_context(self):
        self.prompts = {}
        with self.service(self.adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            parent, child = self.design("original", "main")
            visible = self.ask("ask", "original")
            self.assertEqual(visible["artifacts"][0]["excerpt"], "# original tide clock")
            self.assertNotIn("operation_id", visible)
            self.assertNotIn("id", visible["artifacts"][0])
            forward, sibling = self.design("forward", "ask", reference="original")
            scope = self.workspace.id, self.owner["project_id"]
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                db.row_factory = sqlite3.Row

                def saved():
                    return context.saved_reference(db, scope, "ask")

                def selected():
                    return context.read(db, scope, sibling).get("creator_selected_child_context")

                verified = saved()
                self.assertEqual(verified["operation_id"], "original")
                self.assertEqual(verified["artifacts"][0]["excerpt"], visible["artifacts"][0]["excerpt"])
                self.assertEqual(selected(), verified)
                replacements = {"continued": child, "final": "continued", "other": "top-level"}
                with patch.object(context.artifact_names, "replacement_parents", return_value=replacements):
                    hidden = context.child_task_ids(db, scope)
                    self.assertTrue({child, sibling, "continued", "final"} <= hidden)
                    self.assertNotIn("other", hidden)
                self.assertEqual(context.read(db, scope, forward)["creator_selected_child_context"], verified)
                for statement, arg in (
                    ("UPDATE executor_parent_result SET payload='broken' WHERE task_id=?", child),
                    ("UPDATE executor_gds_candidate SET markdown='altered' WHERE task_id=?", child),
                    ("DELETE FROM executor_gds_candidate WHERE task_id=?", child),
                    ("UPDATE executor_parent_result SET payload=json_set(payload,'$.current_revision',json('false')) "
                     "WHERE task_id=?", child),
                    ("UPDATE executor_parent_result SET payload=json_set(payload,'$.citations',json('[\"forged\"]')) "
                     "WHERE task_id=?", child),
                    ("UPDATE executor_task SET status='running' WHERE task_id=?", child),
                    ("UPDATE executor_parent_result SET payload='{}' WHERE task_id=?", parent),
                    ("DELETE FROM executor_attempt WHERE task_id=?", parent),
                    ("UPDATE project_chat_turn SET thread_id='other' WHERE task_id=?", parent),
                ):
                    with self.subTest(statement=statement):
                        db.execute(statement, (arg,))
                        try:
                            self.assertFalse((saved() or {}).get("artifacts"))
                            self.assertFalse((selected() or {}).get("artifacts"))
                        finally:
                            db.rollback()
                db.execute("UPDATE project_chat_reference SET snapshot='broken' WHERE operation_id='ask'")
                self.assertIsNone(saved())
                db.rollback()
                db.execute("DELETE FROM artifact_group WHERE result_id IN "
                           "(SELECT result_id FROM executor_parent_result WHERE task_id=?)", (child,))
                db.commit()
                self.assertFalse((saved() or {}).get("artifacts"))
                self.assertIsNone(selected())
            denied = self.ask("damaged", "forward")
            self.assertNotIn("artifacts", denied)
            self.assertNotIn("citations", denied)
            self.assertNotIn("draft_excerpt", denied)
            self.assertNotIn("# original tide clock", json.dumps(self.prompts["damaged"]))
