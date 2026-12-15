"""Synthetic interrupted public search, no provider access (AD-8, ADR-0033)."""

import json
import unittest
from unittest.mock import patch

from workbench import execution_runs, opencode_receipts
from workbench.gds_research import RESEARCH_ID
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests import test_gds_research, test_research_discovery as discovery


class RepeatSearchTests(unittest.TestCase):
    fixture = discovery.fixtures.GDSExecutionTests
    runtime, launch, wait = fixture.runtime, fixture.launch, fixture.wait
    status, resume, scope = fixture.status, fixture.resume, staticmethod(fixture.scope)

    def setUp(self):
        self.fixture.setUp(self)
        self.attempts = []
        self.prepared = False
        self.step = 2
        self.engine = self.runtime(self.adapter)
        self.process = self.enterContext(patch.object(execution_runs, "observe_process", return_value="ended"))

    def adapter(self, work, directory):
        run = work.workflow
        run.files.update({run.steps[0]: b"fixture", "customize.toml": b"fixture", "research.template.md": b"fixture"})
        work.transition("session_ready", session_id=work.task["session_id"] or "original-session")
        work.before_send(running=True)
        if not run.research_search:
            return {"text": json.dumps(discovery.scope("Fictional tide clock")), "research_urls": []}
        self.attempts.append((work.task["session_id"], work.prompt, run.steps[0]))
        index = int(run.steps[0].split("step-")[1][:2])
        if index == self.step and len(self.attempts) == index - 1:
            self.marker = directory / (work.artifact_key + ".research-query.json")
            self.marker.write_text(json.dumps(dict(provider="tinyfish", phase=run.steps[0].split("/")[-1],
                                                   dispatch="intent_recorded", guard="before_send")), encoding="utf8")
            if self.prepared:
                opencode_receipts.prepare(work, "model prompt", set(), [])
            raise NativeOutcome("paused", "outcome_unknown")
        url = f"https://example.com/game/{index}"
        title = ("## Game Industry Analysis", "## Competitive Landscape", "## Regulatory Requirements",
                 "\n".join(test_gds_research.ResearchTests.TECHNICAL), "# Final synthesis")[index - 2]
        data = dict(state="awaiting_answer", step=run.steps[0], question="Continue?",
                    choices=["Complete Research" if index == 6 else "C"], artifacts=[], records=[], citations=[],
                    stage_output=f"{title}\n[Verified]({url})")
        return {"text": json.dumps(data), "research_urls": [url]}

    def interrupt(self):
        first = self.wait(self.engine, self.launch(self.engine, RESEARCH_ID, "open"), "awaiting_answer")
        for index in range(2, self.step):
            first = self.wait(self.engine, self.resume(self.engine, first, f"step-{index}", "C"), "awaiting_answer")
        task = self.wait(self.engine, self.resume(self.engine, first, "confirm", "C"), "paused")
        self.assertEqual(task["diagnostic"], "outcome_unknown")
        self.body = dict(**self.scope(self.harbor), task_id=task["task_id"], operation_id="confirm", generation=0)
        return task

    def control(self, action="repeat_search"):
        return self.engine.dispatch(execution_runs.CONTROL_ROUTE, self.index, dict(**self.body, action=action))

    def test_explicit_repeat_only_once_on_original_session(self):
        original = self.interrupt()
        for action in ("retry_unsent", "reconcile"):
            self.assertEqual(self.control(action)["run"]["generation"], 0)
        self.assertEqual(len(self.attempts), 1)
        result = self.wait(self.engine, self.control(), "awaiting_answer")
        self.assertEqual(result["run"]["generation"], 1)
        self.assertEqual(result["gds"]["checkpoint"]["confirmed_topic"], "Fictional tide clock")
        for field in ("task_id", "operation_id", "session_id"):
            self.assertEqual(original[field], result[field])
        with self.assertRaises(ProjectError):
            self.control()
        self.assertEqual(self.attempts, [("original-session", "C", "domain-steps/step-02-domain-analysis.md")] * 2)

    def test_synthesis_reuses_all_five_approved_steps(self):
        self.step = 6
        original = self.interrupt()
        approved = original["gds"]["checkpoint"]["completed_steps"]
        self.assertEqual(len(approved), 5)
        result = self.wait(self.engine, self.control(), "awaiting_answer")
        self.assertEqual(approved, result["gds"]["checkpoint"]["completed_steps"])
        self.assertEqual(result["session_id"], original["session_id"])
        self.assertIn("Final synthesis", result["gds"]["stage_review"])
        self.assertIn("https://example.com/game/6", result["gds"]["stage_review"])
        self.assertEqual(result["gds"]["checkpoint"]["choices"], ["Complete Research"])
        self.assertEqual(self.attempts[-1], self.attempts[-2])
        self.assertEqual(len(self.attempts), 6)

    def test_no_repeat_after_prompt_intent(self):
        self.prepared = True
        self.interrupt()
        with self.assertRaises(ProjectError):
            self.control()
        self.assertEqual(len(self.attempts), 1)

    def test_require_ended_process_and_matching_search_marker(self):
        self.interrupt()
        for observed in ("unknown", "active"):
            self.process.return_value = observed
            with self.assertRaises(ProjectError):
                self.control()
        self.process.return_value = "ended"
        self.marker.write_text("{}", encoding="utf8")
        with self.assertRaises(ProjectError):
            self.control()
        self.assertEqual(len(self.attempts), 1)
