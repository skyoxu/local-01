"""Keep the current generated source of a normal interview in bounded replacement memory (ADR-0031)."""

import json

from workbench import interviews, project_chat, project_chat_recovery, session_memory
from workbench.tests.gds_publication_fixture import publish_brief, publish_draft
from workbench.design_projection import project_result
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.tests.interview_fixtures import InterviewCase, design


class SessionMemoryTests(InterviewCase):
    def test_current_generated_interview_retains_its_exact_source_alongside_accepted_draft(self):
        scope = self.setup_interview("Harbor", 2)
        self.mutate(scope, "end")
        accepted, = interviews.request(self.index, scope)["sources"]
        version = accepted["revision"]
        store = ExecutionStore(self.index, "Harbor", scope["project_id"], self.index.workspace_id,
                               self.runtime.workspace.record.parent, self.runtime.worker_id)
        publish_brief(store, version)
        intent = ExecutionIntent.from_payload({
            **scope, "operation_id": "gdd-fixture", "base_revision": version, "prompt": "Design a tide clock.",
            "workflow_id": "gds-gdd", "mode": "draft",
        }, resume=False)
        task, _ = store.register(intent)
        task = store.transition(task, "running", session_id="gdd-fixture-native")
        publish_draft(store, task, (("gdd.md", design(2).replace("Inventory GDD", "Generated GDD")),
                        ("epics.md", "# Epics"), ("decision-log.md", "# Decisions")))
        opened = interviews.request(self.index, scope)
        generated, = [source for source in opened["sources"] if source["kind"] == "generated"]
        self.assertIn(accepted, opened["sources"])
        interviews.request(self.index, {**scope, "action": "start", "topic": "G3", "source_id": generated["id"],
                          "operation_id": "start-generated", "version": opened["version"], "revision": opened["revision"]})
        offered = self.run_next(scope)
        answered, remaining = offered["interview"]["asked"]
        self.save_answer(scope, offered)

        def snapshot(allowed=None):
            with self.index.project_transaction("Harbor", scope["project_id"]) as (connection, project):
                return session_memory.collect(connection, project, store.scope, {"cursor": 1}, allowed_sources=allowed)

        memory = snapshot()
        self.assertEqual([source["source_id"] for source in memory["design_sources"]],
                         [accepted["id"], generated["id"]])
        self.assertEqual(memory["interview"]["source_id"], generated["id"])
        self.assertEqual([item["candidate_id"] for item in memory["interview"]["answers"]], [answered["candidate_id"]])
        self.assertEqual([item["candidate_id"] for item in memory["interview"]["unresolved"]], [remaining["candidate_id"]])

        filtered = snapshot({accepted["id"]})
        self.assertEqual([source["source_id"] for source in filtered["design_sources"]], [accepted["id"]])
        self.assertEqual(filtered["interview"], {"answers": [], "unresolved": []})
        self.assertNotIn(generated["id"], str(filtered))

        self.replace_source(scope, "# Replacement GDD\n")
        stale = snapshot()
        self.assertNotIn(generated["id"], [source["source_id"] for source in stale["design_sources"]])
        self.assertEqual(stale["interview"], {"answers": [], "unresolved": []})

    def test_chat_replacement_projects_current_source_and_saved_answer_without_raw_or_stale_text(self):
        harbor = self.setup_interview("Harbor", 3)
        clock = self.setup_interview("Clock", 3)

        def answer(scope, text):
            offered = self.run_next(scope)
            first = next(item for item in offered["interview"]["asked"] if item["status"] == "awaiting_answer")
            self.mutate(scope, "answer", question_id=first["id"], answer=text)
            return first["candidate_id"]

        old_source = interviews.request(self.index, harbor)["sources"][0]["id"]
        answer(harbor, "STALE_CREATOR_ANSWER")
        self.mutate(harbor, "end")
        answer(clock, "FOREIGN_CREATOR_ANSWER")
        original_marker = "PRIVATE_RAW_GDD_BODY"
        revised = design(3).replace("Store reward", "Store the replenished reward")
        current_source = self.replace_source(harbor, revised + "\n" + original_marker)
        self.new_interview(harbor)
        current_answer = "Keep the reward slot reserved until the player confirms."
        candidate = answer(harbor, current_answer)
        current = interviews.request(self.index, harbor)
        revision = current["revision"]
        answered = next(item for item in current["interview"]["asked"] if item["candidate_id"] == candidate)
        pending = [item for item in current["interview"]["asked"] if item["status"] == "awaiting_answer"]
        self.assertTrue(pending)

        store = ExecutionStore(self.index, "Harbor", harbor["project_id"], self.index.workspace_id,
                               self.runtime.workspace.record.parent, self.runtime.worker_id)
        raw_child = "PRIVATE_RAW_CHILD_TURN"
        record = {"topic": "resource", "finding": "confirmed", "decision": "retain", "source_lines": [1]}
        intent = ExecutionIntent("child-summary", raw_child, revision, None)
        summary, _ = store.register(intent)
        summary = store.transition(summary, "running", session_id="verified-child")
        store.complete(summary, project_result(summary, raw_child, json.dumps({"records": [record]})))

        creator = "The tide clock needs an unmistakable signal."
        prior, _ = project_chat.send(store, {**harbor, "thread_id": None, "base_revision": revision,
                                             "operation_id": "prior", "text": creator})
        prior = prior["turn"]
        assistant = "PRIVATE_RAW_ASSISTANT_REPLY"
        running = store.transition(prior["task"], "running", session_id="saved-native")
        project_chat.publish(store, running, {"text": assistant}, recovered=False)
        following, _ = project_chat.send(store, {**harbor, "thread_id": prior["thread_id"], "base_revision": revision,
                                                 "previous_operation": "prior", "operation_id": "lost",
                                                 "text": "Continue that idea."})
        proof = {"original_task_id": following["turn"]["task"]["task_id"], "operation_id": "lost",
                 "last_checkpoint": {"cursor": 1}}
        with self.index.project_transaction("Harbor", harbor["project_id"]) as (connection, project):
            memory = project_chat_recovery.memory(connection, project, store.scope, proof)

        self.assertEqual([source["source_id"] for source in memory["design_sources"]], [current_source])
        self.assertEqual(set(memory["design_sources"][0]), {"source_id", "revision", "name", "sha256"})
        self.assertEqual(memory["interview"]["answers"], [
            {"candidate_id": candidate, "decision": answered["decision"], "answer": current_answer},
        ])
        self.assertEqual(memory["interview"]["unresolved"], [
            {"candidate_id": item["candidate_id"], "question": item.get("question") or item["decision"],
             "decision": item["decision"], "topic": item["topic"]} for item in pending
        ])
        self.assertEqual(memory["interview"]["progress"],
                         {field: current["interview"][field] for field in ("status", "round", "counts")})
        self.assertEqual(memory["conversation"]["creator_inputs"], [{"source_id": prior["source_id"], "text": creator}])
        result, = memory["verified_design_records"]
        self.assertEqual(result["task_id"], summary["task_id"])
        self.assertEqual(result["records"][0]["finding"], "confirmed")
        for excluded in (old_source, original_marker, raw_child, assistant, "STALE_CREATOR_ANSWER", "FOREIGN_CREATOR_ANSWER"):
            self.assertNotIn(excluded, str(memory))
