"""E09-REQ-08..11: service and receipt boundaries (AD-8/10, ADR-0031/32/35)."""

import json
from threading import Event
import unittest
from unittest.mock import patch

from workbench import execution_runs, mechanics_state, pillar_feedback, pillars, pillars_decisions
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE
from workbench.paths import ProjectError
from workbench.tests import pillar_fixtures
from workbench.tests.evidence_service import EvidenceService
from workbench.tests.test_handoff_combination import extraction


def response():
    raw = pillar_fixtures.fixture_result(mechanic_quote="先支付盐币并翻牌")
    raw["cross_pillar_conflicts"] = dict(outcome="tension", reason="Conflicting goals.", findings=[dict(
        reason="Reveal now or later?", candidate_wording=None, direction=None,
        references=[dict(kind="pillar", line=7, quote=pillar_fixtures.PILLAR),
                    dict(kind="pillar", line=10, quote=pillar_fixtures.CURIOSITY)])])
    return raw


class ReviewService(EvidenceService):
    def setUp(self):
        super().setUp()
        self.inputs = []

    def save(self):
        return super().save(pillar_fixtures.GDD)

    def post(self, route, **fields):
        return self.api.request("POST", route, dict(self.scope, **fields))

    def respond(self, work, directory):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.mechanics:
            return {"text":json.dumps(extraction(work.mechanics.source_id))}
        self.inputs.append(work.model_prompt)
        return {"text":json.dumps(response())}

    def done(self, count=3):
        return self.wait_for(lambda rows: len(rows) == count and all(r["state"] == "completed" for r in rows))

    def discard(self, job, fact="route"):
        return self.post(mechanics_state.DISCARD_ROUTE, task_id=job["task_id"], operation_id="discard-" + fact,
                         result_id=job["result_id"], source_id=job["source_id"], fact_id=fact, reason="Remove rule")

    def review(self, job):
        return self.report(job)["save_evidence"]["jobs"][-1]

    def decide(self, job, review, aspect, operation, **values):
        return self.post(pillars_decisions.DECISION_ROUTE, task_id=job["task_id"], operation_id=operation,
                         result_id=job["result_id"], source_id=job["source_id"], source_revision=job["source_revision"],
                         source_sha256=review["source"]["sha256"], reason="Specific test choice",
                         finding_id=review["pillar_review"]["aspects"][aspect]["findings"][0]["id"], **values)


