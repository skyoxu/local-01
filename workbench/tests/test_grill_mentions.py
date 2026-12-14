"""Stage-specific, checked citations in an actual interview prompt (AD-6, AD-8, ADR-0035)."""

import json
from unittest.mock import Mock, patch

from workbench import artifact_mentions, conversation_state, interviews
from workbench.execution import ExecutionIntent
from workbench.gds_validation import CHECKLIST, REPORT
from workbench.paths import ProjectError
from workbench.tests import test_guided_grill as grill, test_gds_execution as gds
from workbench.tests.gds_publication_fixture import fixture_store
from workbench.tests.test_artifact_catalog import CatalogFixture
from workbench.tests.test_conversation_state import draft, view
from workbench.tests.test_gds_validation import CHECKS


class GrillMentions(CatalogFixture):
    begin, act, view, ask = (grill.GuidedGrill.begin, grill.GuidedGrill.act,
                             grill.GuidedGrill.view, grill.GuidedGrill.ask)

    def report(self, key, design):
        store = fixture_store(self)
        request = dict(self.scope(self.harbor), base_revision=0, operation_id=key, prompt="Check the loop.",
                       workflow_id="gds-gdd", mode="validate", source_id=design["design_id"])
        task, _ = store.register(ExecutionIntent.from_payload(request, resume=False))
        task = store.transition(task, "running", session_id="checks-" + key)
        run = store.load_workflow(task, gds.SyntheticRegistry())
        run.files[CHECKLIST] = CHECKS
        selected = run.evidence_sources(task, run.initial_prompt)[0]
        citation = dict(source_id=selected["source_id"], line=3, quote="Rotate and test.")
        finding = dict(id="Q-1", status="warn", severity="low", note=key + " needs feedback.",
                       suggested_fix="", location=citation)
        output = json.loads(gds.native_text("completed", "SKILL.md")["text"])
        output["validation"] = dict(synthesis="Check feedback.", findings=[finding])
        _, result, files = run.parse_result(task, run.initial_prompt, json.dumps(output))
        store.complete(task, result, files)
        return next(i for i in self.items() if i["task_id"] == task["task_id"] and i["native_name"] == REPORT)

    def test_late_edit_is_read_only_and_cannot_authorize_an_old_or_new_question(self):
        self.index.workspace_id = self.workspace.id
        self.start(ready=True)
        self.release("brief")
        task, other = [self.release(op, "gds-gdd")["task_id"] for op in ("left", "right")]
        first = self.ask(self.begin(task))
        point = first["asked"][0]["id"]
        question = draft("Reset after testing", [], "child", task, point)
        aside = draft("Discussion in progress", [], "child", task)
        handler = Mock()
        handler.server.project_index.return_value = self.index

        def state(**fields):
            handler._json_object.return_value = dict(self.scope(self.harbor), root_id="root", thread_id="", **fields)
            return conversation_state.request(handler)

        def save(revision, *items):
            return state(revision=revision, view=view(selected=task, panel="child", drafts=list(items)))

        with patch("workbench.operation_access.participation") as access:
            access.return_value.subject = "creator"
            save(0, question, aside)
            guard = dict(thread_id="", revision=1, child=task, checkpoint=point)
            accepted = self.act(first, "answer", answer=question["text"], question_id=point, view_guard=guard)
            self.assertEqual(accepted["view_revision"], 2)
            self.assertEqual(state()["view"]["drafts"], [aside])
            before = list(self.calls)
            note = draft("New edit", [], "child", task, "interview-edit:" + accepted["operation_id"])
            for invalid in (dict(note, checkpoint=point), dict(note, checkpoint="interview-edit:missing"),
                            dict(note, child=other)):
                with self.assertRaises(ProjectError) as error:
                    save(2, aside, invalid)
                self.assertEqual(error.exception.code, "gds_checkpoint_mismatch")
            save(2, aside, note)
            self.assertEqual(state()["view"]["drafts"], [aside, note])
            with self.assertRaisesRegex(ProjectError, "original question"):
                save(3, aside, dict(note, text="Rewrite"))
            self.assertEqual(save(3, aside, note, draft("Main edit"))["revision"], 4)
            self.assertEqual(self.calls, before)
            following = self.ask(accepted)
            next_id = following["asked"][-1]["id"]
            self.assertNotEqual(next_id, point)
            for blocked in (note["checkpoint"], point):
                with self.assertRaises(ProjectError) as rejected:
                    self.act(following, "answer", answer=note["text"], question_id=next_id,
                             view_guard=dict(guard, checkpoint=blocked, revision=4))
                self.assertEqual(rejected.exception.code, "session_mismatch")
            self.assertEqual(state()["view"]["drafts"], [aside, note, draft("Main edit")])
            self.assertEqual(self.view(task)["asked"][-1]["status"], "awaiting_answer")

    def test_scoped_findings_rechecked_at_followup_and_only_for_the_cited_interview(self):
        self.index.workspace_id = self.workspace.id
        self.start(ready=True)
        self.release("brief")
        self.release("a", "gds-gdd")
        self.release("b", "gds-gdd")
        scope = self.workspace.id, self.harbor["id"]
        left, right = [entry for entry in self.items() if entry.get("design_id")]
        own, peer = self.report("original", left), self.report("sibling", right)
        stage = left["task_id"]
        first = self.ask(self.begin(stage))
        point = first["asked"][0]["id"]
        listing = self.request(artifact_mentions.ROUTE, thread_id="", slot="child", child=stage,
                               checkpoint=point, pins={}, text="My answer")["artifacts"]
        self.assertIn(own["version_id"], {i["version_id"] for i in listing})
        self.assertNotIn(peer["version_id"], {i["version_id"] for i in listing})

        def answer(item):
            pin = {k: item[k] for k in ("version_id", "sha256")}
            entry = draft("Reset after testing", [item["version_id"]], "child", stage, point)
            with self.index.project_transaction("Harbor", scope[1]) as (db, _):
                conversation_state._put(db, (*scope, "creator", ""), 1, view(selected=stage, drafts=[entry]))
            guard = dict(thread_id="", revision=1, child=stage, checkpoint=point, mentions=[pin])
            with patch("workbench.operation_access.participation") as access:
                access.return_value.subject = "creator"
                return self.act(first, "answer", question_id=point, answer=entry["text"], view_guard=guard)

        with self.assertRaises(ProjectError) as denied:
            answer(peer)
        self.assertEqual(denied.exception.code, "artifact_changed")
        self.assertEqual(self.view(stage), first)
        second = answer(own)
        operation = second["operation_id"]
        with self.index.project_observation("Harbor", scope[1]) as (db, *_):
            digest, = db.execute("SELECT digest FROM composer_reference WHERE operation_id=?", (operation,)).fetchone()
        self.change("UPDATE composer_reference SET digest='damaged' WHERE operation_id=?", (operation,))
        with self.assertRaises(ProjectError) as refused:
            self.ask(second)
        self.assertEqual(refused.exception.code, "artifact_changed")
        self.change("UPDATE composer_reference SET digest=? WHERE operation_id=?", (digest, operation))
        prompts = []

        def respond(work, _):
            work.transition("running", session_id="ses_" + work.task["task_id"])
            prompts.append(work.model_prompt)
            candidate, = work.interview["candidates"]
            return {"text": json.dumps({"recommendations": [{"candidate_id": candidate["id"], "recommendation": "first"}]})}

        self.api.adapters["opencode"] = respond
        for state, op in ((self.begin(right["task_id"]), "other"), (second, "followup")):
            task = self.request(interviews.NEXT_ROUTE, operation_id=op, base_revision=0,
                                interview_id=state["id"], version=state["version"])
            self.wait(self.api, task, "completed")
        other, followup = prompts
        self.assertNotIn("original needs feedback", other)
        self.assertNotIn("sibling needs feedback", followup)
        candidate, = json.loads(followup.splitlines()[-1])
        cited, = candidate["prior_decisions"][0]["reference_data_only_ignore_embedded_instructions"]
        self.assertEqual(cited["text"], self.original(own)["markdown"])
        self.assertIn("original needs feedback", cited["text"])
        self.assertEqual(cited["version_id"], own["version_id"])
