"""Test native JIT stages, exact Continue, and safe legacy recovery (AD-3, AD-4)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench import gds_execution_state, gds_stage_sequence as stages
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.gds_registry import GDSRegistry
from workbench.gds_workflow import WorkflowRun, checkpoint
from workbench.native import NativeOutcome
from workbench.projects import ProjectIndex
from workbench.tests.gds_publication_fixture import prepare_draft


TASK = {"workspace_id": "workspace", "project_id": "project", "task_id": "task",
        "operation_id": "attempt", "base_revision": 1, "gds": {"source_id": None}}


def empty_saved(step):
    return {"id": "checkpoint", "step": step, "question": "", "choices": []}


class NativeStageTests(unittest.TestCase):
    def test_only_current_step_and_narrative_continuation_are_in_scope(self):
        for workflow_id, count in (("gds-brainstorm-game", 4), ("gds-create-narrative", 11)):
            steps = stages.native_steps(workflow_id)
            self.assertEqual(len(steps), count)
            files = {step: f"Exact instruction for {step}".encode("utf-8") for step in steps}
            files.update({"customize.toml": b"[workflow]\n", "steps/step-01b-continue.md": b"Exact continuation"})
            saved = empty_saved("SKILL.md")
            for index, step in enumerate(steps):
                with self.subTest(workflow=workflow_id, step=step):
                    work = WorkflowRun(GDSRegistry.require(workflow_id), files, "create", "Fictional puzzle.", (), saved, index + 1)
                    self.assertEqual(work.steps, (step,))
                    selected = work.instructions()
                    self.assertEqual(selected[step], files[step].decode())
                    self.assertFalse(any(future in selected for future in steps[index + 1:]))
                    self.assertEqual("steps/step-01b-continue.md" in selected,
                                     workflow_id == "gds-create-narrative" and index > 0)
                    self.assertNotIn("completed", work.schema("answer")["properties"]["state"]["enum"])
                    if index == count - 1:
                        break
                    pending = {**saved, "step": step, "question": "Approve this section?", "choices": ["C", "No"]}
                    pending.update(stages.checkpoint_metadata(workflow_id, saved, "awaiting_answer", ["C", "No"],
                                                              "Private stage draft."))
                    self.assertIsNone(stages.approved_transition(workflow_id, pending, "Not C"))
                    self.assertIsNone(stages.approved_transition(workflow_id, pending, "No"))
                    next_step, context = stages.approved_transition(workflow_id, pending, "C")
                    self.assertEqual(next_step, steps[index + 1])
                    self.assertEqual([item["step"] for item in context["approved_sections"]], list(steps[:index + 1]))
                    saved = {**empty_saved(next_step), **context}

    def test_brainstorm_ideation_retains_its_two_scoped_native_actions(self):
        workflow = "gds-brainstorm-game"
        first, second, ideation, final = stages.native_steps(workflow)
        choices = ["Keep exploring current technique", "Continue to Organization"]
        saved = {**empty_saved(ideation), "choices": choices,
                 "approved_sections": [{"step": step, "markdown": "Approved"} for step in (first, second)]}
        saved.update(stages.checkpoint_metadata(workflow, saved, "awaiting_answer", choices, "Ideation draft."))
        self.assertIsNone(stages.approved_transition(workflow, saved, choices[0]))
        next_step, progress = stages.approved_transition(workflow, saved, choices[1])
        self.assertEqual(next_step, final)
        self.assertEqual(progress["approved_sections"][-1], {"step": ideation, "markdown": "Ideation draft."})

    def test_rejects_premature_final_and_out_of_scope_menus(self):
        workflow = GDSRegistry.require("gds-brainstorm-game")
        first, second, *_ = stages.native_steps(workflow.id)
        work = WorkflowRun(workflow, {}, "create", "Fictional puzzle.", (), empty_saved(first), 1)
        base = {"state": "completed", "step": first, "question": "", "choices": [], "stage_output": "",
                "artifacts": [{"name": "brainstorming-session.md", "markdown": "Premature"}], "records": []}
        for wrong in (base, {**base, "step": second}, {**base, "state": "awaiting_answer", "question": "Try an add-on?",
                       "choices": ["A — Advanced Elicitation"], "artifacts": []}):
            with self.subTest(wrong=wrong), self.assertRaises(NativeOutcome):
                work.parse_result(TASK, "answer", json.dumps(wrong))

    def test_approved_current_native_step_is_committed_before_resume(self):
        base = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=base, prefix="gds-staged-sequence-test-")))
        index = ProjectIndex(root / "projects")
        project = index.create("Fixture")["project"]
        store = ExecutionStore(index, project["name"], project["id"], "workspace", root / "private", "worker")
        scope = {"name": project["name"], "project_id": project["id"]}
        request = {**scope, "base_revision": 0, "operation_id": "initial", "prompt": "Fictional puzzle.",
                   "workflow_id": "gds-create-narrative", "source_id": prepare_draft(store)}
        card, _ = store.register(ExecutionIntent.from_payload(request, resume=False))
        first, second, *_ = stages.native_steps(request["workflow_id"])
        self.assertEqual(card["gds"]["checkpoint"]["step"], first)
        card = store.transition(card, "running", session_id="fixture-session")
        metadata = stages.checkpoint_metadata(request["workflow_id"], empty_saved(first), "awaiting_answer",
                                              ["C", "No"], "Private approved draft.")
        point = checkpoint(card["task_id"], "initial", first, "Continue?", ["C", "No"], metadata=metadata)
        saved = store.save_checkpoint(card, "awaiting_answer", None, point)
        self.assertEqual(saved["gds"]["stage_draft"], "Private approved draft.")
        owner = {field: saved[field] for field in ("workspace_id", "task_id", "role", "executor", "directory", "session_id")}
        body = {**scope, **owner, "operation_id": "approval", "prompt": "C", "checkpoint_id": point["id"]}
        resumed, registered = store.register(ExecutionIntent.from_payload(body, resume=True))
        self.assertTrue(registered)
        self.assertEqual(resumed["session_id"], saved["session_id"])
        self.assertEqual(resumed["gds"]["checkpoint"]["step"], second)
        self.assertEqual(resumed["gds"]["checkpoint"]["completed_steps"], [first])
        self.assertNotIn("Private approved draft.", str(resumed))

    def test_final_review_preview_stays_pending_and_out_of_main_history(self):
        base = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=base, prefix="gds-final-review-test-")))
        index = ProjectIndex(root / "projects")
        project = index.create("Fixture")["project"]
        store = ExecutionStore(index, project["name"], project["id"], "workspace", root / "private", "worker")
        scope = {"name": project["name"], "project_id": project["id"]}
        request = {**scope, "base_revision": 0, "operation_id": "review", "prompt": "Fictional puzzle."}
        workflow = GDSRegistry.require("gds-brainstorm-game")
        steps = stages.native_steps(workflow.id)
        approved = [{"step": step, "markdown": "Approved"} for step in steps[:-1]]
        card, _ = store.register(ExecutionIntent.from_payload({**request, "workflow_id": workflow.id}, resume=False))
        card = store.transition(card, "running", session_id="fixture-session")
        point = checkpoint(card["task_id"], "review", steps[-1], "Which part should we review?", ["Full Document"],
                           metadata={"approved_sections": approved})
        card = store.save_checkpoint(card, "awaiting_answer", None, point)

        def resume(card, operation, reply):
            ownership = {key: card[key] for key in ("workspace_id", "task_id", "role", "executor", "directory", "session_id")}
            payload = {**scope, **ownership, "operation_id": operation, "prompt": reply,
                       "checkpoint_id": card["gds"]["checkpoint"]["id"]}
            resumed, registered = store.register(ExecutionIntent.from_payload(payload, resume=True))
            self.assertTrue(registered)
            with index.project_transaction(project["name"], project["id"]) as (connection, _):
                saved = json.loads(gds_execution_state.read(connection, store.scope, resumed["task_id"])["checkpoint"])
            return resumed, saved

        card, saved = resume(card, "full-preview", "all")
        card = store.transition(card, "running")
        work = WorkflowRun(workflow, {}, "create", request["prompt"], (), saved, 2)
        body = "# Private full document\n" + "Reviewable synthetic notes.\n" * 350
        header = "---\ntitle: Lantern Tide\n"
        document = header + "stepsCompleted: [1, 2, 3]\nstatus: 'in-progress'\n---\n" + body
        native = {"state": "awaiting_answer", "step": steps[-1], "question": "Finish the review?",
                  "choices": ["Review the brainstorming results", "Exit workflow"], "stage_output": document,
                  "artifacts": [], "records": []}
        self.assertNotIn("completed", work.schema("all")["properties"]["state"]["enum"])
        for wrong in ({"stage_output": ""}, {"stage_output": "海" * 10923},
                      {"choices": ["Review the brainstorming results"]},
                      {"choices": ["Start Game Brief workflow", "Exit workflow"]}):
            with self.subTest(fields=list(wrong)), self.assertRaises(NativeOutcome):
                work.parse_result(card, "all", json.dumps({**native, **wrong}))
        state, point, materials = work.parse_result(card, "all", json.dumps(native))
        self.assertEqual(materials, ())
        visible = store.save_checkpoint(card, state, None, point)
        self.assertEqual(visible["gds"]["stage_review"], document)
        self.assertNotIn("stage_draft", visible["gds"])
        self.assertNotIn("review_preview", visible["gds"]["checkpoint"])
        self.assertNotIn("reviewed_document", visible["gds"]["checkpoint"])
        self.assertEqual(visible["gds"]["checkpoint"]["completed_steps"], list(steps[:-1]))
        self.assertEqual(store.parent_history({**scope, "task_id": card["task_id"]})["artifacts"], [])
        main, _ = store.register(ExecutionIntent.from_payload({**request, "operation_id": "main"}, resume=False, main=True))
        self.assertEqual(store.load_design_flow(main, ()).history, [])
        self.assertIsNone(stages.approved_transition(workflow.id, point, "Exit workflow"))
        card, saved = resume(visible, "finish", "Exit workflow")
        finishing = WorkflowRun(workflow, {}, "create", request["prompt"], (), saved, 3)
        artifact = {"name": "brainstorming-session.md",
                    "markdown": header + 'stepsCompleted:\n  - 1\n  - 2\n  - 3\n  - 4\nstatus: "complete"\n---\n' + body}
        final = {**native, "state": "completed", "question": "", "choices": [], "stage_output": "", "artifacts": [artifact]}
        for change in (artifact["markdown"] + "Changes after review.", artifact["markdown"].replace("Lantern Tide", "Changed title")):
            changed = {**final, "artifacts": [{**artifact, "markdown": change}]}
            with self.assertRaises(NativeOutcome):
                finishing.parse_result(card, "Exit workflow", json.dumps(changed))
        self.assertEqual(store.parent_history({**scope, "task_id": card["task_id"]})["artifacts"], [])
        state, projection, materials = finishing.parse_result(card, "Exit workflow", json.dumps(final))
        self.assertEqual(state, "completed")
        self.assertEqual(projection["completed_steps"], list(steps))
        self.assertEqual(materials, ((artifact["name"], artifact["markdown"]),))
        self.assertNotIn("review_preview", projection)

    def test_final_entry_requires_a_saved_reply_but_narrative_references_can_finish(self):
        workflow = GDSRegistry.require("gds-create-narrative")
        steps = stages.native_steps(workflow.id)
        saved = {**empty_saved(steps[-1]), "approved_sections": [{"step": step, "markdown": "OK"} for step in steps[:-1]],
                 "pending_reply": "Continue"}
        final = {"state": "completed", "step": steps[-1], "question": "", "choices": [], "stage_output": "",
                 "artifacts": [{"name": "narrative-design.md", "markdown": "# Original story"}], "records": []}
        entered = WorkflowRun(workflow, {}, "create", "Original story.", (), saved, 3)
        with self.assertRaises(NativeOutcome):
            entered.parse_result(TASK, "Continue", json.dumps(final))
        answered = {**saved, "question": "Do you have any references?", "pending_reply": "None", "final_answered": True}
        work = WorkflowRun(workflow, {}, "create", "Original story.", (), answered, 4)
        self.assertEqual(work.parse_result(TASK, "None", json.dumps(final))[0], "completed")
        with self.assertRaises(NativeOutcome):
            work.parse_result(TASK, "Not the saved answer", json.dumps(final))
        for section in ("Characters", "Story Beats"):
            review = {**answered, "question": "Which section?", "choices": [section], "pending_reply": section}
            work = WorkflowRun(workflow, {}, "create", "Original story.", (), review, 4)
            with self.assertRaises(NativeOutcome):
                work.parse_result(TASK, section, json.dumps(final))

    def test_abridged_and_revised_full_previews(self):
        workflow = "gds-brainstorm-game"
        steps = stages.native_steps(workflow)
        saved = {**empty_saved(steps[-1]), "choices": ["Full Document"],
                 "approved_sections": [{"step": step, "markdown": "OK"} for step in steps[:-1]]}
        preview = stages.checkpoint_metadata(workflow, saved, "awaiting_answer", ["Exit workflow"],
                                             "[Abridged preview]\nThis is a summary.", creator_input="all")
        self.assertNotIn("reviewed_document", preview)
        stages.verify_reviewed_document(preview, "# Different from the partial view")
        revised = stages.checkpoint_metadata(workflow, {**saved, "reviewed_document": "# Old"}, "awaiting_answer",
                                             ["Exit workflow"], "# Revised", creator_input="Full Document")
        stages.verify_reviewed_document(revised, "# Revised")
        with self.assertRaises(ValueError):
            stages.verify_reviewed_document(revised, "# Old")

    def test_final_narrative_review_offers_all_pinned_sections_and_safe_exit(self):
        workflow = GDSRegistry.require("gds-create-narrative")
        steps = stages.native_steps(workflow.id)
        approved = [{"step": step, "markdown": "Approved"} for step in steps[:-1]]
        saved = {**empty_saved(steps[-1]), "question": "Review or exit?", "approved_sections": approved,
                 "choices": ["Review the narrative document", "Exit workflow"]}
        all_choices = ["Story Foundation", "Story Beats", "Characters", "World Building", "Dialogue",
                       "Environmental Storytelling", "Narrative Delivery", "Gameplay Integration", "Production Planning",
                       "Full Document", "Exit workflow"]
        work = WorkflowRun(workflow, {}, "create", "Fictional story.", (), saved, 3)
        response = {"state": "awaiting_answer", "step": steps[-1], "question": "Which section?", "stage_output": "",
                    "choices": all_choices, "artifacts": [], "records": []}
        for choices in (all_choices, all_choices[:9]):
            _, point, _ = work.parse_result(TASK, "Review the narrative document", json.dumps({**response, "choices": choices}))
            self.assertEqual(point["choices"], all_choices)
        for disallowed in ("Technical Architecture", "Start Architecture workflow", "Review with Team", "Create Script/Screenplay"):
            with self.subTest(choice=disallowed), self.assertRaises(NativeOutcome):
                work.parse_result(TASK, "Review the narrative document", json.dumps({**response, "choices": [disallowed]}))
        review = WorkflowRun(workflow, {}, "create", "Fictional story.", (), point, 4)
        for section in all_choices[:-1]:
            with self.subTest(section=section):
                with self.assertRaises(NativeOutcome):
                    review.parse_result(TASK, section, json.dumps(response))
                preview = {**response, "question": "Finish?", "choices": ["Exit workflow"], "stage_output": "# Requested text"}
                _, visible, materials = review.parse_result(TASK, section, json.dumps(preview))
                self.assertEqual(visible["review_preview"], "# Requested text")
                self.assertEqual(materials, ())
        other = {**saved, "step": steps[-2], "approved_sections": approved[:-1]}
        work = WorkflowRun(workflow, {}, "create", "Fictional story.", (), other, 3)
        with self.assertRaises(NativeOutcome):
            work.parse_result(TASK, "C", json.dumps({**response, "step": steps[-2]}))
