"""ADR-0046/47. Only declared, source-bound steps appear in the inspection graph."""
import json
from unittest import TestCase

from workbench.tests.evidence_service import EvidenceService
from workbench.tests.test_mechanics import GDD, native_result
from workbench.tests.test_mechanics_patch import source
from workbench.tests.test_playable_model import model, step
from workbench.tests import test_save_evidence as samples


class Transitions(EvidenceService, TestCase):
    graph = None

    def respond(self, work, directory):
        reply = samples.Delivery.respond(self, work, directory)
        if work.pillars or self.graph is None:
            return reply
        return {"text": json.dumps(dict(native_result(self.sent[-1]), playability=self.graph))}

    def read(self):
        self.save(GDD)
        jobs = self.wait_for(lambda rows: len(rows) == 3 and all(j["state"] == "completed" for j in rows))
        view = self.report(jobs[0])["save_evidence"]
        self.assertEqual(self.report(jobs[0])["save_evidence"]["mechanics"], view["mechanics"])
        self.assertEqual(len(self.sent), 1)
        return view["mechanics"]

    def test_old_report_never_turns_dependencies_into_steps(self):
        report = self.read()
        self.assertTrue(any(f["depends_on"] for m in report["mechanisms"] for f in m["facts"]))
        self.assertEqual((report["transitions"], report["transition_total"]), ([], 0))

    def test_preserves_directed_choice_and_only_exact_verified_fact_ids(self):
        self.graph = model(
            dict(step("begin", "choose", "loot", "coin>=0", "coin+=1"), mode="choice",
                 facts=["trigger", "result"], private="omit"),
            dict(step("loot", "back", "begin"), facts=["trigger", "early"]),
            dict(step("begin", "choose", "map"), mode="choice", facts=["map"]),
            dict(step("map", "back", "begin"), facts=["overflow"]),
            dict(step("map", "return", "begin"), facts=["missing"]))
        report = self.read()
        self.assertEqual(report["transition_total"], 5)
        self.assertEqual(report["transitions"], [
            dict(step=1, origin="begin", event="choose", destination="loot", mode="choice",
                 guards=["coin>=0"], updates=["coin+=1"], facts=["trigger", "result"]),
            dict(step=3, origin="begin", event="choose", destination="map", mode="choice",
                 guards=[], updates=[], facts=["map"])])
        facts = {f["id"]: f for m in report["mechanisms"] for f in m["facts"]}
        for edge in report["transitions"]:
            for key in edge["facts"]:
                self.assertEqual(facts[key]["evidence_status"], "verified")
                self.assertTrue(facts[key]["sources"])

    def test_incomplete_branch_does_not_create_a_fallback(self):
        self.graph = model(dict(step("begin", "go", "other"), mode="ordered", facts=["missing"]),
                           dict(step("begin", "go", "done"), mode="ordered"),
                           step("begin", "look", "map"))
        report = self.read()
        self.assertEqual(report["transition_total"], 3)
        edge, = report["transitions"]
        self.assertEqual((edge["step"], edge["event"], edge["mode"]), (3, "look", "deterministic"))

    def test_no_fallback_when_an_earlier_guard_cannot_be_evaluated(self):
        self.graph = model(dict(step("begin", "go", "other", "energy=0"), mode="ordered"),
                           dict(step("begin", "go", "done"), mode="ordered"))
        self.assertEqual(self.read()["transitions"], [])

    def test_starved_return_is_not_a_loop(self):
        self.graph = model(step("begin", "shop", "stall"), step("stall", "buy", "begin", "coin>=1"))
        view = self.read()
        self.assertEqual(view["witnesses"], [[1, 0, 1]])
        self.assertEqual([edge["event"] for edge in view["transitions"]], ["shop"])

    def test_same_location_with_changed_resources_is_a_different_state(self):
        self.graph = model(step("begin", "use", "begin", "coin>=1", "coin-=1"), values=["coin=1"])
        self.assertEqual(self.read()["witnesses"], [[1, 0, 1]])

    def test_refresh_is_one_shot_and_keeps_previous_publication(self):
        from workbench import evidence_runtime, pillar_feedback, mechanics_state, evidence_report
        from workbench.paths import ProjectError
        old = self.read()
        job = next(j for j in self.rows() if j["kind"] == "mechanics")
        body = dict(self.scope, confirm_refresh=True, **{k: job[k] for k in
                    ("event_id", "version_id", "source_id", "attempt", "task_id", "result_id")})
        for bad in [dict(confirm_refresh=False), dict(attempt=0), dict(result_id="wrong"), dict(source_id="wrong")]:
            with self.assertRaises(ProjectError):
                self.api.request("POST", evidence_runtime.RETRY, dict(body, **bad))
        self.graph = model(step("begin", "play", "done"))
        result = self.api.request("POST", evidence_runtime.RETRY, body)
        self.assertNotEqual(result["task_id"], job["task_id"])
        self.wait_for(lambda rows:any(r["task_id"] == result["task_id"] and r["state"] == "completed" for r in rows))
        with self.assertRaises(ProjectError):
            self.api.request("POST", evidence_runtime.RETRY, body)
        new = self.report(job)["save_evidence"]["mechanics"]
        self.assertNotEqual(old["result_id"], new["result_id"])
        self.assertEqual(len(new["transitions"]), 1)
        self.assertEqual(len(self.sent), 2)
        with self.server.project_index().project_observation(**self.scope) as (db, _, _, identity):
            scope = (self.workspace.id, identity)
            original = mechanics_state.load(db, scope, job["task_id"])
            payload = evidence_report._extract(db, scope, job, original.document)
            pillar_feedback.require_publication(db, scope, job["task_id"], payload, original)

    def test_revised_origin_or_unavailable_evidence_never_replays_old_steps(self):
        from workbench.evidence_report import _transitions
        original = dict(source_id="draft", revision=1)
        report = dict(source=original, origin_source=original, input_scope=dict(kind="complete_gdd"),
                      playability=model(step("begin", "go", "done")))
        self.assertEqual(_transitions(report, {}, dict(scope="unavailable"))["transitions"], [])
        report["source"] = dict(original, revision=2)
        self.assertEqual(_transitions(report, {}, dict(scope="complete"))["transitions"], [])

    def test_prompt_retains_exceptions_and_requires_explicit_transitions(self):
        prompt = source().prompt("").splitlines()[0]
        for instruction in ("exceptions", "failure", "decision", "explicit fact IDs", "never infer a return"):
            self.assertIn(instruction, prompt)
