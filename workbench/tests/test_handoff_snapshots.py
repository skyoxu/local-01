"""Exercise E05.1 snapshots through the Windows CLI and loopback (ADR-0011, ADR-0032)."""

from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from workbench.handoff_review import request as review_request
from workbench.projects import DATABASE
from workbench.tests.test_handoff_combination import HandoffCombinationFixture
from workbench.tests.test_handoff_review import NAME


FIXTURE_CREATOR = "Synthetic fixture creator, not a human H1"
FIXTURE_TIME = "2026-12-10T00:00:00Z"


class HandoffSnapshotTests(HandoffCombinationFixture, unittest.TestCase):
    def version_three(self, *mechanic_ids):
        self.cli("chat", NAME, "Prepare the isolated v3 fixture.")
        self.source = self.edit(self.gdd)
        self.selected("local01-check-gdd", "--operation-id", "v3-rules")
        mechanics = self.save_mechanics("v3-mechanics")
        task, pillars = self.save_pillars("v3-pillars")
        self.resolve_pillars(task, pillars)
        options = self.selection(mechanics, pillars, *(mechanic_ids or ("flip",)))
        report = self.selected("review", *options)
        self.assertEqual((report["project_revision"], report["source"]["revision"]), (3, 3))
        self.assertTrue(report["combination"]["ready_for_review"], self.blockers(report))
        return report, options

    def seed_snapshot(self, report, confirmation_id, **scope):
        from workbench import handoff_snapshot

        portfolio = handoff_snapshot.review_portfolio({**report, **scope})
        payload = handoff_snapshot.canonical_portfolio(portfolio)
        review_id = sha256(payload.encode("utf-8")).hexdigest()
        if not scope:
            self.assertEqual(review_id, report["review_id"])
        self.assertNotIn("source_choices", portfolio)
        self.assertNotIn("comparison", portfolio)
        self.assertNotIn("choices", portfolio)
        self.assertTrue(all("text" not in document for document in portfolio["documents"].values()))
        # Seed immutable test data directly; the application performs no confirmation.
        with self.index.project_transaction(NAME, self.opened["id"]) as (connection, _):
            connection.execute(handoff_snapshot.CONFIRMATION_TABLE_SQL)
            connection.execute(
                """INSERT INTO handoff_confirmation
                   (workspace_id, project_id, confirmation_id, review_id, creator, confirmed_utc, portfolio)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (portfolio["workspace_id"], portfolio["project_id"], confirmation_id, review_id, FIXTURE_CREATOR,
                 FIXTURE_TIME, payload),
            )

    def test_first_review_distinguishes_selection_and_never_creates_confirmation_table(self):
        database = self.project / DATABASE
        before = database.read_bytes()
        missing = self.cli("review", NAME)
        self.assertEqual(missing["selection_status"], "selection_required")
        self.assertIsNone(missing["review_id"])
        self.assertEqual(missing["comparison"], {
            "status": "selection_required", "baseline": None, "documents": [], "locator_rebinds": [], "sections": {},
        })
        selected = self.selected("review")
        self.assertEqual(selected["selection_status"], "selected")
        self.assertRegex(selected["review_id"], r"^[a-f0-9]{64}$")
        self.assertEqual(selected["comparison"], {
            "status": "no_confirmation", "baseline": None, "documents": [], "locator_rebinds": [], "sections": {},
        })
        with self.index.project_observation(NAME) as (connection, *_):
            self.assertIsNone(connection.execute(
                "SELECT name FROM sqlite_schema WHERE name='handoff_confirmation'"
            ).fetchone())
        self.assertEqual(before, database.read_bytes())

    def test_reopening_v4_compares_to_the_immutable_synthetic_v3(self):
        self.gdd += "\r\n[Notes](assets/notes.txt)\r\n"
        prior, options = self.version_three()
        self.seed_snapshot(prior, "synthetic-fixture-v3")
        unchanged = self.selected("review", *options)
        self.assertEqual(unchanged["review_id"], prior["review_id"])
        baseline = {
            "confirmation_id": "synthetic-fixture-v3", "review_id": prior["review_id"],
            "project_revision": 3, "source_revision": 3, "creator": FIXTURE_CREATOR, "confirmed_utc": FIXTURE_TIME,
        }
        self.assertEqual(unchanged["comparison"], {
            "status": "unchanged", "baseline": baseline, "documents": [], "locator_rebinds": [], "sections": {},
        })

        changed_gdd = self.gdd.replace("青灰浓雾", "橙色沙尘")
        self.source = self.edit(changed_gdd)
        new_map = b"new v4 map"
        (self.project / "assets" / "map.png").write_bytes(new_map)
        # The confirmed GDD lives in the saved snapshot even after the old draft path changes.
        (self.project / "gdd.md").write_bytes(b"unrelated current path")
        database = self.project / DATABASE
        before = database.read_bytes()
        draft = self.selected("review")
        self.assertEqual(draft, self.selected("review"))
        self.assertEqual((draft["project_revision"], draft["source"]["revision"]), (4, 4))
        self.assertNotEqual(draft["review_id"], prior["review_id"])
        diff = draft["comparison"]
        self.assertEqual((diff["status"], diff["baseline"]), ("changed", baseline))
        files = {item["name"]: item for item in diff["documents"]}
        self.assertEqual(set(files), {"design.txt", "assets/map.png"})
        for name in files:
            for key, report in (("before", prior), ("after", draft)):
                expected = next(item for item in report["documents"] if item["name"] == name)
                self.assertEqual(files[name][key], {k: v for k, v in expected.items() if k != "text"})
        old_notes, new_notes = (next(item for item in report["documents"] if item["name"] == "assets/notes.txt")
                                for report in (prior, draft))
        self.assertEqual({k: v for k, v in old_notes.items() if k != "document_id"},
                         {k: v for k, v in new_notes.items() if k != "document_id"})
        self.assertNotEqual(old_notes["document_id"], new_notes["document_id"])
        self.assertEqual(diff["locator_rebinds"], [{"name": "assets/notes.txt",
                                                    "before_document_id": old_notes["document_id"],
                                                    "after_document_id": new_notes["document_id"]}])
        self.assertEqual(diff["sections"]["project_revision"], {"before": 3, "after": 4})
        self.assertEqual(diff["sections"]["source"], {"before": prior["source"], "after": draft["source"]})
        self.assertEqual(diff["sections"]["rule_evidence"],
                         {"before": prior["rule_evidence"], "after": draft["rule_evidence"]})
        self.assertEqual(diff["sections"]["selection"]["before"], prior["combination"]["selection"])
        self.assertTrue(diff["sections"]["readiness"]["before"]["ready_for_review"])
        self.assertFalse(diff["sections"]["readiness"]["after"]["ready_for_review"])
        self.assertEqual(before, database.read_bytes())
        self.assertEqual((self.project / "assets" / "map.png").read_bytes(), new_map)
        self.assertEqual((self.project / "assets" / "notes.txt").read_bytes(), self.originals["assets/notes.txt"])

    def test_reversing_mechanic_arguments_keeps_identity_and_comparison(self):
        prior, _ = self.version_three("flip", "clue")
        self.seed_snapshot(prior, "synthetic-fixture-v3")
        combination = prior["combination"]
        reverse = self.selection(combination["mechanics"], combination["pillars"], "clue", "flip")
        reopened = self.selected("review", *reverse)
        self.assertEqual(reopened["combination"]["selection"]["mechanic_ids"], ["clue", "flip"])
        self.assertEqual(reopened["review_id"], prior["review_id"])
        comparison = reopened["comparison"]
        self.assertEqual(comparison["baseline"]["review_id"], prior["review_id"])
        self.assertEqual(comparison["status"], "unchanged")
        self.assertEqual((comparison["documents"], comparison["locator_rebinds"], comparison["sections"]), ([], [], {}))

    def test_only_selected_evidence_and_current_receipts_affect_same_head_identity(self):
        prior, options = self.version_three()
        self.seed_snapshot(prior, "synthetic-fixture-v3")
        other = self.save_mechanics("unselected-outcome", pending=True)
        after_new_choice = self.selected("review", *options)
        self.assertNotEqual(after_new_choice["combination"]["choices"], prior["combination"]["choices"])
        self.assertEqual(after_new_choice["review_id"], prior["review_id"])
        self.assertEqual(after_new_choice["comparison"]["status"], "unchanged")
        changed_selection = self.selected("review", *self.selection(other, prior["combination"]["pillars"], "flip"))
        self.assertEqual(changed_selection["project_revision"], prior["project_revision"])
        self.assertNotEqual(changed_selection["review_id"], prior["review_id"])
        self.assertEqual(changed_selection["comparison"]["sections"]["selection"]["after"]["mechanics_result_id"],
                         other["result_id"])
        self.assertFalse(changed_selection["combination"]["ready_for_review"])

        self.selected("local01-check-gdd", "--operation-id", "v3-new-receipt")
        ready = self.selected("review", *options)
        self.assertEqual(ready["project_revision"], prior["project_revision"])
        self.assertNotEqual(ready["review_id"], prior["review_id"])
        self.assertEqual(ready["comparison"]["documents"], [])
        self.assertEqual(set(ready["comparison"]["sections"]), {"rule_evidence"})
        receipt = ready["comparison"]["sections"]["rule_evidence"]
        self.assertEqual(receipt["before"]["receipt"]["operation_id"], "v3-rules")
        self.assertEqual(receipt["after"]["receipt"]["operation_id"], "v3-new-receipt")

        (self.project / "assets" / "map.png").unlink()
        database = self.project / DATABASE
        before = database.read_bytes()
        draft = self.selected("review", *options)
        self.assertEqual(draft["project_revision"], ready["project_revision"])
        self.assertNotEqual(draft["review_id"], ready["review_id"])
        self.assertFalse(draft["combination"]["ready_for_review"])
        asset, = draft["comparison"]["documents"]
        self.assertEqual(asset["name"], "assets/map.png")
        self.assertIsNone(asset["after"])
        structure = draft["comparison"]["sections"]["rule_evidence"]["after"]["layers"]["G1"]
        self.assertEqual(structure["status"], "stale")
        self.assertIn(("missing_file", "assets/map.png"), [(item["code"], item["target"]) for item in structure["findings"]])
        self.assertEqual(before, database.read_bytes())
        self.seed_snapshot(ready, "synthetic-fixture-v3-new-receipt")
        latest = self.selected("review", *options)["comparison"]["baseline"]
        self.assertEqual((latest["confirmation_id"], latest["review_id"]),
                         ("synthetic-fixture-v3-new-receipt", ready["review_id"]))

    def test_scopes_filter_newest_snapshots_even_in_the_same_database(self):
        prior, options = self.version_three()
        self.seed_snapshot(prior, "synthetic-other-workspace", workspace_id="other-workspace")
        tower = self.project.parent / "Tower"
        (tower / "assets").mkdir(parents=True)
        for name, content in self.originals.items():
            (tower / name).write_bytes(content)
        other = self.cli("open", "Tower")["project"]
        self.seed_snapshot(prior, "synthetic-other-project", project_id=other["id"])
        database = self.project / DATABASE
        before = database.read_bytes()
        observation = self.selected("review", *options)
        self.assertEqual((observation["review_id"], observation["comparison"]["status"]),
                         (prior["review_id"], "no_confirmation"))
        self.assertEqual(before, database.read_bytes())

        self.seed_snapshot(prior, "synthetic-local-v3")
        self.seed_snapshot(prior, "synthetic-newer-from-another-workspace", workspace_id="another-workspace")
        before = database.read_bytes()
        chosen = self.selected("review", *options)
        self.assertEqual(chosen["review_id"], prior["review_id"])
        self.assertEqual(chosen["comparison"]["baseline"]["confirmation_id"], "synthetic-local-v3")
        self.assertEqual(before, database.read_bytes())

    def test_current_cli_accepts_earlier_source_only_loopback_reply(self):
        def previous_service(index, body):
            report = review_request(index, body)
            return {key: report[key] for key in (
                "workspace_id", "project_id", "project_name", "project_revision", "source",
                "source_choices", "selection_status", "documents", "rule_evidence",
            )}

        with patch("workbench.service.handoff_review_request", side_effect=previous_service):
            report = self.selected("review")
            self.assertEqual(report["source"]["id"], self.source["id"])
            self.assertNotIn("review_id", report)
            self.assertEqual(self.cli("review", NAME)["selection_status"], "selection_required")
            failure = self.selected("review", "--mechanics-result-id", "a" * 64, expected_exit=1)
            self.assertIn("error", failure)
