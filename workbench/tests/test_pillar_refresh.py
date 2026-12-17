"""ADR-0044/45. Refresh only the original current revision, through the service."""
from threading import Event
from unittest.mock import patch
import unittest

from workbench import gdd_focus, operation_access, rule_checks
from workbench.tests import pillar_fixtures
from workbench.tests.test_pillar_feedback import ReviewService
from workbench.tests.test_gdd_focus import reply


class RefreshTests(ReviewService, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.focus_count = 0
        self.bad = False
        self.bad_review = False
        self.entered = Event()
        self.release = Event()
        self.release.set()
        self.addCleanup(self.release.set)

    def respond(self, work, directory):
        if work.task["role"] != gdd_focus.ROLE:
            output = super().respond(work, directory)
            return {"text": "{}"} if work.pillars and self.bad_review else output
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        self.focus_count += 1
        self.entered.set()
        self.release.wait(6)
        return reply("missingquote" if self.bad else pillar_fixtures.PILLAR, self.focus_count)

    def refresh(self, job, op):
        return self.post(gdd_focus.ROUTE, source_id=job["source_id"], source_revision=job["source_revision"],
                         operation_id=op, receipt_id=job["result_id"])

    def test_refresh_preserves_decisions_reuses_mechanics_and_coalesces(self):
        self.save()
        layer, mechanics, original = self.done()
        old = self.review(original)["review"]
        self.decide(original, old, "cross_pillar_conflicts", "keep", choice="retain_tension", tension_scope="Demo")
        self.release.clear()
        first = self.refresh(layer, "one")
        self.assertTrue(self.entered.wait(4))
        self.assertEqual(self.refresh(layer, "two")["task_id"], first["task_id"])
        self.release.set()
        self.done(4)
        self.assertEqual(len(self.inputs), 2)
        self.assertIn("decision answer 1", self.inputs[-1])
        self.assertEqual(self.refresh(layer, "one")["task_id"], first["task_id"])
        self.assertEqual(len(self.rows()), 4)
        jobs = self.report(layer)["save_evidence"]["jobs"]
        self.assertEqual(jobs[-1]["mechanics_result_id"], mechanics["result_id"])
        self.assertEqual(jobs[-1]["focus_task_id"], first["task_id"])
        self.assertEqual(len(jobs[-2]["review"]["dispositions"]), 1)
        self.assertFalse(jobs[-1]["review"]["dispositions"])
        self.assertEqual(jobs[1]["dispatches"], 1)
        self.assertEqual(len(self.report(layer)["history"]), 1)

    def test_new_check_failure_preserves_prior_answers_only_for_same_input(self):
        self.save()
        layer, _, _ = self.done()
        self.refresh(layer, "first")
        self.done(4)
        self.bad = True
        with patch.object(operation_access, "browser_action", return_value=True):
            self.post(rule_checks.CHECK_ROUTE, operation_id="check-failure", source_id=layer["source_id"],
                      source_revision=layer["source_revision"], base_revision=1)
        self.wait_for(lambda _: self.report(layer)["prototype_focus"]["state"] == "failed")
        self.assertEqual(self.report(layer)["prototype_focus"]["answers"]["minimum"], "minimum answer 1")
        self.assertEqual(len(self.inputs), 2)

    def test_check_replay_focus_and_review_failure(self):
        self.save()
        layer, mechanics, original = self.done()
        with patch.object(operation_access,"browser_action",return_value=True):
            body = dict(operation_id="check-2", source_id=layer["source_id"],
                        source_revision=layer["source_revision"], base_revision=1)
            receipt = self.post(rule_checks.CHECK_ROUTE, **body)
            self.assertEqual(self.post(rule_checks.CHECK_ROUTE, **body), receipt)
        self.done(4)
        self.assertEqual(len(self.inputs), 2)
        self.assertEqual(self.focus_count, 1)
        self.bad = True
        self.refresh({**layer,"result_id":receipt["result_id"]}, "bad")
        self.wait_for(lambda _: self.report(layer)["prototype_focus"]["state"] == "failed")
        self.assertEqual(len(self.inputs), 2)
        view = self.report(layer)
        self.assertEqual(view["prototype_focus"]["state"],"failed")
        self.assertEqual(view["prototype_focus"]["answers"]["decision"],"decision answer 1")
        self.bad = False
        self.bad_review = True
        self.refresh({**layer,"result_id":receipt["result_id"]}, "bad-review")
        self.wait_for(lambda rows: rows[-1]["state"]=="failed")
        jobs = self.report(layer)["save_evidence"]["jobs"]
        self.assertEqual(jobs[-1]["kind"],"pillars")
        self.assertTrue(jobs[-1]["retry"])
        self.assertIn("review",jobs[-2])
        self.assertEqual(jobs[1]["dispatches"],1)
