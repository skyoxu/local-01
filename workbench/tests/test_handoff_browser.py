"""Exercise paired handoff review against the Windows loopback (AD-2, AD-5, ADR-0032)."""

from contextlib import closing
from http.client import HTTPConnection
import json
import os
import unittest
from unittest.mock import patch

from workbench import handoff_confirm
from workbench.projects import DATABASE

from workbench.browser import CONNECT_ROUTE, IDENTITY_ROUTE, TICKET_ROUTE
from workbench.handoff_actions import DEFER_ROUTE, RETURN_ROUTE
from workbench.handoff_review import ROUTE
from workbench.tests.test_handoff_combination import DIRECTION
from workbench.tests.test_handoff_review import GDD, HandoffReviewFixture, NAME


class HandoffBrowserTests(HandoffReviewFixture, unittest.TestCase):
    gdd = GDD + DIRECTION

    def send(self, route, body=None, *, method="POST", headers=None):
        with closing(HTTPConnection("127.0.0.1", self.instance.port, timeout=5)) as client:
            client.request(method, route, body, headers or {})
            with client.getresponse() as response:
                return response.status, response.read().decode("utf-8")

    def pair(self):
        ticket = self.instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
        status, html = self.send(CONNECT_ROUTE, "ticket=" + ticket, headers={
            "Origin": "null", "Content-Type": "application/x-www-form-urlencoded",
        })
        self.assertEqual(status, 200)
        line = next(line for line in html.splitlines() if line.startswith("sessionStorage."))
        session = json.loads(line.split(", ", 1)[1].removesuffix(");"))
        headers = {"Authorization": "Local01Browser " + session, "Sec-Fetch-Site": "same-origin"}
        status, raw = self.send(IDENTITY_ROUTE, method="GET", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["workspace_id"], self.instance.workspace_id)
        return {**headers, "Origin": self.instance.url, "Content-Type": "application/json"}

    def selection(self):
        return {"name": NAME, "project_id": self.opened["id"], "source_id": self.source["id"],
                "source_revision": self.source["revision"]}

    def test_paired_review_matches_cli_and_requires_project_and_own_origin(self):
        body = self.selection()
        status, raw = self.send(ROUTE, json.dumps(body), headers={"Content-Type": "application/json"})
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (401, "not_authenticated"))
        paired = self.pair()
        status, raw = self.send(ROUTE, json.dumps(body), headers=paired)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw), self.selected("review"))
        discovery = {**body, "source_id": None, "source_revision": None}
        status, raw = self.send(ROUTE, json.dumps(discovery), headers=paired)
        self.assertEqual((status, json.loads(raw)), (200, self.cli("review", NAME)))

        foreign = self.cli("create", "Other")["project"]["id"]
        for parameters, headers, expected in (
            ({key: value for key, value in body.items() if key != "project_id"}, paired, (400, "invalid_request")),
            ({**body, "project_id": ""}, paired, (400, "invalid_request")),
            ({**body, "project_id": foreign}, paired, (409, "project_changed")),
            (body, {**paired, "Origin": "https://example.test"}, (403, "invalid_origin")),
            (body, {key: value for key, value in paired.items() if key != "Origin"}, (403, "invalid_origin")),
            (body, {**paired, "Sec-Fetch-Site": "cross-site"}, (403, "invalid_origin")),
        ):
            with self.subTest(expected=expected):
                status, raw = self.send(ROUTE, json.dumps(parameters), headers=headers)
                self.assertEqual((status, json.loads(raw)["error"]["code"]), expected)

    def test_workbench_serves_the_review_panel_and_script(self):
        status, page = self.send("/", method="GET")
        self.assertEqual(status, 200)
        self.assertIn('id="handoff-review"', page)
        self.assertIn('id="handoff-return-form"', page)
        self.assertIn('id="handoff-defer-form"', page)
        self.assertLess(page.index('src="/workspace-request.js"'), page.index('src="/workspace.js"'))
        for control in ("prepare", "confirm", "prepared-reopen", "confirmation-receipt", "export-id", "export"):
            self.assertIn(f'id="handoff-{control}"', page)
        for script in ("handoff-review.js", "handoff-review-view.js", "handoff-decisions.js",
                       "handoff-confirmation-records.js", "handoff-confirmation.js", "handoff-export.js",
                       "workspace-request.js"):
            with self.subTest(script=script):
                self.assertIn('src="/' + script + '"', page)
                status, code = self.send("/" + script, method="GET")
                self.assertEqual(status, 200)
                self.assertIn('"use strict";', code)

    def test_only_paired_creator_can_return_the_exact_passage_and_recover_its_receipt(self):
        self.selected("local01-check-gdd", "--operation-id", "return-browser-check")
        report = self.selected("review")
        passage = next(item for item in report["review_items"] if item["kind"] == "passage")
        body = {**self.selection(), **report["combination"]["selection"], "item_id": passage["item_id"],
                "review_id": report["review_id"], "base_revision": report["project_revision"],
                "operation_id": "return-browser-passage", "reason": "Clarify the cited source sentence."}
        paired = self.pair()
        for route, request, headers, expected in (
            (RETURN_ROUTE, body, {"Content-Type": "application/json"}, (401, "not_authenticated")),
            (RETURN_ROUTE, body, {**paired, "Origin": "https://example.test"}, (403, "invalid_origin")),
            (RETURN_ROUTE, {**body, "person": "Someone else"}, paired, (400, "invalid_request")),
            (handoff_confirm.ROUTE, body, paired, (400, "invalid_request")),
        ):
            with self.subTest(expected=expected):
                status, raw = self.send(route, json.dumps(request), headers=headers)
                self.assertEqual((status, json.loads(raw)["error"]["code"]), expected)
        # ADR-0035. An invalid payload cannot change the reviewed version.
        database = self.project / DATABASE
        baseline = database.read_bytes()
        with patch("workbench.operation_access.verified_owner", return_value="fixture-owner") as verified:
            status, raw = self.send(handoff_confirm.ROUTE, json.dumps(body), headers=paired)
            self.assertEqual((status, json.loads(raw)["error"]["code"]), (400, "invalid_request"))
            verified.assert_called_once_with()
        self.assertEqual(database.read_bytes(), baseline)
        status, raw = self.send(RETURN_ROUTE, json.dumps(body), headers=paired)
        self.assertEqual(status, 200)
        receipt = json.loads(raw)
        self.assertEqual(receipt["item"], passage)
        self.assertEqual(receipt["person"], os.getlogin())
        self.assertEqual(receipt["review_id"], body["review_id"])

        reopened = self.selected("review")
        self.assertEqual(reopened["decisions"], [receipt])
        self.assertNotEqual(reopened["review_id"], body["review_id"])
        self.assertFalse(reopened["combination"]["ready_for_review"])
        status, raw = self.send(RETURN_ROUTE, json.dumps(body), headers=paired)
        self.assertEqual((status, json.loads(raw)), (200, receipt))
        status, raw = self.send(RETURN_ROUTE, json.dumps({**body, "operation_id": "new-stale-request"}), headers=paired)
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (409, "review_changed"))

    def test_paired_deferral_keeps_rule_and_return_blockers_and_recovers_both_target_kinds(self):
        self.selected("local01-check-gdd", "--operation-id", "defer-browser-check")
        original = self.selected("review")
        by_label = {item["label"]: item for item in original["review_items"]}
        visual, interaction = by_label["visual"], by_label["interaction"]
        self.assertIn(visual["item_id"], original["defer_targets"])
        self.assertIn(interaction["item_id"], original["defer_targets"])
        paired = self.pair()

        def observed(report, operation, **fields):
            return {**self.selection(), **report["combination"]["selection"], "review_id": report["review_id"],
                    "base_revision": report["project_revision"], "operation_id": operation, **fields}

        return_body = observed(original, "return-browser-visual", item_id=visual["item_id"], reason="Fix the low contrast.")
        status, raw = self.send(RETURN_ROUTE, json.dumps(return_body), headers=paired)
        self.assertEqual(status, 200)
        returned = json.loads(raw)
        blocked = self.selected("review")
        self.assertNotIn(visual["item_id"], blocked["defer_targets"])
        self.assertIn(interaction["item_id"], blocked["defer_targets"])
        self.assertIn("review_item_returned", {item["code"] for item in blocked["combination"]["blockers"]})
        fields = {"observation": "Review a decorative accent later.", "owner": "Design",
                  "next_verification": "Read the revised hallway mock-up.", "reason": "The accent is optional."}
        independent = observed(blocked, "browser-independent", **fields)
        for body, headers, expected in (
            (independent, {"Content-Type": "application/json"}, (401, "not_authenticated")),
            (independent, {**paired, "Origin": "https://example.test"}, (403, "invalid_origin")),
            ({**independent, "item_id": by_label["G1"]["item_id"]}, paired, (400, "review_item_not_deferrable")),
            ({**independent, "item_id": visual["item_id"]}, paired, (400, "review_item_not_deferrable")),
            ({**independent, "owner": " "}, paired, (400, "invalid_review_decision")),
        ):
            with self.subTest(expected=expected):
                status, raw = self.send(DEFER_ROUTE, json.dumps(body), headers=headers)
                self.assertEqual((status, json.loads(raw)["error"]["code"]), expected)
        status, raw = self.send(DEFER_ROUTE, json.dumps(independent), headers=paired)
        independent_receipt = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(independent_receipt["target"]["kind"], "portfolio")
        self.assertEqual(independent_receipt["target"]["item_id"], blocked["defer_portfolio_target_id"])
        self.assertIsNone(self.cli("review", NAME)["defer_portfolio_target_id"])
        self.assertEqual(independent_receipt["person"], os.getlogin())

        intermediate = self.selected("review")
        linked = observed(intermediate, "browser-linked", item_id=interaction["item_id"],
                          **{**fields, "observation": "Fine-tune a secondary prompt after the core flow."})
        status, raw = self.send(DEFER_ROUTE, json.dumps(linked), headers=paired)
        linked_receipt = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(linked_receipt["target"], interaction)
        self.assertEqual(linked_receipt["owner"], fields["owner"])
        self.assertEqual(linked_receipt["next_verification"], fields["next_verification"])
        reopened = self.selected("review")
        self.assertCountEqual(reopened["decisions"], [returned, independent_receipt, linked_receipt])
        self.assertEqual(reopened["combination"]["blockers"], blocked["combination"]["blockers"])
        self.assertEqual(reopened["rule_evidence"], blocked["rule_evidence"])
        self.assertFalse(reopened["combination"]["ready_for_review"])
        for request, receipt in ((independent, independent_receipt), (linked, linked_receipt)):
            status, raw = self.send(DEFER_ROUTE, json.dumps(request), headers=paired)
            self.assertEqual((status, json.loads(raw)), (200, receipt))
