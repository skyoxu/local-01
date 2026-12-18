"""AD-8/10, ADR-0031/32/35. Only a current G1 receipt can authorize a prototype analysis."""

import json
from threading import Event
from time import monotonic, sleep
import unittest

from workbench import gdd_focus as focus, rule_checks
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests.evidence_service import EvidenceService
from workbench.tests.test_mechanics import GDD, native_result
from workbench.tests.pillar_fixtures import insufficient


def reply(quote, ordinal=1):
    return {"text":json.dumps({key:dict(answer=f"{key} answer {ordinal}", quote=quote) for key in focus.QUESTIONS})}


class FocusTests(EvidenceService, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.entered = Event()
        self.release = Event()
        self.release.set()
        self.addCleanup(self.release.set)
        self.bad = False

    def respond(self, work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.mechanics:
            return {"text":json.dumps(native_result(work.mechanics.source_id))}
        if work.pillars:
            return {"text":json.dumps(insufficient())}
        self.assertEqual(work.task["role"], focus.ROLE)
        self.assertEqual(work.output_schema, focus.SCHEMA)
        self.assertEqual(set(work.output_schema["required"]), {"experience","decision","minimum"})
        self.assertIn("背包最多放 10 件", work.model_prompt)
        self.sent.append(work.task["task_id"])
        self.entered.set()
        self.release.wait(6)
        return reply("nonexistent" if self.bad else "背包最多放 10 件", len(self.sent))

    def current(self, text=GDD):
        self.save(text)
        jobs = self.wait_for(lambda rows:any(r["kind"] == "layers" and r["state"]=="completed" for r in rows))
        return next(r for r in jobs if r["kind"]=="layers")

    def start(self, job, op, **changes):
        body = dict(self.scope, source_id=job["source_id"], source_revision=job["source_revision"],
                    operation_id=op, receipt_id=job["result_id"])
        return self.api.request("POST",focus.ROUTE, {**body, **changes})

    def until(self, job, status):
        end = monotonic()+6
        while monotonic() < end:
            data = self.report(job)["prototype_focus"]
            if data["state"] == status:
                return data
            sleep(.04)
        self.fail(str(data))

    def test_g1_only_update_without_rechecking_or_duplicate_operations(self):
        job = self.current()
        initial = self.report(job)
        self.assertTrue(initial["counts"]["unknown"])
        self.assertEqual(initial["prototype_focus"]["state"],"idle")
        self.assertEqual(self.sent, [])
        self.release.clear()
        self.start(job,"read-1")
        self.assertTrue(self.entered.wait(4))
        first = self.start(job,"read-1")
        self.assertEqual(self.start(job,"read-2")["task_id"], first["task_id"])
        self.release.set()
        first = self.until(job,"completed")
        self.assertEqual(first["answers"]["decision"],"decision answer 1")
        self.assertEqual(self.start(job,"read-1"),first)
        self.start(job,"read-3")
        second = self.until(job,"completed")
        self.assertEqual(second["answers"]["minimum"],"minimum answer 2")
        self.assertNotEqual(first["task_id"],second["task_id"])
        self.assertEqual(initial["history"],self.report(job)["history"])
        self.assertEqual(len(self.sent),2)
        with self.assertRaises(ProjectError):
            self.start(job,"fake",receipt_id="0"*64)

    def test_invalid_model_quote_keeps_the_previous_answer_for_this_receipt(self):
        job = self.current()
        self.start(job,"one")
        first = self.until(job,"completed")
        self.bad = True
        self.start(job,"two")
        failed = self.until(job,"failed")
        self.assertEqual(failed["answers"],first["answers"])
        self.assertEqual(failed["diagnostic"],"invalid_prototype_focus")
        self.assertEqual(len(self.report(job)["history"]),1)

    def test_save_serializes_focus_before_extraction_even_when_focus_fails(self):
        from unittest.mock import patch
        from workbench import operation_access
        order = []
        def observe(work, directory):
            order.append(work.task["role"])
            return self.respond(work, directory)
        self.server.execution.adapters["opencode"] = observe
        self.bad = True
        self.release.clear()
        with patch.object(operation_access, "browser_action", return_value=True):
            job = self.current()
            self.assertTrue(self.entered.wait(4))
            self.assertEqual(order, [focus.ROLE])
            self.assertEqual(self.rows()[1]["state"], "pending")
            self.assertEqual(self.report(job)["active_evidence"], ["focus"])
            self.release.set()
            self.wait_for(lambda rows: len(rows)==3 and all(j["state"]=="completed" for j in rows))
            self.assertEqual(order,[focus.ROLE, "local01-extract-mechanics", "local01-review-pillars"])
            self.assertFalse(self.server.execution.evidence_submissions)

    def test_browser_save_and_manual_check_each_dispatch_once_but_reads_and_replay_do_not(self):
        from unittest.mock import patch
        from workbench import operation_access
        with patch.object(operation_access, "browser_action", return_value=True):
            job = self.current()
            self.assertTrue(self.entered.wait(4))
            self.until(job,"completed")
            self.wait_for(lambda rows: len(rows)==3 and all(j["state"]=="completed" for j in rows))
            body = dict(self.scope, source_id=job["source_id"], source_revision=job["source_revision"],
                        base_revision=1, operation_id="manual-check")
            receipt = self.api.request("POST",rule_checks.CHECK_ROUTE, body)
            self.assertEqual(self.until(job,"completed")["receipt_id"], receipt["result_id"])
            self.assertEqual(self.api.request("POST",rule_checks.CHECK_ROUTE, body),receipt)
            self.assertEqual(self.until(job,"completed")["answers"]["experience"], "experience answer 2")
            self.assertEqual(len(self.sent), 2)
            self.assertEqual(len(self.report(job)["history"]),2)

    def test_browser_excludes_competing_evidence_actions_until_focus_finishes(self):
        from unittest.mock import patch
        from workbench import operation_access, mechanics, evidence_runtime
        job = self.current()
        self.wait_for(lambda _: not self.server.execution.running)
        self.release.clear()
        with patch.object(operation_access, "browser_action", return_value=True):
            self.start(job, "hold")
            self.assertTrue(self.entered.wait(4))
            self.assertEqual(self.report(job)["active_evidence"], ["focus"])
            body = dict(self.scope, source_id=job["source_id"], source_revision=job["source_revision"],
                        base_revision=1, operation_id="competing")
            for route in (rule_checks.CHECK_ROUTE, focus.ROUTE, mechanics.MECHANICS_ROUTE, evidence_runtime.RETRY):
                with self.subTest(route=route), self.assertRaises(ProjectError) as error:
                    self.api.request("POST", route, body)
                self.assertEqual(error.exception.code, "evidence_busy")
            from workbench import execution_runs
            paused = dict(role=mechanics.MECHANICS_ROLE, status="paused", diagnostic=execution_runs.NOT_SENT,
                          executor="opencode", run={"dispatch_state":"not_sent"}, mechanics={"source_id":job["source_id"]})
            with patch.object(execution_runs, "control", return_value=(paused, None)) as control:
                with self.assertRaises(ProjectError) as blocked:
                    self.api.request("POST", execution_runs.CONTROL_ROUTE, dict(self.scope, action="retry_unsent"))
                self.assertEqual(blocked.exception.code, "evidence_busy")
                self.assertTrue(control.call_args.kwargs["inspect_only"])
            self.assertEqual(self.start(job, "hold")["state"], "running")
            self.release.set()
            self.wait_for(lambda _: not self.server.execution.running)
            self.assertNotIn("active_evidence", self.report(job))
            self.api.request("POST", rule_checks.CHECK_ROUTE, body)
            self.until(job, "completed")

    def test_issue_never_shows_or_dispatches(self):
        job = self.current(GDD + "\nSee [missing](absent.md)\n")
        self.assertEqual(self.report(job)["layers"]["G1"]["status"],"issue")
        self.assertNotIn("prototype_focus",self.report(job))
        with self.assertRaises(ProjectError):
            self.start(job,"not-eligible")
        self.assertEqual(self.sent,[])

    def test_in_flight_response_cannot_move_to_new_receipt(self):
        job = self.current()
        self.release.clear()
        self.start(job,"earlier")
        self.assertTrue(self.entered.wait(4))
        latest = self.api.request("POST",rule_checks.CHECK_ROUTE,dict(self.scope, source_id=job["source_id"],
            source_revision=job["source_revision"],base_revision=1,operation_id="new-check"))
        self.release.set()
        self.wait_for(lambda _: not self.server.execution.running)
        fresh = self.report(job)["prototype_focus"]
        self.assertEqual(fresh["receipt_id"],latest["result_id"])
        self.assertEqual(fresh["state"],"idle")
        self.assertNotIn("answers",fresh)
        with self.assertRaises(ProjectError):
            self.start(job,"old-receipt")

    def test_no_synthetic_answers_for_unsupported_content(self):
        blank = {k:dict(quote="",answer="") for k in focus.QUESTIONS}
        self.assertEqual(set(focus.parse(json.dumps(blank), GDD).values()), {"这份原稿尚未说明。"})
        for bad in (dict(blank, decision=dict(quote="",answer="invented")), {}, None, dict(blank, title={})):
            with self.assertRaises(NativeOutcome):
                focus.parse(json.dumps(bad),GDD)