class Feedback(ReviewService, unittest.TestCase):
    def test_save_discard_replay_and_optional_choices(self):
        receipt = self.save()
        layer, mechanics, job = self.done()
        self.assertEqual([layer["kind"], mechanics["kind"], job["kind"]], ["layers", "mechanics", "pillars"])
        self.assertEqual({j["version_id"] for j in self.rows()}, {layer["version_id"]})
        self.assertEqual(self.save(), receipt)
        report = self.review(job)["review"]
        self.assertEqual(report["mechanics_revision"]["result_id"], mechanics["result_id"])
        self.assertEqual(len(report["pillar_review"]["aspects"]), 6)
        self.assertIn(mechanics["result_id"], self.inputs[0])
        for aspect, action in [("proposed_rewrite", dict(choice="adopt", option_id="proposed_wording")),
                               ("cross_pillar_conflicts", dict(choice="retain_tension", tension_scope="Demo")),
                               ("individual_validation", dict(choice="reject"))]:
            choice = self.decide(job, report, aspect, aspect, **action)
            self.assertEqual(self.decide(job, report, aspect, aspect, **action), choice)
        self.assertEqual(len(self.review(job)["review"]["dispositions"]), 3)
        self.assertEqual(len(self.inputs), 1)
        with self.assertRaises(ProjectError) as caught:
            self.post(pillars.PILLAR_ROUTE, source_id=job["source_id"], operation_id="manual", base_revision=1)
        self.assertEqual(caught.exception.code, "pillar_review_registered")
        self.assertEqual(self.discard(mechanics), self.discard(mechanics))
        jobs = self.done(4)
        self.assertNotEqual(jobs[-1]["input_hash"], job["input_hash"])
        self.assertIn("creator_discarded", self.inputs[1])
        self.assertEqual(len(self.inputs), 2)
        self.assertEqual(self.report(job)["save_evidence"]["jobs"][2]["state"], "historical")
        with self.assertRaises(ProjectError) as stale:
            self.decide(job, report, "individual_validation", "later", choice="reject")
        self.assertEqual(stale.exception.code, "pillar_finding_mismatch")
        self.assertEqual([j["dispatches"] for j in jobs], [1,1,1,1])

    def test_failed_registration_rolls_back_discard_and_notification(self):
        self.save()
        _, mechanics, _ = before = self.done()
        with patch.object(pillar_feedback, "read", return_value={}):
            with self.assertRaises(ProjectError) as failed:
                self.discard(mechanics)
        self.assertEqual(failed.exception.code, "evidence_changed")
        self.assertEqual(before, self.rows())
        self.discard(mechanics)
        self.assertEqual(len(self.done(4)), 4)
        self.assertEqual(len(self.inputs), 2)

    def test_invalid_output_and_retry_bound_to_one_attempt(self):
        def invalid(work, directory):
            result = self.respond(work, directory)
            return {"text":"{}"} if work.pillars else result
        self.server.execution.adapters["opencode"] = invalid
        self.save()
        first, second, job = self.wait_for(lambda j:j[-1]["diagnostic"] == "invalid_pillar_result")
        for _ in range(2):
            card = self.review(job)
            self.assertTrue(card["retry"])
            self.assertEqual(card["state"], "failed")
        self.assertEqual(len(self.inputs), 1)
        from workbench.handoff_review import ROUTE
        result = self.post(ROUTE, source_id=job["source_id"], source_revision=job["source_revision"],
                           mechanics_result_id=second["result_id"], mechanic_ids=["flip"])
        self.assertIn("pillar_review_required", [b["code"] for b in result["combination"]["blockers"]])
        self.assertFalse(result["combination"]["choices"]["pillars"])
        self.server.execution.adapters["opencode"] = self.respond
        self.retry(job)
        a,b,retry = self.done()
        self.assertEqual((first,second), (a,b))
        self.assertEqual((retry["dispatches"], retry["attempt"]), (2,2))
        self.assertEqual(self.inputs, [self.inputs[0]] * 2)
        with self.assertRaisesRegex(ProjectError, "exact attempt"):
            self.retry(job)

    def hold(self, *, before=False):
        start, release = Event(), Event()
        self.addCleanup(release.set)
        def respond(work, directory):
            if not work.pillars or start.is_set():
                return self.respond(work, directory)
            result = None if before else self.respond(work, directory)
            start.set()
            release.wait(10)
            return result or self.respond(work, directory)
        self.server.execution.adapters["opencode"] = respond
        self.save()
        self.assertTrue(start.wait(6))
        return release

    def test_old_answer_is_historical_even_if_the_gdd_did_not_change(self):
        release = self.hold()
        _, mechanics, old = self.rows()
        self.discard(mechanics)
        latest = self.wait_for(lambda j:len(j)==4 and j[-1]["state"]=="completed")[-1]
        release.set()
        self.done(4)
        old_result, = self.post(PARENT_RESULT_ROUTE, task_id=old["task_id"])["history"]
        self.assertFalse(old_result["can_dispose"])
        self.assertFalse(old_result["current_revision"])
        from workbench.interview_evidence import _pillar_review
        current = self.review(latest)["review"]
        self.assertEqual(current["result_id"], latest["result_id"])
        source = dict(id=latest["source_id"], revision=latest["source_revision"], sha256=current["source"]["sha256"])
        with self.server.project_index().project_observation(**self.scope) as (db, _, _, identity):
            review, _ = _pillar_review(db, (self.workspace.id, identity), source)
        self.assertEqual(review, current["pillar_review"])
        self.assertNotEqual(review, old_result["pillar_review"])

    def test_stop_after_send_no_retry_or_publication(self):
        release = self.hold()
        job = self.rows()[-1]
        self.post(execution_runs.CONTROL_ROUTE, action="stop", generation=0,
                  task_id=job["task_id"], operation_id=job["operation_id"])
        release.set()
        self.wait_for(lambda j:j[-1]["diagnostic"]=="stopped_outcome_unknown")
        self.assertEqual(self.review(job)["state"],"cancelled_unknown")
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertEqual(len(self.inputs), 1)
        self.assertNotIn("review",self.review(job))

    def test_changed_executor_cannot_inherit_review_dispatch(self):
        release = self.hold(before=True)
        self.server.project_index().set_executor(self.scope["name"], self.scope["project_id"], "codex")
        release.set()
        job = self.wait_for(lambda j:j[-1]["diagnostic"]=="invalid_executor")[-1]
        self.assertEqual(job["dispatches"], 0)
        with self.assertRaises(ProjectError) as failed:
            self.retry(job)
        self.assertEqual(failed.exception.code, "invalid_executor")
        self.assertEqual(self.inputs, [])
        self.server.project_index().set_executor(self.scope["name"], self.scope["project_id"], "opencode")
        with patch.object(self.server.execution, "_recover", return_value={"status":"paused"}):
            with self.assertRaises(ProjectError) as unchanged:
                self.retry(job)
            self.assertEqual(unchanged.exception.code, "operation_conflict")
        self.retry(job)
        completed = self.done()[-1]
        self.assertEqual(completed["task_id"], job["task_id"])
        self.assertEqual(completed["operation_id"], job["operation_id"])
        self.assertEqual((completed["last_generation"], completed["dispatches"]), (1, 1))
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertEqual(len(self.inputs), 1)

    def test_before_send_rechecks_the_mechanics_revision_and_grant(self):
        from workbench.operation_rounds import END
        release = self.hold(before=True)
        self.api.request("POST", END, {"action":"end"})
        release.set()
        job = self.wait_for(lambda j:j[-1]["diagnostic"]=="dispatch_not_sent")[-1]
        self.assertEqual(job["dispatches"], 0)
        with self.assertRaises(ProjectError) as failed:
            self.retry(job)
        self.assertEqual(failed.exception.code, "access_expired")
        self.assertEqual(self.inputs, [])

    def test_revised_input_is_not_dispatched_from_an_old_queued_task(self):
        release = self.hold(before=True)
        _, mechanics, old = self.rows()
        self.discard(mechanics)
        self.wait_for(lambda j:len(j)==4 and j[-1]["state"]=="completed")
        release.set()
        jobs = self.wait_for(lambda j:j[2]["diagnostic"]=="evidence_changed")
        self.assertEqual([j["dispatches"] for j in jobs], [1,1,0,1])
        with self.assertRaises(ProjectError):
            self.retry(old)
        self.assertEqual(len(self.inputs), 1)

    def test_core_citation_damage_blocks_materials_and_excludes_the_review(self):
        from workbench.handoff_review import ROUTE
        self.save()
        _, mechanics, job = self.done()
        with self.server.project_index().project_transaction(**self.scope) as (db, _):
            db.execute("""UPDATE executor_parent_result SET payload=json_set(payload,
                '$.mechanisms[0].facts[0].sources[0].excerpt','Different claim') WHERE task_id=?""",
                (mechanics["task_id"],))
        result = self.post(ROUTE, source_id=job["source_id"], source_revision=job["source_revision"],
                           mechanics_result_id=mechanics["result_id"], mechanic_ids=["flip"])
        codes = [b["code"] for b in result["combination"]["blockers"]]
        self.assertIn("mechanic_evidence_damaged", codes)
        self.assertFalse(result["combination"]["choices"]["pillars"])
        self.assertNotIn("pillar_disposition_required", codes)
        self.assertEqual(len(self.inputs), 1)

    def test_manual_entry_cannot_race_a_committed_save_before_extraction(self):
        with patch.object(self.server.execution, "saved"):
            self.save()
        layers, extraction = self.rows()
        self.assertEqual(extraction["state"], "pending")
        self.assertIsNone(extraction["task_id"])
        with self.assertRaises(ProjectError) as denied:
            self.post(pillars.PILLAR_ROUTE, source_id=layers["source_id"], operation_id="manual", base_revision=1)
        self.assertEqual(denied.exception.code, "pillar_review_registered")
        self.assertEqual(self.rows(), [layers, extraction])
        self.assertEqual(self.counts["dispatches"], 0)

    def test_missing_or_unpublished_extraction_excludes_both_choices(self):
        from workbench.handoff_review import ROUTE
        self.save()
        _, mechanics, job = self.done()
        def choices():
            return self.post(ROUTE, source_id=job["source_id"],
                             source_revision=job["source_revision"])["combination"]["choices"]
        self.assertTrue(choices()["mechanics"])
        self.assertTrue(choices()["pillars"])
        for mutation in ("UPDATE executor_result_write SET published=0",
                         "UPDATE executor_result_write SET published=1,generation=generation+1",
                         "DELETE FROM executor_result_write"):
            with self.subTest(mutation=mutation):
                with self.server.project_index().project_transaction(**self.scope) as (db, _):
                    db.execute(mutation + " WHERE task_id=?", (mechanics["task_id"],))
                report = self.report(job)["save_evidence"]
                self.assertNotIn("mechanics", report)
                self.assertNotIn("review", report["jobs"][-1])
                current = choices()
                self.assertEqual((current["mechanics"], current["pillars"]), ([], []))
        self.assertEqual(len(self.inputs), 1)

    def test_fit_cannot_reclaim_discarded_prose_but_accepts_surviving_same_line(self):
        self.save()
        _, mechanics, _ = self.done()
        quote = "先支付盐币并翻牌"
        def narrow(work, directory):
            result = json.loads(self.respond(work, directory)["text"])
            result["mechanic_fit"]["findings"][0]["references"][1]["quote"] = quote
            result["design_test"]["mechanic_reference"]["quote"] = quote
            return {"text":json.dumps(result)}
        self.server.execution.adapters["opencode"] = narrow
        self.discard(mechanics, "pay")
        failed = self.wait_for(lambda j:len(j)==4 and j[-1]["diagnostic"]=="invalid_pillar_result")[-1]
        self.assertNotIn("review", self.review(failed))
        quote = "翻牌后才揭示本次代价"
        self.retry(failed)
        completed = self.done(4)[-1]
        fit = self.review(completed)["review"]["pillar_review"]["aspects"]["mechanic_fit"]
        self.assertEqual(fit["findings"][0]["sources"][1]["excerpt"], quote)
        self.assertEqual(completed["input_hash"], failed["input_hash"])

    def test_broken_revision_is_isolated_from_other_project_tasks(self):
        from workbench.handoff_review import ROUTE
        self.save()
        _, mechanics, job = self.done()
        for mutation in ("UPDATE pillar_revision SET payload='{'", "UPDATE pillar_revision SET payload='{}'",
                         "DELETE FROM pillar_revision"):
            with self.subTest(mutation=mutation):
                with self.server.project_index().project_transaction(**self.scope) as (db, _):
                    db.execute(mutation + " WHERE event_id=?", (job["event_id"],))
                tasks = {r["task"]["task_id"]:r["task"] for r in self.post(EVENTS_ROUTE)["tasks"]}
                broken = tasks[job["task_id"]]["pillars"]
                self.assertEqual((broken["source_id"], broken["evidence_status"], broken["diagnostic"]),
                                 (job["source_id"], "unavailable", "evidence_changed"))
                self.assertEqual(tasks[mechanics["task_id"]]["status"], "completed")
                old, = self.post(PARENT_RESULT_ROUTE, task_id=job["task_id"])["history"]
                self.assertFalse(old["current_revision"])
                self.assertFalse(old["can_dispose"])
                choices = self.post(ROUTE, source_id=job["source_id"],
                                    source_revision=job["source_revision"])["combination"]["choices"]
                self.assertTrue(choices["mechanics"])
                self.assertFalse(choices["pillars"])
                with self.assertRaises(ProjectError):
                    self.retry(job)
                self.assertEqual(self.rows()[-1], job)
        self.assertEqual(len(self.inputs), 1)
        self.discard(mechanics)
        latest = self.done(4)[-1]
        self.assertEqual(self.review(latest)["review"]["result_id"], latest["result_id"])
        self.assertEqual(len(self.inputs), 2)

    def test_missing_revision_prevents_actual_dispatch(self):
        release = self.hold(before=True)
        job = self.rows()[-1]
        with self.server.project_index().project_transaction(**self.scope) as (db, _):
            db.execute("DELETE FROM pillar_revision WHERE event_id=?", (job["event_id"],))
        release.set()
        failed = self.wait_for(lambda j:j[-1]["diagnostic"]=="evidence_changed")[-1]
        self.assertEqual(failed["dispatches"], 0)
        with self.assertRaises(ProjectError):
            self.retry(failed)
        self.assertEqual(self.inputs, [])

    def test_narrative_requires_a_current_bound_publication_after_discard(self):
        from workbench.project_options import request
        from workbench.tests.test_narrative_options import POSITIVE, EVENT, CONSEQUENCE
        text = pillar_fixtures.GDD + POSITIVE
        def suggestion():
            return request(self.server.project_index(), self.scope)["narrative_suggestion"]
        raw = response()
        raw["narrative_fit"] = dict(effect="decision", event=EVENT, consequence=CONSEQUENCE,
                                    line=len(text.splitlines()), quote=text.splitlines()[-1])
        with patch.object(pillar_fixtures, "GDD", text), patch(__name__+".response", return_value=raw):
            release = self.hold()
            _, mechanics, old = self.rows()
            self.discard(mechanics)
            current = self.wait_for(lambda j:len(j)==4 and j[-1]["state"]=="completed")[-1]
            release.set()
            self.done(4)
            late, = self.post(PARENT_RESULT_ROUTE, task_id=old["task_id"])["history"]
            self.assertFalse(late["narrative_publication"]["eligible"])
            self.assertEqual(suggestion()["review_result_id"], current["result_id"])
            with self.server.project_index().project_transaction(**self.scope) as (db, _):
                db.execute("UPDATE executor_result_write SET published=0 WHERE task_id=?", (current["task_id"],))
            self.assertIsNone(suggestion())
            with self.server.project_index().project_transaction(**self.scope) as (db, _):
                db.execute("UPDATE executor_result_write SET published=1 WHERE task_id=?", (current["task_id"],))
                db.execute("UPDATE executor_parent_result SET payload=json_remove(payload,'$.narrative_publication')")
            self.assertIsNone(suggestion())
        self.assertEqual(len(self.inputs), 2)

    def test_unsent_review_retries_once_after_an_unrelated_project_note(self):
        from workbench.intake import INTAKE_ROUTE, IntakeSubmission, IntakeContent
        release = self.hold(before=True)
        index = self.server.project_index()
        index.set_executor(self.scope["name"], self.scope["project_id"], "codex")
        release.set()
        job = self.wait_for(lambda j:j[-1]["diagnostic"]=="invalid_executor")[-1]
        self.assertFalse(self.review(job)["retry"])
        index.set_executor(self.scope["name"], self.scope["project_id"], "opencode")
        note = IntakeSubmission("note", 1, IntakeContent.chat("Unrelated project note."))
        self.api.request("POST", INTAKE_ROUTE, note.payload(**self.scope))
        with index.project_transaction(**self.scope) as (db, _):
            db.execute("UPDATE save_evidence SET last_generation=2 WHERE event_id=?", (job["event_id"],))
        self.assertFalse(self.review(job)["retry"])
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertFalse(self.inputs)
        with index.project_transaction(**self.scope) as (db, _):
            db.execute("UPDATE save_evidence SET last_generation=0 WHERE event_id=?", (job["event_id"],))
        self.assertTrue(self.review(job)["retry"])
        self.retry(job)
        completed = self.done()[-1]
        for field in ("event_id","input_hash","task_id","operation_id","executor","epoch","subject"):
            self.assertEqual(completed[field], job[field])
        self.assertEqual((completed["last_generation"],completed["dispatches"]), (1,1))
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertEqual(len(self.inputs), 1)
