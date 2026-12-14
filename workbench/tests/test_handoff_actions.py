"""Exercise creator decisions over the Windows CLI and loopback (ADR-0011, ADR-0032)."""

from contextlib import closing
from http.client import HTTPConnection
import json
import os
import unittest
from unittest.mock import patch

from workbench import handoff_snapshot
from workbench.tests.gds_publication_fixture import publish_draft
from workbench.paths import ProjectError
from workbench.projects import DATABASE
from workbench.tests.test_handoff_combination import HandoffCombinationFixture
from workbench.tests.test_handoff_review import NAME
from workbench.tests import test_handoff_snapshots


RETURN_ROUTE = "/api/projects/handoff/return"


class HandoffActionsTests(HandoffCombinationFixture, unittest.TestCase):
    def ready(self):
        return test_handoff_snapshots.HandoffSnapshotTests.version_three(self)

    def decision_args(self, review, *options):
        return ("--project-id", review["project_id"], "--base-revision", str(review["project_revision"]),
                "--review-id", review["review_id"], *options)

    def return_item(self, review, item, operation, *options, reason="Replace the ambiguous map legend.", expected_exit=0):
        return self.selected("return-review-item", item["item_id"], reason, "--operation-id", operation,
                             *self.decision_args(review, *options), expected_exit=expected_exit)

    @staticmethod
    def item(review, label):
        return next(item for item in review["review_items"] if item["label"] == label)

    def test_return_reopens_and_blocks_only_the_unchanged_material(self):
        original, options = self.ready()
        test_handoff_snapshots.HandoffSnapshotTests.seed_snapshot(self, original, "synthetic-before-return")
        asset = self.project / "assets" / "map.png"
        data = asset.read_bytes()
        target = self.item(original, "assets/map.png")
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            receipt = self.return_item(original, target, "return-map", *options)
        self.assertEqual(receipt, {
            "decision": "return", "workspace_id": original["workspace_id"], "project_id": original["project_id"],
            "base_revision": original["project_revision"], "source_id": self.source["id"],
            "source_revision": self.source["revision"], "review_id": original["review_id"], "item": target,
            "operation_id": "return-map", "person": os.getlogin(), "reason": "Replace the ambiguous map legend.",
            "recorded_utc": receipt["recorded_utc"],
        })
        self.assertRegex(receipt["recorded_utc"], r"^\d{4}-\d{2}-\d{2}T.*\+00:00$")
        self.assertEqual(asset.read_bytes(), data)
        reopened = self.selected("review", *options)
        self.assertEqual(reopened, self.selected("review", *options))
        self.assertNotEqual(reopened["review_id"], original["review_id"])
        self.assertEqual(reopened["decisions"], [receipt])
        self.assertEqual(reopened["project_revision"], original["project_revision"])
        self.assertFalse(reopened["combination"]["ready_for_review"])
        blocker, = self.blockers(reopened)
        self.assertEqual((blocker["code"], blocker["item_id"]), ("review_item_returned", target["item_id"]))
        baseline = reopened["comparison"]["baseline"]
        self.assertEqual(baseline["confirmation_id"], "synthetic-before-return")
        self.assertEqual(baseline["review_id"], original["review_id"])
        self.assertEqual(reopened["comparison"]["sections"]["decisions"], {"before": [], "after": [receipt]})

        with self.index.project_observation(NAME) as (connection, *_):
            rows = connection.execute("SELECT portfolio FROM handoff_confirmation").fetchall()
        self.assertEqual([row["portfolio"] for row in rows],
                         [handoff_snapshot.canonical_portfolio(handoff_snapshot.review_portfolio(original))])
        asset.write_bytes(b"Different map legend")
        changed = self.selected("review", *options)
        self.assertEqual(changed["decisions"], [])
        self.assertNotEqual(self.item(changed, "assets/map.png")["item_id"], target["item_id"])
        self.assertIn("rule_evidence_required", {item["code"] for item in self.blockers(changed)})
        self.assertNotIn("review_item_returned", {item["code"] for item in self.blockers(changed)})
        self.assertEqual(self.return_item(original, target, "return-map", *options), receipt)
        self.assertEqual(self.return_item(original, target, "never-saved", *options, expected_exit=1)["error"]["code"],
                         "review_changed")

    def test_current_scope_required_and_replay_cannot_change_inputs_or_sign(self):
        current = self.selected("review")
        target = self.item(current, "gdd.md")
        self.selected("local01-check-gdd", "--operation-id", "new-check")
        refreshed = self.selected("review")
        self.assertEqual(current["project_revision"], refreshed["project_revision"])
        self.assertNotEqual(current["review_id"], refreshed["review_id"])
        self.assertEqual(self.return_item(current, target, "stale", expected_exit=1)["error"]["code"], "review_changed")
        db = self.project / DATABASE
        before = db.read_bytes()
        other = self.cli("create", "Tower")["project"]
        body = {"name": NAME, "project_id": refreshed["project_id"], "base_revision": refreshed["project_revision"],
                "source_id": self.source["id"], "source_revision": self.source["revision"],
                "review_id": refreshed["review_id"], "item_id": target["item_id"], "operation_id": "return-gdd",
                "reason": "Clarify the opening premise."}
        for extra, expected in (({"project_id": other["id"]}, "project_changed"),
                                ({"review_id": "e" * 64}, "review_changed"),
                                ({"item_id": "f" * 64}, "review_item_mismatch"),
                                ({"item_id": "../gdd.md"}, "invalid_review_item"),
                                ({"reason": " "}, "invalid_review_decision"),
                                ({"person": "Other User"}, "invalid_request")):
            with self.subTest(extra=extra), self.assertRaises(ProjectError) as failed:
                self.instance.request("POST", RETURN_ROUTE, {**body, **extra})
            self.assertEqual(failed.exception.code, expected)
        with closing(HTTPConnection("127.0.0.1", self.instance.port, timeout=3)) as connection:
            connection.request("POST", RETURN_ROUTE, json.dumps(body), {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 401)
                self.assertNotIn("decision", json.load(response))
        self.assertEqual(before, db.read_bytes())
        full_reason = chr(0x20BB7) * 1024
        full_selection = [f"m{index:02d}" + "x" * 61 for index in range(64)]
        self.assertEqual(len(full_reason.encode("utf-8")), 4096)
        largest = {**body, "reason": full_reason, "mechanics_result_id": "a" * 64,
                   "mechanic_ids": full_selection}
        with self.assertRaises(ProjectError) as bounded:
            self.instance.request("POST", RETURN_ROUTE, largest)
        self.assertEqual(bounded.exception.code, "review_evidence_mismatch")
        with self.assertRaises(ProjectError) as over_limit:
            self.instance.request("POST", RETURN_ROUTE, {**largest, "reason": full_reason + "x"})
        self.assertEqual(over_limit.exception.code, "invalid_review_decision")

        saved = self.instance.request("POST", RETURN_ROUTE, body)
        self.assertEqual(saved, self.instance.request("POST", RETURN_ROUTE, body))
        with self.assertRaises(ProjectError) as conflict:
            self.instance.request("POST", RETURN_ROUTE, {**body, "reason": "Different request."})
        self.assertEqual(conflict.exception.code, "operation_conflict")
        self.cli("chat", NAME, "Advance the project head without changing the returned source.")
        after = self.selected("review")
        self.assertIn(saved, after["decisions"])
        self.assertGreater(after["project_revision"], current["project_revision"])
        self.assertEqual(saved, self.instance.request("POST", RETURN_ROUTE, body))
        with self.assertRaises(ProjectError) as stale:
            self.instance.request("POST", RETURN_ROUTE, {**body, "operation_id": "older-head"})
        self.assertEqual(stale.exception.code, "review_changed")
        with self.index.project_observation(NAME) as (connection, *_):
            row = connection.execute("SELECT name FROM sqlite_schema WHERE name='handoff_confirmation'").fetchone()
        self.assertIsNone(row)

    def defer_observation(self, review, operation, *options, item=None, owner="Design Lead",
                          reason="Check polish after the current evidence pass.",
                          observation="Confirm that the optional harbor badge is legible.",
                          next_verification="Inspect the badge on the optional summary screen.", expected_exit=0):
        target = ("--item-id", item["item_id"]) if item is not None else ()
        return self.selected("defer-review-observation", observation, reason, owner, next_verification,
                             "--operation-id", operation, *target, *self.decision_args(review, *options),
                             expected_exit=expected_exit)

    def test_independent_observation_reopens_without_hiding_required_evidence(self):
        (self.project / "assets" / "map.png").unlink()
        original = self.selected("review")
        self.assertFalse(original["combination"]["ready_for_review"])
        self.assertIn("missing_file", {item["code"] for item in original["rule_evidence"]["layers"]["G1"]["findings"]})
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            receipt = self.defer_observation(original, "defer-polish")
        self.assertEqual(receipt["person"], os.getlogin())
        self.assertEqual(receipt["owner"], "Design Lead")
        self.assertEqual(receipt["next_verification"], "Inspect the badge on the optional summary screen.")
        self.assertEqual(receipt["item"]["label"], "Confirm that the optional harbor badge is legible.")
        self.assertEqual((receipt["decision"], receipt["target"]["kind"]), ("defer", "portfolio"))
        self.assertEqual((receipt["base_revision"], receipt["review_id"]),
                         (original["project_revision"], original["review_id"]))
        reopened = self.selected("review")
        self.assertEqual(reopened, self.selected("review"))
        self.assertEqual(reopened["decisions"], [receipt])
        self.assertNotEqual(reopened["review_id"], original["review_id"])
        self.assertEqual(self.blockers(reopened), self.blockers(original))
        self.assertEqual(reopened["rule_evidence"], original["rule_evidence"])
        self.assertFalse(reopened["combination"]["ready_for_review"])
        self.assertEqual(self.defer_observation(original, "defer-polish"), receipt)
        self.assertEqual(self.defer_observation(reopened, "defer-polish", owner="Other Lead",
                                               expected_exit=1)["error"]["code"], "operation_conflict")

    def test_deferral_rejects_core_foreign_incomplete_and_returned_targets(self):
        current, options = self.ready()
        direction = self.item(current, "visual")
        core, = (item for item in current["review_items"] if item["label"] == "G1")
        before = (self.project / DATABASE).read_bytes()
        for fields, code in (
            ({"item": core}, "review_item_not_deferrable"),
            ({"item": {"item_id": "c" * 64}}, "review_item_mismatch"),
            ({"owner": " "}, "invalid_review_decision"),
            ({"next_verification": " "}, "invalid_review_decision"),
            ({"observation": " "}, "invalid_review_decision"),
        ):
            with self.subTest(fields=fields):
                result = self.defer_observation(current, "not-saved", *options, expected_exit=1, **fields)
                self.assertEqual(result["error"]["code"], code)
        self.assertEqual((self.project / DATABASE).read_bytes(), before)

        note = self.defer_observation(current, "defer-visual", *options, item=direction)
        assessed = self.selected("review", *options)
        self.assertEqual(assessed["decisions"], [note])
        self.assertEqual(note["target"], direction)
        self.assertTrue(assessed["combination"]["ready_for_review"])
        returned = self.return_item(assessed, direction, "return-visual", *options)
        blocked = self.selected("review", *options)
        self.assertCountEqual(blocked["decisions"], [note, returned])
        self.assertFalse(blocked["combination"]["ready_for_review"])
        refusal = self.defer_observation(blocked, "cannot-defer-return", *options, item=direction, expected_exit=1)
        self.assertEqual(refusal["error"]["code"], "review_item_not_deferrable")
        self.assertEqual(self.defer_observation(current, "defer-visual", *options, item=direction), note)

    def test_returned_mechanic_survives_heading_carry_but_distinguishes_gameplay_edits(self):
        original, options = test_handoff_snapshots.HandoffSnapshotTests.version_three(self, "clue")
        target = self.item(original, "clue")
        receipt = self.return_item(original, target, "return-clue", *options)
        mechanics = original["combination"]["mechanics"]
        evidence = mechanics["mechanisms"][0]["facts"][0]["sources"][0]

        heading = self.gdd.replace("# 𠮷雾港", "# 𠮷雾港 with a different heading")
        self.edit_through_cli(heading)
        self.selected("local01-check-gdd", "--operation-id", "heading-rules")
        heading_selection = ("--mechanics-result-id", mechanics["result_id"], "--mechanic-id", "clue")
        reopened = self.selected("review", *heading_selection)
        rebound = reopened["combination"]["mechanics"]["mechanisms"][0]["facts"][0]["sources"][0]
        self.assertEqual(rebound["excerpt"], evidence["excerpt"])
        for field in ("source_id", "revision", "sha256", "start"):
            self.assertNotEqual(rebound[field], evidence[field])
        self.assertEqual(self.item(reopened, "clue"), target)
        self.assertEqual(reopened["decisions"], [receipt])
        self.assertFalse(reopened["combination"]["ready_for_review"])
        self.assertEqual([(blocker["code"], blocker.get("item_id")) for blocker in self.blockers(reopened)],
                         [("pillar_review_required", None), ("review_item_returned", target["item_id"])])

        gameplay = heading.replace("一条下次可用的线索", "两条下次可用的线索")
        self.assertNotEqual(gameplay, heading)
        self.edit_through_cli(gameplay)
        self.selected("local01-check-gdd", "--operation-id", "gameplay-rules")
        updated = self.selected("review", *heading_selection)
        self.assertNotEqual(self.item(updated, "clue")["item_id"], target["item_id"])
        self.assertEqual(updated["decisions"], [])
        self.assertFalse(updated["combination"]["ready_for_review"])
        self.assertIn("mechanic_outcome_required", {blocker["code"] for blocker in self.blockers(updated)})

    def edit_through_cli(self, text):
        path = self.root / "design.txt"
        path.write_bytes(text.encode("utf-8"))
        saved = self.cli("import-txt", NAME, str(path), "--edit-source-id", self.source["id"])
        self.assertEqual(saved["status"], "current")
        self.source = next(source for source in self.cli("open", NAME)["project"]["design_inputs"]
                           if source["kind"] == "intake" and source["revision"] == saved["revision"])

    def test_parallel_gdds_isolate_receipts_and_accepted_heading_preserves_direction(self):
        accepted = self.source
        store, draft = self.start("parallel-gdd", "draft", workflow_id="gds-gdd", prompt="Prepare parallel material.")
        artifacts = (("gdd.md", self.gdd), ("epics.md", "# Epics"), ("decision-log.md", "# Decisions"))
        publish_draft(store, draft, artifacts)
        candidate, = (source for source in self.cli("open", NAME)["project"]["design_inputs"]
                      if source["kind"] == "generated")
        accepted_review = self.selected("review")
        rule = self.item(accepted_review, "G2")
        direction = self.item(accepted_review, "visual")
        deferred = self.defer_observation(accepted_review, "defer-direction", item=direction)
        review_with_defer = self.selected("review")
        returned = self.return_item(review_with_defer, rule, "return-accepted-rule")
        direction_return = self.return_item(self.selected("review"), direction, "return-accepted-direction")

        self.source = candidate
        parallel = self.selected("review")
        self.assertEqual(self.item(parallel, "G2"), rule)
        self.assertEqual(self.item(parallel, "visual"), direction)
        self.assertEqual(parallel["decisions"], [])
        self.assertNotIn("review_item_returned", {blocker["code"] for blocker in self.blockers(parallel)})

        self.source = accepted
        self.edit_through_cli(self.gdd.replace("# 𠮷雾港", "# A different title for the same GDD"))
        successor = self.selected("review")
        self.assertEqual(self.item(successor, "visual"), direction)
        self.assertCountEqual(successor["decisions"], [deferred, returned, direction_return])
        self.assertEqual({blocker["item_id"] for blocker in self.blockers(successor)
                          if blocker["code"] == "review_item_returned"}, {rule["item_id"], direction["item_id"]})

        self.assertEqual(self.item(successor, "G2"), rule)
        self.edit_through_cli(self.gdd.replace("No shared values.", "No shared prices or limits."))
        changed = self.selected("review")
        self.assertNotEqual(self.item(changed, "G2"), rule)
        self.assertNotIn(returned, changed["decisions"])

    def test_replay_ignores_mechanic_argument_order_with_the_same_operation(self):
        original, options = test_handoff_snapshots.HandoffSnapshotTests.version_three(self, "flip", "clue")
        target = self.item(original, "clue")
        receipt = self.return_item(original, target, "ordered-return", *options)
        combined = original["combination"]
        reverse = self.selection(combined["mechanics"], combined["pillars"], "clue", "flip")
        self.assertEqual(self.return_item(original, target, "ordered-return", *reverse), receipt)
        rejection = self.return_item(original, target, "ordered-return", *reverse, reason="Changed reason.",
                                     expected_exit=1)
        self.assertEqual(rejection["error"]["code"], "operation_conflict")

    def test_deferral_accepts_four_full_chinese_fields_and_rejects_oversized_text(self):
        observed = self.selected("review")
        text = "核" * 1365 + "x"
        self.assertEqual(len(text.encode("utf-8")), 4096)
        fields = ("observation", "owner", "reason", "next_verification")
        details = dict.fromkeys(fields, text)
        for field in fields:
            rejected = self.defer_observation(observed, "long-deferral", **{**details, field: text + "x"},
                                              expected_exit=1)
            self.assertEqual(rejected["error"]["code"], "invalid_review_decision")
        saved = self.defer_observation(observed, "long-deferral", **details)
        self.assertEqual(saved["item"]["label"], text)
        self.assertEqual({field: saved[field] for field in ("owner", "reason", "next_verification")},
                         dict.fromkeys(("owner", "reason", "next_verification"), text))
        self.assertEqual(self.selected("review")["decisions"], [saved])

    def test_legacy_exact_mechanic_receipt_is_retained_when_the_projection_matches(self):
        original, options = self.ready()
        with patch("workbench.handoff_actions._mechanic_material", side_effect=lambda mechanic, quantities: mechanic):
            exact = self.selected("review", *options)
            old_item = self.item(exact, "flip")
            saved = self.return_item(exact, old_item, "legacy-return", *options)
        current = self.selected("review", *options)
        self.assertNotEqual(self.item(current, "flip")["item_id"], old_item["item_id"])
        self.assertEqual(current["decisions"], [saved])
        blocker, = self.blockers(current)
        self.assertEqual((blocker["code"], blocker["item_id"]),
                         ("review_item_returned", self.item(current, "flip")["item_id"]))
        self.assertEqual(self.return_item(original, old_item, "legacy-return", *options), saved)
