"""Re-parse only the rejected receipt for the selected source, without a provider send."""
import json
from unittest import TestCase
from unittest.mock import patch

from workbench import evidence_runtime, save_evidence
from workbench.paths import ProjectError
from workbench.tests.evidence_service import EvidenceService
from workbench.tests.pillar_fixtures import insufficient
from workbench.tests.test_mechanics_feedback import TEXT, fixture


class Revalidate(EvidenceService, TestCase):
    def respond(self, work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.pillars:
            self.sent.append("review")
            return {"text": json.dumps(insufficient())}
        self.sent.append("extraction")
        raw = fixture()
        for group in raw["mechanisms"]:
            for fact in group["facts"]:
                fact["source_refs"][0]["source_id"] = work.mechanics.source_id
        return {"text": json.dumps(raw)}

    def reject(self, contract=save_evidence.PREVIOUS_MECHANICS_RULES):
        with patch.object(save_evidence, "MECHANICS_RULES", contract), \
                patch("workbench.mechanics.feedback_edges", return_value=set()):
            self.save(TEXT)
            self.job = self.wait_for(lambda jobs: jobs[1]["state"] == "failed")[1]
            self.assertEqual(self.job["diagnostic"], "invalid_mechanics_result")
            self.wait_for(lambda _: not self.server.execution.running)
        self.request = dict(self.scope, generation=0, confirm_recheck=True, **{
            k:self.job[k] for k in ("event_id", "task_id", "operation_id", "attempt", "source_id", "version_id")})

    def test_cadence_rejection_can_reuse_the_receipt(self):
        self.reject(save_evidence.CADENCE_RULES)
        self.assertTrue(save_evidence.readable_rules(dict(self.job, state="completed")))
        self.assertTrue(self.report(self.job)["save_evidence"]["jobs"][1]["can_recheck"])
        self.api.request("POST", evidence_runtime.RETRY, self.request)
        self.wait_for(lambda j: len(j)==3 and all(i["state"]=="completed" for i in j))
        self.assertEqual(self.sent, ["extraction", "review"])

    def test_read_only_reparse_across_workers(self):
        self.reject()
        self.server.execution.worker_id = "restart"
        self.assertTrue(self.report(self.job)["save_evidence"]["jobs"][1]["can_recheck"])
        for changed in (dict(confirm_recheck=False), dict(attempt=2), dict(generation=1), dict(source_id="x"*64)):
            with self.assertRaises(ProjectError):
                self.api.request("POST", evidence_runtime.RETRY, {**self.request, **changed})
        result = self.api.request("POST", evidence_runtime.RETRY, self.request)
        self.assertEqual(result["task"]["task_id"], self.job["task_id"])
        self.assertEqual(result["task"]["status"], "completed")
        self.assertNotEqual(result["event_id"], self.job["event_id"])
        rows = self.wait_for(lambda j: len(j)==3 and all(i["state"]=="completed" for i in j))
        self.assertEqual(rows[1]["dispatches"], 1)
        self.assertEqual(self.report(rows[1])["save_evidence"]["mechanics"]["verified_fact_count"], 7)
        with self.assertRaises(ProjectError):
            self.api.request("POST", evidence_runtime.RETRY, self.request)
        self.assertEqual(self.sent, ["extraction", "review"])

    def test_explicit_correction_after_reparse_uses_prior_feedback_only_once(self):
        self.reject(save_evidence.TRIGGER_RULES)
        prompts = []
        def repair(work, directory):
            if work.mechanics:
                prompts.append(work.model_prompt)
            return self.respond(work, directory)
        self.server.execution.adapters["opencode"] = repair
        with patch("workbench.mechanics.feedback_edges", return_value=set()):
            response = self.api.request("POST", evidence_runtime.RETRY, dict(self.request, confirm_correction=True))
        self.assertEqual(response["correction"], 1)
        self.assertEqual(response["prior_task"], self.job["task_id"])
        self.wait_for(lambda jobs: len(jobs)==3 and all(j["state"]=="completed" for j in jobs))
        self.assertIn("Circular mechanics dependency", prompts[0])
        self.assertIn("shuffle", prompts[0])
        with self.assertRaises(ProjectError):
            self.api.request("POST", evidence_runtime.RETRY, dict(self.request, confirm_correction=True))
        self.assertEqual(self.sent, ["extraction", "extraction", "review"])

    def test_failed_reparse_preserves_original_ledger(self):
        self.reject()
        with patch("workbench.mechanics.feedback_edges", return_value=set()), self.assertRaises(ProjectError):
            self.api.request("POST", evidence_runtime.RETRY, self.request)
        self.assertEqual(self.sent, ["extraction"])
        self.assertEqual(self.rows()[1], self.job)
