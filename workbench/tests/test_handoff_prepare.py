"""Verify prepared handoff reviews through the Windows CLI and authenticated loopback."""

import json
import unittest
from unittest.mock import patch

from workbench import handoff_prepare, handoff_confirm, delivery_selection
from workbench.paths import ProjectError
from workbench.tests import historical_handoff as history
from workbench.handoff_prepare import PREPARE_ROUTE, PREPARED_ROUTE
from workbench.projects import DATABASE
from workbench.tests import test_handoff_browser
from workbench.tests.test_handoff_combination import HandoffCombinationFixture
from workbench.tests.test_handoff_review import NAME


class ReviewRequests(HandoffCombinationFixture):
    send = test_handoff_browser.HandoffBrowserTests.send
    pair = test_handoff_browser.HandoffBrowserTests.pair

    def seen_review(self, *ids, ux=None, tag="ready"):
        self.selected("local01-check-gdd", "--operation-id", f"{tag}-rules")
        mechanics = self.save_mechanics(f"{tag}-mechanics")
        task, pillars = self.save_pillars(f"{tag}-pillars")
        self.resolve_pillars(task, pillars)
        options = self.selection(mechanics, pillars, *(ids or ["flip"]), ux=ux)
        review = self.selected("review", *options)
        self.assertTrue(review["combination"]["ready_for_review"], self.blockers(review))
        return review, options

    def prepare_body(self, review):
        baseline = review["comparison"]["baseline"]
        return {**review["combination"]["selection"], "name": NAME, "project_id": review["project_id"],
                "source_id": review["source"]["id"], "source_revision": review["source"]["revision"],
                "base_revision": review["project_revision"], "review_id": review["review_id"],
                "baseline_confirmation_id": baseline["confirmation_id"] if baseline is not None else None}

    def prepare_cli(self, review, *options, expected_exit=0):
        baseline = review["comparison"]["baseline"]
        baseline_args = ("--baseline-confirmation-id", baseline["confirmation_id"]) if baseline else ()
        return self.selected("prepare-review", "--project-id", review["project_id"], "--review-id", review["review_id"],
                             "--base-revision", str(review["project_revision"]), *baseline_args, *options,
                             expected_exit=expected_exit)

    def table_exists(self, table):
        with self.index.project_observation(NAME) as (connection, *_):
            return connection.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (table,)).fetchone() is not None


class LegacyReplayTests(ReviewRequests, unittest.TestCase):
    def test_generation_zero_only_replays_preexisting_preparations_and_confirmations(self):
        review, options = self.seen_review()
        scope = (self.instance.workspace_id, self.opened["id"])
        with self.index.project_observation(NAME) as (db, *_):
            self.assertEqual(delivery_selection.active(db, scope)["generation"], 0)
        body = self.prepare_body(review)
        before = (self.project / DATABASE).read_bytes()
        failure = self.prepare_cli(review, *options, expected_exit=1)
        self.assertEqual(failure["error"]["code"], "delivery_preflight_required")
        with self.assertRaises(ProjectError) as failure:
            self.instance.request("POST", PREPARE_ROUTE, body)
        self.assertEqual(failure.exception.code, "delivery_preflight_required")
        self.assertEqual((self.project / DATABASE).read_bytes(), before)
        prepared = history.preparation(self.index, body)
        self.assertEqual(self.prepare_cli(review, *options), prepared)
        request = dict(name=NAME, project_id=scope[1], preparation_id=prepared["preparation_id"],
                       review_id=review["review_id"], base_revision=review["project_revision"],
                       operation_id="old-confirm", confirmed=True)
        with patch("workbench.operation_access.verified_owner", return_value="historical-fixture"):
            with self.assertRaises(ProjectError) as failure:
                self.instance.request("POST", handoff_confirm.ROUTE, request)
            self.assertEqual(failure.exception.code, "delivery_preflight_required")
            self.assertFalse(self.table_exists("handoff_confirmation"))
            receipt = history.confirmation(self.index, request)
            before = (self.project / DATABASE).read_bytes()
            self.assertEqual(self.instance.request("POST", handoff_confirm.ROUTE, request), receipt)
            with self.assertRaises(ProjectError) as failure:
                self.instance.request("POST", handoff_confirm.ROUTE, dict(request, operation_id="new-alias"))
            self.assertEqual(failure.exception.code, "delivery_preflight_required")
            self.assertEqual((self.project / DATABASE).read_bytes(), before)


