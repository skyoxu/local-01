"""Stage invitation, scoped questions and creator choices (AD-6/8/9, ADR-0031/35)."""

from uuid import uuid4

from workbench import interviews, project_chat, project_options
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture


class GuidedGrill(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.index.workspace_id = self.workspace.id
        self.start(ready=True)
        original = self.api.adapters["opencode"]

        def design(work, directory):
            import json
            reply = original(work, directory)
            if work.workflow.workflow.id == "gds-create-game-brief":
                data = json.loads(reply["text"])
                data["artifacts"][0]["markdown"] = "# Harbor\nPuzzle fans\nCore loop: Test a dial\nScope: One room"
                reply["text"] = json.dumps(data)
            return reply

        self.api.adapters["opencode"] = design

    def view(self, task, project=None):
        return interviews.request(self.index, dict(self.scope(project or self.harbor), stage_task=task))

    def act(self, state, action, **fields):
        request = dict(self.scope(self.harbor), stage_task=state["offer"]["task_id"], action=action,
                       interview_id=state["id"], revision=state["project_revision"], version=state["version"],
                       operation_id=uuid4().hex)
        return interviews.request(self.index, {**request, **fields})

    def story(self, name, source):
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources
        from workbench.execution import ExecutionIntent
        from workbench.gds_workflow import WorkflowRequest
        from workbench.tests.gds_publication_fixture import fixture_store
        from workbench.tests.test_gds_execution import SyntheticRegistry

        store = fixture_store(self)
        workflow = WorkflowRequest("gds-create-narrative", "create", source)
        task, _ = store.register(ExecutionIntent(name, "Draft story.", 0, None, workflow))
        task = store.transition(task, "running", session_id="synthetic-" + name)
        docs = store.load_workflow(task, SyntheticRegistry()).documents
        evidence = gds_evidence_sources(task, docs, None)
        files = [{k: item[k] for k in ("source_id", "name", "sha256")} for item in evidence]
        result = {**gds_evidence_result(task, evidence, []), "workflow_step": "fixture",
                  "selected_source": {"id": source, "files": files}}
        store.complete(task, result, (("narrative-design.md", "Choose a different ending."),))

    def test_two_instances_accept_and_decline_each_stage(self):
        project_options.request(self.index, dict(self.scope(self.harbor), scope="narrative", generation=0,
                                                action="reopen", operation_id="enable"))
        self.release("a")
        first, = self.items()
        self.release("b")
        for name in ("left", "right"):
            self.release(name, "gds-gdd", brief_version=first["version_id"])
            source = next(i["design_id"] for i in self.items() if i["native_name"] == "gdd.md" and i["operation_id"] == name)
            self.story(name + "-plot", source)
            self.release(name + "-ux", "gds-ux", source_id=source)
        offers = lambda: self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["interviews"]
        actual = offers()
        self.assertEqual(len(actual), 8)
        self.assertEqual(len({session["id"] for session in actual.values()}), 8)
        seen = set()
        for task, state in actual.items():
            self.assertEqual(self.view(task), state)
            stage = state["offer"]["stage"]
            self.assertEqual(len(state["offer"]["materials"]), 2 if stage == "gds-ux" else 1)
            version = state["offer"]["materials"][-1]["version_id"]
            if stage in seen:
                decided = self.act(state, "decline")
            else:
                decided = self.act(state, "accept", version_id=version)
                self.assertEqual(decided["source"]["id"], version)
                seen.add(stage)
            with self.assertRaisesRegex(ProjectError, "Reload"):
                self.act(state, "decline")
            self.assertEqual(self.view(task)["status"], decided["status"])
        self.assertEqual(len(seen), 4)
        self.assertEqual(offers(), offers())
        self.assertEqual(sorted(i["status"] for i in offers().values()), ["active"] * 4 + ["declined"] * 4)
        self.assertEqual(len(self.calls), 6)
        self.assertIsNone(interviews.request(self.index, self.scope(self.harbor))["interview"])
        for state in offers().values():
            if state["status"] == "active":
                question, = self.ask(state)["asked"]
                original = self.original(state["source"])["markdown"]
                ref, = question["sources"]
                self.assertEqual(original[ref["start"]:ref["end"]], ref["excerpt"])
                self.assertEqual(ref["sha256"], state["source"]["sha256"])
        self.assertEqual(len(self.calls), 10)

    def test_explicit_reopen_replay_and_wrong_project_or_file(self):
        task = self.release("brief")["task_id"]
        offer = self.view(task)
        self.assertEqual(offer["status"], "offered")
        with self.assertRaisesRegex(ProjectError, "eligible"):
            self.view(task, self.clock)
        with self.assertRaisesRegex(ProjectError, "original stage"):
            self.act(offer, "accept", version_id="0" * 64)
        self.assertEqual(self.view(task), offer)
        declined = self.act(offer, "decline", operation_id="skip")
        self.assertEqual(declined, self.act(offer, "decline", operation_id="skip"))
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            self.act(offer, "accept", operation_id="skip", version_id="0" * 64)
        session = self.act(declined, "accept", version_id=self.items()[0]["version_id"])
        paused = self.act(session, "pause")
        self.assertEqual(self.view(task)["status"], "paused")
        self.assertEqual(self.act(paused, "resume")["status"], "active")
        self.assertEqual(len(self.calls), 1)
        self.change("UPDATE executor_gds_candidate SET markdown='changed'")
        with self.assertRaisesRegex(ProjectError, "eligible"):
            self.view(task)

    def begin(self, task):
        state = self.view(task)
        return self.act(state, "accept", version_id=state["offer"]["materials"][0]["version_id"])

    def ask(self, state):
        import json

        def respond(work, _):
            self.assertEqual(work.task["role"], interviews.COMMAND)
            self.calls.append(work.task["task_id"])
            work.transition("running", session_id="ses_" + work.task["task_id"])
            question, = work.interview["candidates"]
            self.assertIn(question["sources"][0]["excerpt"], work.model_prompt)
            from workbench.tests.dialogue_fixture import response
            self.dialogue_context = question["dialogue"]["context"]
            return response(work)

        self.api.adapters["opencode"] = respond
        fields = dict(operation_id=uuid4().hex, base_revision=state["project_revision"], version=state["version"],
                      interview_id=state["id"])
        task = self.request(interviews.NEXT_ROUTE, **fields)
        self.assertEqual(task, self.request(interviews.NEXT_ROUTE, **fields))
        self.wait(self.api, task, "completed")
        return self.view(state["offer"]["task_id"])

    def test_optional_question_can_be_deferred_without_recording_an_answer(self):
        stage = self.release("optional")["task_id"]
        active = self.ask(self.begin(stage))
        first, = active["asked"]
        current = self.act(active, "defer", question_id=first["id"])
        self.assertEqual(current["asked"][0]["status"], "deferred")
        self.assertNotIn("answer", current["asked"][0])
        if current["status"] == "active" and current["round"] <= len(current["counts"]):
            following = self.ask(current)
            self.assertNotEqual(following["asked"][-1]["id"], first["id"])

    def test_two_brief_instances_and_second_round_recovery(self):
        left, right = [self.release(name)["task_id"] for name in ("left", "right")]
        first, other = self.begin(left), self.begin(right)
        state = self.ask(first)
        question, = state["asked"]
        self.assertEqual(question["sources"][0]["document_id"], first["source"]["id"])
        for text in ("c", "continue", "继续"):
            with self.assertRaisesRegex(ProjectError, "decision"):
                self.act(state, "answer", question_id=question["id"], answer=text)
        state = self.act(state, "answer", question_id=question["id"], answer="Puzzle fans")
        self.assertEqual(state["round"], 2)
        state = self.ask(state)
        second = state["asked"][-1]
        self.assertNotEqual(second["decision"], question["decision"])
        paused = self.act(state, "pause")
        peer = self.ask(other)
        self.assertNotEqual(peer["asked"][0]["candidate_id"], question["candidate_id"])
        for _ in range(2):
            self.assertEqual(self.view(left)["asked"], state["asked"])
            self.assertEqual(self.view(right)["asked"], peer["asked"])
        state = self.act(paused, "resume")
        self.assertEqual(state["asked"], paused["asked"])
        self.assertEqual(len(self.calls), 5)
        with self.assertRaisesRegex(ProjectError, "unanswered"):
            self.act(state, "answer", question_id=peer["asked"][0]["id"], answer="Other")
        state = self.act(state, "answer", question_id=second["id"], answer="Explain the miss")
        state = self.ask(state)
        last = self.act(state, "answer", question_id=state["asked"][-1]["id"], answer="One room")
        self.assertEqual(last["counts"], [1, 1, 1])
        self.assertEqual(last["status"], "completed")
        self.assertEqual(self.request(interviews.NEXT_ROUTE, interview_id=last["id"], version=last["version"],
                                      operation_id="nothing", base_revision=0)["status"], "completed")
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(len(self.items()), 2)

    def test_adopted_shorthand_preserves_the_referenced_recommendation(self):
        from workbench.grill_dialogue import adoption_text
        state = self.ask(self.begin(self.release("shorthand")["task_id"]))
        q = state["asked"][0]
        state = self.act(state, "answer", question_id=q["id"], answer="同意建议")
        result = self.act(state, "adopt", question_id=q["id"], version_id=state["source"]["id"])
        body = self.original(result["adoption"]["revision"])["markdown"]
        self.assertIn("同意建议", body)
        self.assertIn(q["suggested_answer"], body)
        self.assertNotIn(q["answer_options"]["answers"][1], body)
        self.assertEqual(adoption_text(dict(q, answer="不同意建议")), "不同意建议")
        self.assertEqual(adoption_text({"answer": "同意建议"}), "同意建议")

    def test_explicit_adoption_replays_once_and_rolls_back_on_lost_receipt(self):
        from unittest.mock import patch

        first, second = [self.release(name)["task_id"] for name in ("first", "second")]
        state = self.ask(self.begin(first))
        peer = self.ask(self.begin(second))
        original = self.original(state["source"])
        answer = dict(question_id=state["asked"][0]["id"], version_id=state["source"]["id"])
        before = self.items()
        with self.assertRaisesRegex(ProjectError, "answered question"):
            self.act(state, "adopt", **answer)
        state = self.act(state, "answer", question_id=answer["question_id"], answer="Target puzzle fans")
        state = self.ask(state)
        state = self.act(state, "answer", question_id=state["asked"][-1]["id"], answer="Other choice")
        peer = self.act(peer, "answer", question_id=peer["asked"][0]["id"], answer="Separate choice")
        for wrong in (dict(answer, version_id=peer["source"]["id"]), dict(answer, question_id=peer["asked"][0]["id"])):
            with self.assertRaisesRegex(ProjectError, "answered question"):
                self.act(state, "adopt", **wrong)
        self.assertEqual(self.act(peer, "end")["status"], "ended")
        with patch.object(interviews, "save", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.act(state, "adopt", operation_id="publish", **answer)
        self.assertEqual(self.items(), before)
        self.assertEqual(self.view(first)["version"], state["version"])
        receipt = self.act(state, "adopt", operation_id="publish", **answer)
        self.assertEqual(receipt, self.act(state, "adopt", operation_id="publish", **answer))
        with self.assertRaisesRegex(ProjectError, "Reload"):
            self.act(state, "adopt", **answer)
        with self.assertRaisesRegex(ProjectError, "current question"):
            self.act(receipt, "adopt", **answer)
        self.assertEqual(len(self.items()), len(before) + 1)
        self.assertEqual(self.original(state["source"]), original)
        revision = self.original(receipt["adoption"]["revision"])
        self.assertEqual(revision["parent"]["version_id"], original["version_id"])
        self.assertEqual(revision["markdown"].count("Target puzzle fans"), 1)
        self.assertNotIn("Other choice", revision["markdown"])
        self.assertNotIn("Separate choice", revision["markdown"])
        self.assertEqual(self.view(first)["adoption"], receipt["adoption"])
        self.assertEqual(len(self.calls), 5)

    def test_pause_while_generating_before_or_after_resume(self):
        import json
        from threading import Event

        tasks = [self.release(str(i))["task_id"] for i in range(2)]
        for resume_first, stage in enumerate(tasks):
            started, finish = Event(), Event()

            def generate(work, _):
                self.calls.append(work.task["task_id"])
                work.transition("running", session_id="ses_" + work.task["task_id"])
                started.set()
                self.assertTrue(finish.wait(10))
                from workbench.tests.dialogue_fixture import response
                return response(work)

            state = self.begin(stage)
            self.api.adapters["opencode"] = generate
            request = dict(interview_id=state["id"], base_revision=0, version=state["version"], operation_id=uuid4().hex)
            task = self.request(interviews.NEXT_ROUTE, **request)
            try:
                self.assertTrue(started.wait(5))
                paused = self.act(self.view(stage), "pause")
                self.assertEqual(paused["status"], "paused")
                if resume_first:
                    self.act(paused, "resume")
            finally:
                finish.set()
            self.wait(self.api, task, "completed")
            result = self.view(stage)
            self.assertIsNone(result["in_flight"])
            self.assertEqual(result["status"], "active" if resume_first else "paused")
            self.assertEqual([q["task_id"] for q in result["asked"]], [task["task_id"]])
            if not resume_first:
                self.assertEqual(self.act(result, "resume")["asked"], result["asked"])
            self.assertEqual(self.request(interviews.NEXT_ROUTE, **request), task)
        self.assertEqual(len(self.calls), 4)

    def test_stage_recovery_uses_the_original_generation_and_no_unknown_retry(self):
        from workbench.execution import ExecutionIntent
        from workbench.tests.gds_publication_fixture import fixture_store
        import json

        stages = [self.release(name)["task_id"] for name in ("unsent", "unknown")]

        def respond(work, _):
            self.calls.append(work.task["task_id"])
            work.transition("running", session_id="ses_" + work.task["task_id"])
            from workbench.tests.dialogue_fixture import response
            return response(work)

        self.api.adapters["opencode"] = respond
        for unknown, stage in enumerate(stages):
            state = self.begin(stage)
            store = fixture_store(self)
            request = dict(self.scope(self.harbor), interview_id=state["id"], base_revision=0, version=state["version"],
                           operation_id=uuid4().hex)
            task, _ = store.register(ExecutionIntent.from_payload(request, resume=False, interview=True))
            if unknown:
                store.transition(task, "running", session_id="native-original")
            session = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["interviews"][stage]
            flight = session["in_flight"]
            self.assertEqual(flight["status"], "paused")
            self.assertEqual(flight["retry_allowed"], not unknown)
            recovery = dict(interview_id=session["id"], task_id=task["task_id"], generation=flight["generation"],
                            version=session["version"], base_revision=0, operation_id=uuid4().hex, action="retry_dispatch")
            with self.assertRaisesRegex(ProjectError, "attempt has changed"):
                self.request(interviews.RECOVERY_ROUTE, **dict(recovery, generation=4000))
            if unknown:
                with self.assertRaisesRegex(ProjectError, "confirmed as unsent"):
                    self.request(interviews.RECOVERY_ROUTE, **recovery)
                recovery.update(action="close_attempt", reason="Checked the original adapter log")
            receipt = self.request(interviews.RECOVERY_ROUTE, **recovery)
            self.assertEqual(receipt, self.request(interviews.RECOVERY_ROUTE, **recovery))
            self.assertEqual(receipt["status"], "attempt_closed" if unknown else "queued")
            if not unknown:
                self.wait(self.api, task, "completed")
                self.assertEqual(self.calls[-1], task["task_id"])
            self.assertIsNone(self.view(stage)["in_flight"])
        self.assertEqual(len(self.calls), 3)

    def test_sparse_narrative_only_cites_supported_choices(self):
        from workbench.interview_evidence import _candidate
        from workbench.stage_decisions import questions
        source = dict(version_id="version", id="version", revision=1, native_name="narrative-design.md",
                      filename="plot.md", sha256="digest")
        text = "# A title\nAn unrelated introduction.\nThe ending opens a gate."
        item, = questions({"source": source}, text, _candidate)
        self.assertEqual(item["sources"][0]["line"], 3)
        self.assertEqual(item["sources"][0]["excerpt"], "The ending opens a gate.")
        self.assertIn("后果", item["impact"])
        self.assertNotEqual(item["impact"], source["filename"])
        clarification, = questions({"source": source}, "Only a lighthouse.", _candidate)
        self.assertEqual(clarification["code"], "stage_scope")
        self.assertIn("Only a lighthouse.", clarification["decision"])
        self.assertEqual(questions({"source": source}, "# Title only", _candidate), [])

    def test_title_only_edit_reuses_only_ancestor_decisions(self):
        import json

        self.release("brief")
        original = self.api.adapters["opencode"]

        def generate(operation, title, parent=None, replacement=None):
            def adapter(work, directory):
                data = json.loads(original(work, directory)["text"])
                gdd = next(i for i in data["artifacts"] if i["name"] == "gdd.md")
                gdd["markdown"] = gdd["markdown"].replace("# gdd.md", "# " + title)
                if replacement:
                    gdd["markdown"] = gdd["markdown"].replace("Rotate and test.", replacement)
                return {"text": json.dumps(data)}
            self.api.adapters["opencode"] = adapter
            task = self.release(operation, "gds-gdd", **({"source_id":parent} if parent else {}))
            return self.ask(self.begin(task["task_id"]))

        first = generate("first", "Harbor")
        root = next(item["design_id"] for item in self.items() if item["version_id"] == first["source"]["id"])
        self.act(first, "answer", question_id=first["asked"][0]["id"], answer="Rotate, test and reset")
        second = generate("second", "New name", root)
        self.assertEqual([d["answer"] for d in self.dialogue_context["prior_on_unchanged_passages"]], ["Rotate, test and reset"])
        self.act(second, "answer", question_id=second["asked"][0]["id"], answer="Hold inputs")
        sibling = generate("sibling", "Other name", root)
        self.assertEqual([d["answer"] for d in self.dialogue_context["prior_on_unchanged_passages"]], ["Rotate, test and reset"])
        changed = generate("changed", "Harbor", root, "Move left and jump.")
        self.assertFalse(self.dialogue_context["prior_on_unchanged_passages"])
        generate("other", "Harbor")
        self.assertFalse(self.dialogue_context["prior_on_unchanged_passages"])

    def test_stale_checkpoint_survives_project_change_without_writes(self):
        from workbench.intake import IntakeContent, IntakeSubmission

        task = self.release("brief")["task_id"]
        first = self.ask(self.begin(task))
        second = self.ask(self.act(first, "answer", question_id=first["asked"][0]["id"], answer="Core audience"))
        paused = self.act(second, "pause")
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("update", 0, IntakeContent.chat("Edit")))
        stale = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["interviews"][task]
        self.assertEqual(self.view(task), stale)
        self.assertEqual(stale["stale_reason"], "project_revision_changed")
        for key in ("id", "offer", "source", "asked", "version", "status"):
            self.assertEqual(stale[key], paused[key])
        for action, fields in (("resume", {}), ("adopt", dict(version_id=stale["source"]["id"],
                                                              question_id=first["asked"][0]["id"]))):
            with self.assertRaisesRegex(ProjectError, "eligible"):
                self.act(stale, action, **fields)
        self.assertEqual(self.view(task), stale)
        self.assertEqual(len(self.calls), 3)

    def test_invalid_paused_response_does_not_supersede_next_window(self):
        from threading import Event

        stage = self.release("brief")["task_id"]
        state = self.begin(stage)
        started, finish = Event(), Event()

        def invalid(work, _):
            self.calls.append(work.task["task_id"])
            work.transition("running", session_id="ses_" + work.task["task_id"])
            started.set()
            self.assertTrue(finish.wait(10))
            return {"text": "{}"}

        self.api.adapters["opencode"] = invalid
        task = self.request(interviews.NEXT_ROUTE, interview_id=state["id"], base_revision=0,
                            version=state["version"], operation_id="first")
        try:
            self.assertTrue(started.wait(5))
            self.act(self.act(self.view(stage), "pause"), "resume")
        finally:
            finish.set()
        self.wait(self.api, task, "invalid_result")
        result = self.ask(self.view(stage))
        self.assertIsNone(result["in_flight"])
        self.assertEqual(result["counts"], [1, 0, 0])
        self.assertEqual([q["task_id"] for q in result["asked"]], [self.calls[-1]])
        self.assertNotEqual(self.calls[-1], task["task_id"])
        self.assertEqual(len(self.calls), 3)
