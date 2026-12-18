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
        if "facts" in work.output_schema["properties"]:
            data = json.loads(work.model_prompt.split("\n",1)[1])
            if "draw" in data["issues"]:
                change = raw["mechanisms"][0]["facts"][1]
            else:
                change = dict(raw["mechanisms"][0]["facts"][2], depends_on=[])
            raw = dict(facts=[change], quantities=[])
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

    def test_pre_advisory_receipts_remain_readable_or_can_be_rechecked_locally(self):
        self.reject(save_evidence.HAN_RULES)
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
        self.assertNotIn("Return the entire corrected", prompts[0])
        self.assertEqual(self.report(self.rows()[1])["save_evidence"]["mechanics"]["verified_fact_count"], 7)
        with self.assertRaises(ProjectError):
            self.api.request("POST", evidence_runtime.RETRY, dict(self.request, confirm_correction=True))
        self.assertEqual(self.sent, ["extraction", "extraction", "review"])

    def test_automatic_delta_keeps_the_first_fix_and_rechecks_the_complete_result(self):
        attempts = []

        def partial(work, directory):
            reply = self.respond(work, directory)
            if not work.mechanics:
                return reply
            raw = json.loads(reply["text"])
            if "mechanisms" in raw:
                rows = raw["mechanisms"][0]["facts"]
                rows[1]["depends_on"] = ["draw"]
                rows[2]["source_refs"] = []
                return {"text":json.dumps(raw)}
            data = json.loads(work.model_prompt.split("\n",1)[1])
            from workbench import mechanics_preview
            with self.server.project_index().project_observation(**self.scope) as (db, *_, identity):
                scope = (self.workspace.id, identity)
                job = save_evidence.rows(db, scope)[1]
                card = evidence_runtime.summary(db, scope, job, self.server.execution.worker_id)
                self.assertEqual(card["state"], "running")
                self.assertFalse(card["result_id"])
                mechanics_preview.attach(db, scope, job, card, work.mechanics.document)
                # Before fixing draw the shared trigger has no independent effect.
                if "draw" not in data["issues"]:
                    partial_view = card["preview"]
                    self.assertTrue(partial_view["prior"])
                    self.assertEqual([row["number"] for row in partial_view["verified"]], [1,2,6,7])
                    self.assertEqual([row["number"] for row in partial_view["excluded"]], [3,4,5])
                else:
                    self.assertNotIn("preview", card)
            attempts.append(set(data["issues"]))
            return reply

        self.server.execution.adapters["opencode"] = partial
        self.save(TEXT)
        rows = self.wait_for(lambda j: len(j)==3 and all(i["state"]=="completed" for i in j))
        self.assertEqual(attempts, [{"after","draw"},{"after"}])
        self.assertEqual(rows[1]["dispatches"], 3)
        self.assertEqual(self.sent, ["extraction"] * 3 + ["review"])
        self.server.execution.worker_id = "restart"
        result = self.report(rows[1])["save_evidence"]["mechanics"]
        self.assertEqual(result["verified_fact_count"], 7)
        self.assertEqual(result["mechanisms"][0]["facts"][1]["depends_on"], ["tick"])

    def test_malformed_delta_cannot_expand_permissions_or_exceed_five_corrections(self):
        attempts = []

        def refuse(work, directory):
            reply = self.respond(work, directory)
            raw = json.loads(reply["text"])
            if "mechanisms" in raw:
                raw["mechanisms"][0]["facts"][1]["depends_on"] = ["draw"]
                return {"text":json.dumps(raw)}
            data = json.loads(work.model_prompt.split("\n",1)[1])
            attempts.append((set(data["issues"]), len(data["errors"])))
            return {"text":"{}"}

        self.server.execution.adapters["opencode"] = refuse
        self.save(TEXT)
        jobs = self.wait_for(lambda j: len(j) >= 2 and j[1]["state"]=="failed" and not self.server.execution.running)
        self.assertEqual(attempts, [({"draw"}, n) for n in range(1,6)])
        self.assertEqual(jobs[1]["dispatches"], 6)
        self.assertIsNone(jobs[1]["result_id"])
        self.assertEqual(self.sent, ["extraction"]*6)
        report = self.report(jobs[1])["save_evidence"]
        self.assertNotIn("mechanics", report)
        self.assertEqual(len(report["jobs"]), 2)
        failed = report["jobs"][1]
        self.assertEqual(failed["state"], "failed")
        self.assertIsNone(failed["result_id"])
        self.assertGreater(failed["preview"]["isolated"],0)
        self.assertTrue(failed["preview"]["verified"])
        self.server.execution.worker_id = "reopen"
        self.assertEqual(self.report(jobs[1])["save_evidence"]["jobs"][1]["preview"],failed["preview"])
        self.assertEqual(self.sent, ["extraction"]*6)

    def test_failed_reparse_preserves_original_ledger(self):
        self.reject()
        with patch("workbench.mechanics.feedback_edges", return_value=set()), self.assertRaises(ProjectError):
            self.api.request("POST", evidence_runtime.RETRY, self.request)
        self.assertEqual(self.sent, ["extraction"])
        self.assertEqual(self.rows()[1], self.job)


    def test_codex_receipt_requires_original_owner_and_executor(self):
        index = self.server.project_index()
        index.set_executor(self.scope["name"],self.scope["project_id"],"codex")
        self.server.execution.adapters = {"codex":self.respond}
        self.reject(save_evidence.ADVISORY_RULES)
        self.assertEqual(self.job["executor"],"codex")
        self.assertTrue(self.report(self.job)["save_evidence"]["jobs"][1]["can_recheck"])
        for changed in (dict(task_id="a"*32),dict(generation=2),dict(operation_id="different")):
            with self.assertRaises(ProjectError):
                self.api.request("POST",evidence_runtime.RETRY,{**self.request,**changed})
        index.set_executor(self.scope["name"],self.scope["project_id"],"opencode")
        with self.assertRaises(ProjectError) as wrong:
            self.api.request("POST",evidence_runtime.RETRY,self.request)
        self.assertEqual(wrong.exception.code,"invalid_executor")
        self.assertEqual(self.rows()[1],self.job)
        index.set_executor(self.scope["name"],self.scope["project_id"],"codex")
        response = self.api.request("POST",evidence_runtime.RETRY,self.request)
        self.assertEqual(response["task"]["task_id"],self.job["task_id"])
        self.wait_for(lambda jobs:len(jobs)==3 and all(j["state"]=="completed" for j in jobs))
        self.assertEqual(self.sent,["extraction","review"])


    def legacy_rounds(self, rounds):
        def refuse(work,directory):
            reply = self.respond(work,directory)
            raw = json.loads(reply["text"])
            if "mechanisms" in raw:
                raw["mechanisms"][0]["facts"][1]["depends_on"] = ["draw"]
                return {"text":json.dumps(raw)}
            return {"text":"{}"}

        self.server.execution.adapters["opencode"] = refuse
        with patch.object(save_evidence,"MECHANICS_RULES",save_evidence.FRAGMENT_RULES), \
                patch.object(save_evidence,"BLOCK_RULES",save_evidence.FRAGMENT_RULES), \
                patch("workbench.mechanics_correction.LIMIT",rounds):
            self.save(TEXT)
            job = self.wait_for(lambda j:len(j)==2 and j[1]["dispatches"]==rounds+1
                                and j[1]["state"]=="failed" and not self.server.execution.running)[1]
        self.server.execution.adapters["opencode"] = self.respond
        self.job = job
        self.request = dict(self.scope,generation=job["last_generation"],confirm_recheck=True,confirm_correction=True,
            **{k:job[k] for k in ("event_id","task_id","operation_id","attempt","source_id","version_id")})

    def test_recheck_resumes_proper_round(self):
        self.legacy_rounds(2)
        response = self.api.request("POST",evidence_runtime.RETRY,self.request)
        self.assertEqual(response["correction"],3)
        self.assertEqual(response["prior_task"],self.job["task_id"])
        self.wait_for(lambda j:len(j)==3 and all(job["state"]=="completed" for job in j))
        self.assertEqual(self.sent,["extraction"]*4+["review"])

    def test_legacy_exhaustion_attaches_fresh_preview_only(self):
        self.legacy_rounds(5)
        def context():
            with self.server.project_index().project_observation(**self.scope) as (db,*_):
                return db.execute("SELECT context FROM mechanics_correction WHERE task_id=?",
                                  (self.job["task_id"],)).fetchone()[0]
        original = context()
        self.assertNotIn("preview",self.report(self.job)["save_evidence"]["jobs"][1])
        for changed in (dict(generation=2),dict(source_id="foreign")):
            with self.assertRaises(ProjectError):
                self.api.request("POST",evidence_runtime.RETRY,{**self.request,**changed})
        response = self.api.request("POST",evidence_runtime.RETRY,self.request)
        self.assertTrue(response["exhausted"])
        self.assertEqual(response["task"]["run"]["generation"],self.request["generation"])
        self.assertEqual(response["task"]["status"],"invalid_result")
        self.assertEqual(self.rows()[1],self.job)
        self.assertEqual(context(),original)
        report = self.report(self.job)["save_evidence"]
        self.assertNotIn("mechanics",report)
        self.assertTrue(report["jobs"][1]["preview"]["verified"])
        self.assertFalse(report["jobs"][1]["retry"])
        with patch.dict(save_evidence.MECHANICS_RULES,anchors="future"):
            self.assertNotIn("preview",self.report(self.job)["save_evidence"]["jobs"][1])
        self.assertEqual(self.sent,["extraction"]*6)