class PreparedReviewFixture(ReviewRequests):
    def setUp(self):
        super().setUp()
        for module, name, writer in ((handoff_prepare, "prepare", history.preparation),
                                     (handoff_confirm, "request", history.confirmation)):
            self.enterContext(patch.object(module, name,
                history.historical(writer, getattr(module, name), self.instance.workspace_id)))


class PreparedReviewTests(PreparedReviewFixture, unittest.TestCase):
    def test_cli_persists_only_observed_reference_and_reopens_it_after_draft_change(self):
        review, options = self.seen_review("flip", "clue")
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            prepared = self.prepare_cli(review, *options)
            self.assertEqual(self.prepare_cli(review, *options), prepared)
            self.assertEqual(self.instance.request("POST", PREPARE_ROUTE, self.prepare_body(review)), prepared)
        self.assertEqual((prepared["status"], prepared["review_id"], prepared["source_id"]),
                         ("prepared", review["review_id"], self.source["id"]))
        self.assertEqual(prepared["portfolio"]["selection"]["mechanic_ids"], ["clue", "flip"])
        self.assertTrue(self.table_exists("handoff_preparation"))
        self.assertFalse(self.table_exists("handoff_confirmation"))
        self.assertEqual(self.selected("review", *options), review)
        self.edit(self.gdd + "\r\nA changed draft.\r\n")
        lookup = ("prepared-review", NAME, prepared["preparation_id"], "--project-id", self.opened["id"])
        self.assertEqual(self.cli(*lookup), prepared)
        with self.index.project_observation(NAME) as (connection, *_):
            self.assertEqual(connection.execute("SELECT count(*) FROM handoff_preparation").fetchone()[0], 1)
        self.assertFalse(self.table_exists("handoff_confirmation"))

    def test_ineligible_or_stale_reviews_do_not_create_a_preparation(self):
        original = self.selected("review")
        database = self.project / DATABASE
        before = database.read_bytes()
        failure = self.prepare_cli(original, expected_exit=1)
        self.assertEqual(failure["error"]["code"], "review_ineligible")
        self.assertEqual(database.read_bytes(), before)
        self.assertFalse(self.table_exists("handoff_preparation"))
        review, options = self.seen_review()
        self.selected("local01-check-gdd", "--operation-id", "new-rule-receipt")
        failure = self.prepare_cli(review, *options, expected_exit=1)
        self.assertEqual(failure["error"]["code"], "review_changed")
        self.assertFalse(self.table_exists("handoff_preparation"))

    def test_paired_prepare_and_read_reject_wrong_origin_or_project(self):
        review, _ = self.seen_review()
        body = self.prepare_body(review)
        paired = self.pair()
        other = self.cli("create", "Other")["project"]["id"]
        for request, headers, expected in (
            (body, {"Content-Type": "application/json"}, (401, "not_authenticated")),
            (body, {**paired, "Origin": "https://example.test"}, (403, "invalid_origin")),
            ({**body, "project_id": other}, paired, (409, "project_changed")),
            ({**body, "baseline_confirmation_id": "foreign-confirmation"}, paired, (409, "review_changed")),
            ({**body, "confirmed": True}, paired, (400, "invalid_request")),
        ):
            with self.subTest(expected=expected):
                status, raw = self.send(PREPARE_ROUTE, json.dumps(request), headers=headers)
                self.assertEqual((status, json.loads(raw)["error"]["code"]), expected)
        self.assertFalse(self.table_exists("handoff_preparation"))

        status, raw = self.send(PREPARE_ROUTE, json.dumps(body), headers=paired)
        self.assertEqual(status, 200)
        prepared = json.loads(raw)
        reference = {"name": NAME, "project_id": self.opened["id"], "preparation_id": prepared["preparation_id"]}
        status, raw = self.send(PREPARED_ROUTE, json.dumps(reference), headers=paired)
        self.assertEqual((status, json.loads(raw)), (200, prepared))
        status, raw = self.send(PREPARED_ROUTE, json.dumps({**reference, "name": "Other", "project_id": other}), headers=paired)
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (404, "unknown_prepared_review"))
        self.assertFalse(self.table_exists("handoff_confirmation"))
