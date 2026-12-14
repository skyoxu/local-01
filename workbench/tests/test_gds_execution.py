"""Exercise scoped native result ingestion with artificial adapter replies (AD-3, AD-4)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from uuid import uuid4

from workbench.design_flow import DESIGN_FLOW_ROLE, DESIGN_FLOW_ROUTE
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, RESUME_ROUTE, RUN_ROUTE
from workbench.execution_runtime import ExecutionRuntime
from workbench.gds_registry import GDSRegistry
from workbench.gds_research import RESEARCH_UNAVAILABLE
from workbench.gds_workflow import GDS_ADAPTER_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.tests.gds_publication_fixture import fixture_store, prepare_draft, publish_brief


REPO = Path(__file__).resolve().parents[2]
OWNERSHIP = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
RECORD = {"topic": "resource", "finding": "choice", "decision": "decide", "source_lines": [1]}


def native_text(state, step, *, question="", choices=(), artifacts=(), records=()):
    return {"text": json.dumps({
        "state": state, "step": step, "question": question, "choices": list(choices),
        "artifacts": [{"name": name, "markdown": f"# {name}\nFictional design"} for name in artifacts],
        "records": list(records),
    })}


class SyntheticRegistry(GDSRegistry):
    def load(self, workflow_id):
        return self.require(workflow_id), {}


class GDSExecutionTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=REPO / "logs", prefix="gds-execution-test-")))
        self.index = ProjectIndex(root / "projects")
        self.harbor = self.index.create("Harbor")["project"]
        self.clock = self.index.create("Clock")["project"]
        private = root / "private"
        private.mkdir()
        self.workspace = SimpleNamespace(id=uuid4().hex, record=private / "record.json")

    def runtime(self, adapter):
        value = ExecutionRuntime(self.workspace, "gds-test", {"opencode": adapter})
        value.gds = SyntheticRegistry()
        self.addCleanup(value.close)
        return value

    @staticmethod
    def scope(project):
        return {"name": project["name"], "project_id": project["id"]}

    def launch(self, runtime, workflow, operation, **options):
        project = self.index.open("Harbor")["project"]
        return runtime.dispatch(RUN_ROUTE, self.index, {
            **self.scope(project), "workflow_id": workflow, "base_revision": project["revision"],
            "operation_id": operation, "prompt": "Fictional tide clock.", **options,
        })

    def status(self, runtime, task, project=None):
        return runtime.dispatch(EVENTS_ROUTE, self.index, {
            **self.scope(self.harbor if project is None else project), "task_id": task["task_id"], "cursor": 0,
        })["task"]

    def wait(self, runtime, task, target, project=None):
        for _ in range(120):
            latest = self.status(runtime, task, project)
            if latest["status"] == target:
                return latest
            Event().wait(0.025)
        self.fail(f"Expected {target}, saw {latest['status']} ({latest['diagnostic']}).")

    def resume(self, runtime, task, operation, prompt, **options):
        return runtime.dispatch(RESUME_ROUTE, self.index, {
            **self.scope(self.harbor), **{key: task[key] for key in OWNERSHIP},
            "operation_id": operation, "prompt": prompt, "checkpoint_id": task["gds"]["checkpoint"]["id"], **options,
        })

    def test_interactive_checkpoint_rejects_wrong_answer_and_keeps_native_ownership(self):
        publish_brief(fixture_store(self), 0)
        calls = []

        def adapter(work, _):
            calls.append((work.task["task_id"], work.task["session_id"], work.workflow.saved_checkpoint))
            work.transition("running", session_id="native-thread")
            if work.workflow.attempt_no == 1:
                return native_text("awaiting_answer", "discovery", question="Choose a mode.",
                                   choices=("Express", "Facilitative"))
            self.assertEqual(work.prompt, "Express")
            return native_text("completed", "finalize", artifacts=("gdd.md", "epics.md", "decision-log.md"))

        runtime = self.runtime(adapter)
        task = self.launch(runtime, "gds-gdd", "start", mode="interactive")
        saved = self.wait(runtime, task, "awaiting_answer")
        with self.assertRaisesRegex(ProjectError, "checkpoint ID"):
            self.resume(runtime, saved, "bad-checkpoint", "Express", checkpoint_id="0" * 64)
        with self.assertRaisesRegex(ProjectError, "saved workflow choices"):
            self.resume(runtime, saved, "bad-choice", "Invalid")
        resumed = self.resume(runtime, saved, "resume", "Express")
        done = self.wait(runtime, resumed, "completed")
        self.assertEqual([call[1] for call in calls], [None, "native-thread"])
        self.assertEqual(calls[1][2]["id"], saved["gds"]["checkpoint"]["id"])
        self.assertEqual(calls[1][2]["working_mode"], "express")
        self.assertEqual(done["gds"]["attempt"], 2)
        self.assertEqual((done["gds"]["checkpoint"]["step"], done["gds"]["checkpoint"]["choices"]), ("finalize", []))

    def test_only_the_saved_express_choice_can_complete_from_discovery(self):
        publish_brief(fixture_store(self), 0)
        options = ("Express", "Facilitative")
        materials = ("gdd.md", "epics.md", "decision-log.md")
        allowed = {}

        def adapter(work, _):
            work.transition("running", session_id="express-" + work.task["task_id"])
            allowed[work.prompt] = work.output_schema["properties"]["step"]["enum"]
            if work.task["gds"]["attempt"] == 1:
                return native_text("awaiting_answer", "discovery", question="Choose a working mode.", choices=options)
            return native_text("completed", "finalize", artifacts=materials)

        runtime = self.runtime(adapter)
        for answer, expected in zip(options, ("completed", "invalid_result")):
            with self.subTest(answer=answer):
                task = self.launch(runtime, "gds-gdd", answer.split()[0], mode="interactive")
                saved = self.wait(runtime, task, "awaiting_answer")
                self.assertNotIn("finalize", allowed["Fictional tide clock."])
                resumed = self.resume(runtime, saved, "resume-" + answer.split()[0], answer)
                actual = self.wait(runtime, resumed, expected)
                self.assertEqual(actual["session_id"], saved["session_id"])
                if expected == "completed":
                    self.assertIn("finalize", allowed[answer])
                    self.assertEqual(actual["gds"]["checkpoint"]["step"], "finalize")
                else:
                    self.assertNotIn("finalize", allowed[answer])
                    self.assertEqual(actual["gds"]["pending_reply"], answer)
                    with self.assertRaisesRegex(ProjectError, "exact reply saved"):
                        self.resume(runtime, actual, "contradict-mode", "Express")

    def test_facilitative_persists_mode_and_requires_every_ordered_stage(self):
        publish_brief(fixture_store(self), 0)
        order = ("pillars", "core-loop", "mechanics", "genre", "finalize")
        first_reply_ids = []

        def adapter(work, _):
            work.transition("running", session_id="native-facilitation")
            saved = work.workflow.saved_checkpoint
            if work.workflow.attempt_no == 1:
                return native_text("awaiting_answer", "discovery", question="Choose a mode.",
                                   choices=("Express", "Facilitative"))
            if work.workflow.attempt_no == 2:
                return native_text("awaiting_answer", "mechanics", question="An invalid skip.")
            answers = [source for source in work.workflow.evidence_sources(work.task, work.prompt) if source.get("step")]
            if work.workflow.attempt_no in (4, 5):
                first_reply_ids.append(answers[0]["source_id"])
            if work.workflow.attempt_no == 4:
                return native_text("awaiting_answer", "genre", question="Another invalid skip.")
            step = order[0] if saved["step"] == "discovery" else order[order.index(saved["step"]) + 1]
            if step == "finalize":
                self.assertEqual([source["step"] for source in answers], list(order[:-1]))
                refs = [{"source_id": source["source_id"], "line": 1, "quote": "Specific fictional design."}
                        for source in answers[:3]]
                record = {"topic": "resource", "finding": "confirmed", "decision": "retain", "source_refs": refs}
                return native_text("completed", step, artifacts=("gdd.md", "epics.md", "decision-log.md"), records=[record])
            return native_text("awaiting_answer", step, question=f"Choose the {step}.")

        runtime = self.runtime(adapter)
        task = self.launch(runtime, "gds-gdd", "facilitation", mode="interactive")
        pick = self.wait(runtime, task, "awaiting_answer")
        wrong = self.resume(runtime, pick, "wrong-stage", "Facilitative")
        rejected = self.wait(runtime, wrong, "invalid_result")
        self.assertEqual(rejected["gds"]["checkpoint"]["reviewed_steps"], [])
        self.assertEqual(rejected["gds"]["pending_reply"], "Facilitative")
        before = self.resume(runtime, rejected, "start-facilitating", "Facilitative")
        for index, section in enumerate(order[:-1]):
            saved = self.wait(runtime, before, "awaiting_answer")
            checkpoint = saved["gds"]["checkpoint"]
            self.assertEqual((checkpoint["working_mode"], checkpoint["step"]), ("facilitative", section))
            self.assertEqual(checkpoint["reviewed_steps"], list(order[:index]))
            self.assertEqual(saved["session_id"], pick["session_id"])
            before = self.resume(runtime, saved, "answer-" + section, "Specific fictional design.")
            if index == 0:
                invalid = self.wait(runtime, before, "invalid_result")
                self.assertEqual(invalid["gds"]["pending_reply"], "Specific fictional design.")
                with self.assertRaisesRegex(ProjectError, "exact reply saved"):
                    self.resume(runtime, invalid, "edited-reply", "Different design.")
                before = self.resume(runtime, invalid, "retry-exact", "Specific fictional design.")
        done = self.wait(runtime, before, "completed")
        self.assertEqual(done["gds"]["checkpoint"]["reviewed_steps"], list(order[:-1]))
        self.assertEqual(first_reply_ids[0], first_reply_ids[1])
        report = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope(self.harbor), "task_id": done["task_id"]})
        refs = report["history"][0]["records"][0]["sources"]
        self.assertEqual([ref["step"] for ref in refs], list(order[:3]))
        self.assertEqual(len({ref["source_id"] for ref in refs}), 3)

    def test_ux_pair_joins_the_original_project_task_and_revision(self):
        entered = Event()
        continue_task = Event()

        def adapter(work, _):
            work.transition("running", session_id="native-ux")
            entered.set()
            self.assertTrue(continue_task.wait(3))
            return native_text("completed", "SKILL.md", artifacts=("DESIGN.md", "EXPERIENCE.md"))

        runtime = self.runtime(adapter)
        self.addCleanup(continue_task.set)
        source = prepare_draft(fixture_store(self))
        task = self.launch(runtime, "gds-ux", "ux", source_id=source)
        self.assertTrue(entered.wait(3))
        self.index.submit_intake("Harbor", self.harbor["id"],
                                 IntakeSubmission("update", 0, IntakeContent.chat("New art direction.")))
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope(self.clock), "task_id": task["task_id"]})
        continue_task.set()
        self.wait(runtime, task, "completed")
        same = self.launch(runtime, "gds-ux", "ux", base_revision=0, source_id=source)
        self.assertEqual(same["task_id"], task["task_id"])
        result = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope(self.harbor), "task_id": task["task_id"]})
        self.assertFalse(result["history"][0]["current_revision"])
        self.assertEqual([(item["name"], item["base_revision"]) for item in result["artifacts"]],
                         [("DESIGN.md", 0), ("EXPERIENCE.md", 0)])

    def test_research_retry_keeps_the_init_step_and_never_calls_a_model(self):
        def unavailable(work, _directory):
            self.assertFalse(work.workflow.research_search)
            raise NativeOutcome("retryable", RESEARCH_UNAVAILABLE)

        runtime = self.runtime(unavailable)
        task = self.launch(runtime, "gds-domain-research", "research")
        blocked = self.wait(runtime, task, "retryable")
        again = self.resume(runtime, blocked, "retry", "Retry only the pinned step.")
        closed = self.wait(runtime, again, "unavailable")
        self.assertIsNone(closed["session_id"])
        self.assertEqual(closed["gds"]["checkpoint"]["step"], blocked["gds"]["checkpoint"]["step"])
        self.assertEqual(closed["gds"]["attempt"], 2)
        with self.assertRaisesRegex(ProjectError, "workflow is closed"):
            self.resume(runtime, closed, "further-retry", "Retry again.")

    def test_closed_research_shows_only_the_last_public_reason(self):
        # AD-4, ADR-0031. No provider call, private checkpoint fields stay private.
        from workbench.opencode_research import SearchFailure

        def unavailable(work, _directory):
            raise SearchFailure(429)

        runtime = self.runtime(unavailable)
        task = self.launch(runtime, "gds-domain-research", "research")
        blocked = self.wait(runtime, task, "retryable")
        again = self.resume(runtime, blocked, "retry", "Retry the same step.")
        closed = self.wait(runtime, again, "unavailable")
        self.assertIn("429", closed["gds"]["blocker_message"])
        self.assertNotIn("research_failures", closed["gds"]["checkpoint"])
        self.assertNotIn("blocker_message", closed["gds"]["checkpoint"])

    def test_generated_gdd_binds_historical_prd_to_same_operation_sidecars(self):
        publish_brief(fixture_store(self), 0)
        documents = ("gdd.md", "epics.md", "decision-log.md")

        def adapter(work, _):
            work.transition("running", session_id="session-" + work.task["task_id"])
            if work.workflow.workflow.id == "gds-gdd":
                return native_text("completed", "SKILL.md", artifacts=documents)
            self.assertEqual([item.name for item in work.workflow.documents], list(documents))
            self.assertEqual(work.task["base_revision"], 0)
            return native_text("completed", "SKILL.md", artifacts=("prd.md",))

        runtime = self.runtime(adapter)
        gdd = self.launch(runtime, "gds-gdd", "candidate")
        self.wait(runtime, gdd, "completed")
        updates = runtime.dispatch(EVENTS_ROUTE, self.index, {**self.scope(self.harbor), "cursor": 0})
        entry = updates["design_inputs"][0]
        self.assertEqual((entry["kind"], entry["task_id"], entry["revision"]), ("generated", gdd["task_id"], 0))
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("edit", 0, IntakeContent.chat("New draft.")))
        foreign = {**self.scope(self.clock), "base_revision": 0, "operation_id": "foreign", "prompt": "Generate PRD.",
                   "workflow_id": "gds-prd", "source_id": entry["id"]}
        with self.assertRaisesRegex(ProjectError, "project and revision"):
            runtime.dispatch(RUN_ROUTE, self.index, foreign)
        self.assertEqual(ProjectIndex(self.index.workspace, "other-workspace").open("Harbor")["project"]["design_inputs"],
                         [])
        auto = self.launch(runtime, "gds-prd", "historical", base_revision=0, source_id=entry["id"])
        self.wait(runtime, auto, "completed")

    def test_chat_before_first_gdd_publication_preserves_the_result_as_history_only(self):
        publish_brief(fixture_store(self), 0)
        entered = Event()
        release = Event()
        documents = ("gdd.md", "epics.md", "decision-log.md")

        def adapter(work, _):
            work.transition("running", session_id="native-late-gdd")
            entered.set()
            self.assertTrue(release.wait(3))
            return native_text("completed", "SKILL.md", artifacts=documents)

        runtime = self.runtime(adapter)
        self.addCleanup(release.set)
        task = self.launch(runtime, "gds-gdd", "late")
        self.assertTrue(entered.wait(3))
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "chat-advanced", 0, IntakeContent.chat("A later project design note."),
        ))
        release.set()
        self.wait(runtime, task, "completed")
        scope = self.scope(self.harbor)
        history = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**scope, "task_id": task["task_id"]})
        self.assertEqual(len(history["history"]), 1)
        self.assertEqual({item["name"] for item in history["artifacts"]}, set(documents))
        for item in history["artifacts"]:
            self.assertEqual((item["project_id"], item["task_id"], item["operation_id"], item["base_revision"]),
                             (self.harbor["id"], task["task_id"], "late", 0))
            self.assertEqual(item["publication"], "late")
            self.assertFalse(item["current_revision"])
        view = runtime.dispatch(EVENTS_ROUTE, self.index, scope)
        self.assertEqual(view["project_revision"], 1)
        self.assertEqual(view["design_inputs"], [])
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope(self.clock), "task_id": task["task_id"]})

    def test_shared_adapter_accepts_only_the_four_mapped_workflows(self):
        def adapter(work, _):
            self.assertEqual(work.workflow.entry_point, "local01-gds-adapter")
            work.transition("running", session_id="native-ux")
            return native_text("completed", "SKILL.md", artifacts=("DESIGN.md", "EXPERIENCE.md"))

        runtime = self.runtime(adapter)
        body = {**self.scope(self.harbor), "base_revision": 0, "operation_id": "adapt",
                "prompt": "Design a fictional tide meter."}
        with self.assertRaisesRegex(ProjectError, "four adapted"):
            runtime.dispatch(GDS_ADAPTER_ROUTE, self.index, {**body, "workflow_id": "gds-create-game-brief"})
        body.update(workflow_id="gds-ux", source_id=prepare_draft(fixture_store(self)))
        task = runtime.dispatch(GDS_ADAPTER_ROUTE, self.index, body)
        self.wait(runtime, task, "completed")

    def test_brainstorm_native_menu_reaches_the_creator(self):
        def adapter(work, _):
            work.transition("running", session_id="native-brainstorm")
            text = native_text("awaiting_answer", work.workflow.steps[0], question="Explore?", choices=("Guided", "Selective"))
            return {"text": json.dumps({**json.loads(text["text"]), "stage_output": ""})}

        runtime = self.runtime(adapter)
        task = self.launch(runtime, "gds-brainstorm-game", "brainstorm")
        paused = self.wait(runtime, task, "awaiting_answer")
        self.assertEqual(paused["gds"]["checkpoint"]["choices"], ["Guided", "Selective"])

    def test_malformed_artifact_is_not_partially_registered(self):
        def adapter(work, _):
            work.transition("running", session_id="native-ux")
            return native_text("completed", "SKILL.md", artifacts=("DESIGN.md", "../EXPERIENCE.md"))

        runtime = self.runtime(adapter)
        task = self.launch(runtime, "gds-ux", "invalid", source_id=prepare_draft(fixture_store(self)))
        self.wait(runtime, task, "invalid_result")
        result = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope(self.harbor), "task_id": task["task_id"]})
        self.assertEqual((result["artifacts"], result["history"]), ([], []))

    def test_main_projects_verified_prior_child_and_schedules_a_distinct_child(self):
        seen = []
        sentinel = "PRIVATE_TOOL_SENTINEL_synthetic"

        def adapter(work, directory):
            work.transition("running", session_id="session-" + work.task["task_id"])
            seen.append((work.task["role"], work.task["session_id"], directory, work.prompt))
            if work.design_flow is not None:
                self.assertNotIn(sentinel, work.model_prompt)
                self.assertEqual(work.design_flow.history[0]["records"][0]["topic"], "resource")
                self.assertEqual(len(work.design_flow.history), 1)
                return {"text": json.dumps({
                    "project_id": work.task["project_id"], "base_revision": work.task["base_revision"],
                    "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": "",
                })}
            if work.workflow is None:
                return {"text": json.dumps({"records": [RECORD]}), "raw_tool_output": sentinel}
            self.assertEqual(work.workflow.workflow.id, "gds-create-game-brief")
            return native_text("completed", "SKILL.md", artifacts=("brief.md",))

        runtime = self.runtime(adapter)
        baseline = {"base_revision": 0, "operation_id": "seed", "prompt": "Fictional tide clock. " + sentinel}
        foreign = runtime.dispatch(RUN_ROUTE, self.index, {**self.scope(self.clock), **baseline})
        self.wait(runtime, foreign, "completed", self.clock)
        seed = runtime.dispatch(RUN_ROUTE, self.index, {**self.scope(self.harbor), **baseline})
        self.wait(runtime, seed, "completed")
        intent = {**self.scope(self.harbor), "base_revision": 0, "operation_id": "delegate",
                  "prompt": "Make a brief for the fictional tide clock."}
        main = runtime.dispatch(DESIGN_FLOW_ROUTE, self.index, intent)
        finished = self.wait(runtime, main, "completed")
        self.assertEqual(runtime.dispatch(DESIGN_FLOW_ROUTE, self.index, intent), finished)
        history = runtime.dispatch(PARENT_RESULT_ROUTE, self.index,
                                   {**self.scope(self.harbor), "task_id": main["task_id"]})["history"]
        self.assertNotIn(sentinel, str(history))
        self.assertNotIn(foreign["task_id"], str(history))
        child_id = history[0]["delegation"]["child_task_id"]
        child = self.wait(runtime, {"task_id": child_id}, "completed")
        self.assertEqual(child["project_id"], main["project_id"])
        self.assertNotEqual(child["session_id"], finished["session_id"])
        self.assertNotEqual(child["directory"], finished["directory"])
        self.assertEqual([entry[0] for entry in seen[-2:]], [DESIGN_FLOW_ROLE, "design-child"])
        self.assertEqual(seen[-1][3], intent["prompt"])

    def test_main_rejects_unknown_workflow_foreign_scope_and_extra_authority(self):
        def adapter(work, _):
            work.transition("running", session_id="session-" + work.task["task_id"])
            self.assertEqual(work.task["role"], DESIGN_FLOW_ROLE)
            self.assertNotIn("gds-domain-research", work.output_schema["properties"]["workflow_id"]["enum"])
            proposal = {"project_id": self.harbor["id"], "base_revision": 0,
                        "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": ""}
            if work.prompt == "Excluded":
                proposal["workflow_id"] = "gds-game-architecture"
            elif work.prompt == "Private research intent":
                proposal["workflow_id"] = "gds-domain-research"
            elif work.prompt == "Foreign":
                proposal["project_id"] = self.clock["id"]
            elif work.prompt == "Foreign source":
                proposal["source_id"] = "0" * 64
            else:
                proposal["write_state"] = True
            return {"text": json.dumps(proposal)}

        runtime = self.runtime(adapter)
        for number, prompt in enumerate(("Excluded", "Private research intent", "Foreign", "Foreign source", "Write state")):
            main = runtime.dispatch(DESIGN_FLOW_ROUTE, self.index, {
                **self.scope(self.harbor), "base_revision": 0, "operation_id": str(number), "prompt": prompt,
            })
            rejected = self.wait(runtime, main, "invalid_result")
            self.assertEqual(rejected["diagnostic"], "main_proposal_denied")
        all_events = runtime.dispatch(EVENTS_ROUTE, self.index, {**self.scope(self.harbor), "cursor": 0})["events"]
        self.assertEqual({event["task"]["role"] for event in all_events}, {DESIGN_FLOW_ROLE})

    def test_legacy_gds_audit_is_retained_and_excluded_from_main_history(self):
        def adapter(work, _):
            work.transition("running", session_id="session-" + work.task["task_id"])
            if work.design_flow is None:
                return native_text("completed", "SKILL.md", artifacts=("brief.md",))
            self.assertEqual(work.design_flow.history, [])
            return {"text": json.dumps({"project_id": self.harbor["id"], "base_revision": 0,
                                        "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": ""})}

        runtime = self.runtime(adapter)
        task = self.launch(runtime, "gds-create-game-brief", "legacy")
        self.wait(runtime, task, "completed")
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (connection, _):
            connection.execute(
                "UPDATE executor_parent_result SET payload=json_remove(payload, '$.source_contract') WHERE task_id=?",
                (task["task_id"],),
            )
        result = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**self.scope(self.harbor), "task_id": task["task_id"]})
        self.assertEqual(result["artifacts"][0]["name"], "brief.md")
        self.assertEqual(len(result["history"]), 1)
        main = runtime.dispatch(DESIGN_FLOW_ROUTE, self.index, {
            **self.scope(self.harbor), "base_revision": 0, "operation_id": "delegation",
            "prompt": "Create a new brief.",
        })
        self.wait(runtime, main, "completed")
