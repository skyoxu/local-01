"""Project choice persistence and research gating (ADR-0011, ADR-0031)."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from workbench.execution import EVENTS_ROUTE, RUN_ROUTE
from workbench.execution_runtime import ExecutionRuntime
from workbench.gds_workflow import GDS_ADAPTER_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.project_options import RESEARCH_ID, history_request, request
from workbench.projects import ProjectIndex


class ResearchOptionsTests(unittest.TestCase):
    def setUp(self):
        repo_logs = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=repo_logs, prefix="test-research-options-")))
        self.index = ProjectIndex(root / "projects", "test-workspace")
        self.workspace = SimpleNamespace(id=self.index.workspace_id, record=root / "private" / "instance.json")
        self.harbor = self.index.create("Harbor", skip_research=True)["project"]
        self.clock = self.index.create("Clock")["project"]
        self.scope = {"name": self.harbor["name"], "project_id": self.harbor["id"]}

    def choose(self, action, operation, generation, **additional):
        return request(self.index, {**self.scope, "scope": "research", "action": action,
                                    "operation_id": operation, "generation": generation, **additional})

    def test_persists_independently_after_edit_and_reopen(self):
        self.assertEqual(self.harbor["option_state"]["choices"]["research"], {"choice": "skipped", "generation": 1})
        scope_a = self.scope
        self.index.submit_intake("Harbor", scope_a["project_id"],
                                 IntakeSubmission("edit", 0, IntakeContent.chat("A revised game idea.")))
        self.index.set_executor("Harbor", scope_a["project_id"], "codex")
        reopened = ProjectIndex(self.index.workspace, self.index.workspace_id).open("Harbor")["project"]
        self.assertEqual((reopened["revision"], reopened["options"]["research"], reopened["options"]["executor"]),
                         (1, "skipped", "codex"))
        self.assertEqual(reopened["option_state"]["history"][0]["action"], "skip")
        self.assertEqual(self.index.create("Clock", skip_research=True)["project"]["options"]["research"], "undecided")

    def test_explicit_start_is_a_durable_creation_choice(self):
        begun = self.index.create("Started", start_research=True)["project"]
        scoped = {"name": "Started", "project_id": begun["id"]}
        self.assertEqual(begun["option_state"]["choices"]["research"], {"choice": "enabled", "generation": 1})
        self.assertEqual(request(self.index, scoped)["history"][0]["action"], "start")
        self.assertNotIn("research_task", request(self.index, scoped))
        duplicate = self.index.create("Started", skip_research=True)["project"]
        self.assertEqual(duplicate["option_state"], begun["option_state"])
        with self.assertRaises(ProjectError) as caught:
            self.index.create("Invalid", start_research=True, skip_research=True)
        self.assertEqual(caught.exception.code, "invalid_option")

    def test_stable_receipts_conflicts_and_scope(self):
        first = self.choose("restart", "resume-research", 1)
        self.choose("skip", "pause-research", 2)
        self.assertEqual(self.choose("restart", "resume-research", 1), first)
        self.assertEqual(request(self.index, self.scope)["choices"]["research"], {"choice": "skipped", "generation": 3})
        for expected, action, operation, generation, changes in (
            ("option_changed", "restart", "old-ui", 1, {}),
            ("operation_conflict", "skip", "resume-research", 1, {}),
            ("project_changed", "restart", "different-project", 0, {"project_id": self.clock["id"]}),
            ("invalid_option", "restart", "invalid-generation", True, {}),
        ):
            with self.subTest(expected=expected), self.assertRaises(ProjectError) as caught:
                self.choose(action, operation, generation, **changes)
            self.assertEqual(caught.exception.code, expected)

    def test_old_receipts_page_and_lookup_without_loosening_collisions(self):
        original = self.choose("restart", "original", 1)
        for step in range(65):
            action = "skip" if step % 2 == 0 else "restart"
            self.choose(action, f"choice-{step}", step + 2)
        view = request(self.index, self.scope)
        self.assertEqual(len(view["history"]), 30)
        self.assertNotIn("original", [item["operation_id"] for item in view["history"]])
        page = history_request(self.index, self.scope)
        self.assertEqual(view["history_next_before"], page["next_before"])
        found = page["history"]
        while page["next_before"] is not None:
            page = history_request(self.index, {**self.scope, "before": page["next_before"]})
            found.extend(page["history"])
        self.assertEqual(len({item["operation_id"] for item in found}), 67)
        self.assertEqual(found[-2]["operation_id"], "original")
        self.assertEqual(history_request(self.index, {**self.scope, "operation_id": "original"}), original)
        self.assertEqual(self.choose("restart", "original", 1), original)
        with self.assertRaises(ProjectError) as conflict:
            self.choose("skip", "original", 1)
        self.assertEqual(conflict.exception.code, "operation_conflict")
        with self.assertRaises(ProjectError) as absent:
            history_request(self.index, {"name": "Clock", "project_id": self.clock["id"], "operation_id": "original"})
        self.assertEqual(absent.exception.code, "unknown_option_operation")

    def test_skipped_research_group_blocks_direct_entry_and_keeps_project_revision_separate(self):
        runtime = ExecutionRuntime(self.workspace, "options-tests", {})
        self.addCleanup(runtime.close)
        research = {**self.scope, "workflow_id": RESEARCH_ID, "prompt": "Public puzzle game conventions.",
                    "operation_id": "run-research", "base_revision": 0}
        for route in (RUN_ROUTE, GDS_ADAPTER_ROUTE):
            with self.subTest(route=route), self.assertRaises(ProjectError) as caught:
                runtime.dispatch(route, self.index, research)
            self.assertEqual(caught.exception.code, "research_skipped")
        with self.assertRaises(ProjectError) as caught:
            runtime.dispatch(GDS_ADAPTER_ROUTE, self.index, {**research, "source_id": "a" * 64})
        self.assertEqual(caught.exception.code, "gds_research_source_denied")
        self.choose("restart", "allow-research", 1)
        task = runtime.dispatch(GDS_ADAPTER_ROUTE, self.index, research)
        self.assertEqual(task["gds"]["workflow_id"], RESEARCH_ID)
        self.assertEqual(task["base_revision"], 0)
        snapshot = runtime.dispatch(EVENTS_ROUTE, self.index, {**self.scope, "cursor": 0})
        self.assertEqual(snapshot["option_state"]["research_task"]["topic"], research["prompt"])
        self.assertEqual(snapshot["option_state"]["choices"]["research"]["generation"], 2)
        other = request(self.index, {"name": "Clock", "project_id": self.clock["id"]})
        self.assertNotIn("research_task", other)
