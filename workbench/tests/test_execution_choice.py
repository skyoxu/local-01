"""Keep stale optional work in its original project history (ADR-0011, ADR-0031)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench.design_flow import DESIGN_FLOW_ROLE
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.gds_registry import GDSRegistry
from workbench.gds_workflow import WorkflowRequest, checkpoint
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.project_options import RESEARCH_ID, request
from workbench.projects import ProjectIndex


class ChoiceWindowTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "logs")))
        self.index = ProjectIndex(root / "projects", "choice-windows")
        self.harbor = self.index.create("Harbor")["project"]
        self.clock = self.index.create("Clock")["project"]
        self.scope = {"name": "Harbor", "project_id": self.harbor["id"]}
        self.store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.index.workspace_id, root, "fixture")

    def action(self, action, generation):
        return request(self.index, {**self.scope, "scope": "research", "action": action,
                                    "operation_id": f"{action}-{generation}", "generation": generation})

    @staticmethod
    def new_research(operation, revision=0, prompt="Public research subject."):
        return ExecutionIntent(operation, prompt, revision, None, WorkflowRequest(RESEARCH_ID, "create", None))

    def job(self, intent):
        task, created = self.store.register(intent)
        self.assertTrue(created)
        return task

    def read(self, task=None):
        return self.store.read({**self.scope, "cursor": 0, **({"task_id": task["task_id"]} if task else {})})

    def parent(self, task):
        return self.store.parent_history({**self.scope, "task_id": task["task_id"]})

    def test_skip_then_restart_retires_queued_work_without_starting_it(self):
        old = self.new_research("queued-before-skip")
        task = self.job(old)
        self.action("skip", 0)
        self.action("restart", 1)
        old_state = self.store.start(task)
        self.assertEqual(old_state["status"], "paused")
        self.assertEqual(old_state["diagnostic"], "option_superseded")
        self.assertFalse(self.read(task)["task"]["option_current"])
        self.assertFalse(self.read(task)["option_state"]["research_task"]["current"])
        duplicate, registered = self.store.register(old)
        self.assertFalse(registered)
        self.assertEqual(duplicate["task_id"], task["task_id"])
        with self.assertRaises(ProjectError) as caught:
            self.store.register(self.new_research(old.operation_id, prompt="Different public input."))
        self.assertEqual(caught.exception.code, "operation_conflict")
        fresh = self.job(self.new_research("queued-after-restart"))
        self.assertEqual(self.store.start(fresh)["status"], "starting")
        self.assertEqual(self.read(fresh)["task"]["choice_window"]["generation"], 2)
        self.assertTrue(self.read(fresh)["task"]["option_current"])

    def test_slow_checkpoint_and_artifact_remain_readable_without_becoming_current(self):
        old = self.job(self.new_research("slow-turn"))
        self.store.start(old)
        task = self.store.transition(old, "running", session_id="synthetic-existing-thread")
        self.action("skip", 0)
        self.action("restart", 1)
        reply = checkpoint(task["task_id"], task["operation_id"], "domain-steps/step-01-init.md",
                           "Historical question.", ("Continue",))
        returned = self.store.save_checkpoint(task, "awaiting_answer", None, reply)
        read = self.read(task)
        self.assertEqual(read["task"]["status"], "awaiting_answer")
        self.assertFalse(read["task"]["option_current"])
        self.assertEqual(read["task"]["gds"]["checkpoint"]["question"], "Historical question.")
        ownership = tuple(returned[key] for key in ("workspace_id", "task_id", "role", "executor", "directory", "session_id"))
        with self.assertRaises(ProjectError) as caught:
            self.store.register(ExecutionIntent("old-answer", "Continue", None, ownership, checkpoint_id=reply["id"]))
        self.assertEqual(caught.exception.code, "option_superseded")
        result = {"result_id": "fixture-finished-old-report", "base_revision": 0, "record_count": 0, "records": [],
                  "source_contract": 1, "workflow_step": "domain-steps/step-06-research-synthesis.md"}
        self.store.complete(returned, result, (("domain-research.md", "# Historical report\nKept for the original project."),))
        output = self.parent(task)
        self.assertEqual(output["status"], "completed")
        self.assertEqual(output["research_topic"], "Public research subject.")
        self.assertFalse(output["history"][0]["current_revision"])
        self.assertFalse(output["artifacts"][0]["current_revision"])
        self.assertIn("Kept for the original project.", output["artifacts"][0]["markdown"])
        main = self.job(ExecutionIntent("next-main", "Plan the next draft.", 0, None, role=DESIGN_FLOW_ROLE))
        self.assertEqual(self.store.load_design_flow(main, GDSRegistry.routes()).history, [])
        other = ExecutionStore(self.index, "Clock", self.clock["id"], self.index.workspace_id,
                               self.store.private_root, self.store.worker_id)
        with self.assertRaises(ProjectError) as caught:
            other.parent_history({"name": "Clock", "project_id": self.clock["id"], "task_id": task["task_id"]})
        self.assertEqual(caught.exception.code, "unknown_task")

    def test_edit_marks_prior_task_on_the_same_choice_historical(self):
        task = self.job(self.new_research("earlier-revision"))
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "new-gdd", 0, IntakeContent.txt("current.txt", b"# Updated GDD"),
        ))
        snapshot = self.read(task)
        self.assertEqual(snapshot["project_revision"], 1)
        self.assertEqual(snapshot["option_state"]["choices"]["research"]["generation"], 0)
        self.assertFalse(snapshot["task"]["option_current"])
        self.assertEqual(snapshot["task"]["choice_window"]["revision"], 0)


if __name__ == "__main__":
    unittest.main()
