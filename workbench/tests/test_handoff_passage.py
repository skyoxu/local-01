"""Verify source-bound passage returns through the Windows CLI (ADR-0011, ADR-0032)."""

import json
import os
import unittest
from unittest.mock import patch

from workbench.tests.gds_publication_fixture import publish_draft
from workbench.tests import test_handoff_actions, test_handoff_snapshots
from workbench.tests.test_handoff_combination import HandoffCombinationFixture
from workbench.tests.test_handoff_review import NAME


A = "Open the [harbor map](assets/map.png)"
C = "Read the [route notes](assets/notes.txt)"
DEPENDS = "Reveal the harbor route after opening the map."
TRANSITIVE = "Sound the route bell after revealing the harbor route."


class HandoffPassageTests(HandoffCombinationFixture, unittest.TestCase):
    gdd = HandoffCombinationFixture.gdd.replace(
        "[Map](assets/map.png)", f"{A}. {C}.\r\n\r\n{DEPENDS}\r\n\r\n{TRANSITIVE}\r\n"
    )
    decision_args = test_handoff_actions.HandoffActionsTests.decision_args
    return_item = test_handoff_actions.HandoffActionsTests.return_item
    defer_observation = test_handoff_actions.HandoffActionsTests.defer_observation
    edit_through_cli = test_handoff_actions.HandoffActionsTests.edit_through_cli

    def selection_with_dependencies(self, *, quantity_definition=None):
        def fact(identity, kind, quote, dependencies=(), quantity=None):
            number = next(line for line, text in enumerate(self.gdd.split("\r\n"), 1) if quote in text)
            return {"id": identity, "kind": kind, "status": "explicit", "detail": None,
                    "quantity_id": quantity, "depends_on": list(dependencies),
                    "source_refs": [{"source_id": self.source["id"], "line": number, "quote": quote}]}

        linked = "harbor-lights" if quantity_definition else None
        independent = "notes-limit" if quantity_definition else None
        quantities = [{"id": linked, "label": "Harbor lights"}, {"id": independent, "label": "Route notes"}] if linked else []
        raw = {"quantities": quantities, "mechanisms": [
            {"id": "map", "title": "Open and show the harbor map", "facts": [
                fact("open-map", "constraint" if linked else "trigger", quantity_definition or A, quantity=linked),
                fact("show-route", "result", DEPENDS, () if linked else ("open-map",), quantity=linked),
            ]},
            {"id": "bell", "title": "Sound the route bell", "facts": [
                fact("route-bell", "result", TRANSITIVE, ("show-route",)),
            ]},
            {"id": "notes", "title": "Read route notes", "facts": [
                fact("read-notes", "result", C, quantity=independent),
            ]},
        ]}
        store, task = self.start("passage-mechanics", "mechanics")
        mechanics = store.load_mechanics(task).project(task, json.dumps(raw))
        store.complete(task, mechanics)
        task, pillars = self.save_pillars()
        self.resolve_pillars(task, pillars)
        return mechanics, pillars

    @staticmethod
    def passage(review, quote):
        item, = (item for item in review["review_items"] if item["kind"] == "passage"
                 and item["passage"]["excerpt"] == quote)
        return item

    def saved_evidence(self):
        with self.index.project_observation(NAME) as (connection, *_):
            return tuple([tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                         for table in ("local_gdd_check", "local_gdd_check_original", "handoff_confirmation"))

    def test_returning_an_exact_citation_invalidates_only_related_facts_and_rule_findings(self):
        check = self.selected("local01-check-gdd", "--operation-id", "passage-rules")
        mechanics, pillars = self.selection_with_dependencies()
        options = self.selection(mechanics, pillars, "map", "bell", "notes")
        current = self.selected("review", *options)
        self.assertTrue(current["combination"]["ready_for_review"], self.blockers(current))
        test_handoff_snapshots.HandoffSnapshotTests.seed_snapshot(self, current, "synthetic-before-passage-return")
        saved = self.saved_evidence()
        target = self.passage(current, A)
        passage = target["passage"]
        primary = current["documents"][0]
        self.assertEqual(passage["name"], primary["name"])
        self.assertEqual(passage["document_id"], primary["document_id"])
        self.assertEqual(passage["sha256"], primary["sha256"])
        self.assertEqual(self.gdd[passage["start"]:passage["end"]], A)
        self.assertEqual(self.passage(current, C)["passage"]["line"], passage["line"])
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            returned = self.return_item(current, target, "return-map-passage", *options, reason="Recheck the map trigger.")
        self.assertEqual((returned["item"], returned["person"], returned["reason"]),
                         (target, os.getlogin(), "Recheck the map trigger."))
        self.assertEqual((returned["review_id"], returned["source_revision"]),
                         (current["review_id"], current["source"]["revision"]))
        reopened = self.selected("review", *options)
        self.assertEqual(reopened, self.selected("review", *options))
        self.assertEqual(reopened["decisions"], [returned])
        self.assertFalse(reopened["combination"]["ready_for_review"])
        self.assertEqual(reopened["comparison"]["baseline"]["review_id"], current["review_id"])
        self.assertCountEqual((item["fact_id"] for item in self.blockers(reopened)
                               if item["code"] == "mechanic_fact_pending"), ("open-map", "show-route", "route-bell"))
        by_mechanic = {item["id"]: item for item in reopened["combination"]["mechanics"]["mechanisms"]}
        self.assertEqual([fact["id"] for fact in by_mechanic["notes"]["facts"]], ["read-notes"])
        self.assertEqual(by_mechanic["map"]["facts"], [])
        self.assertEqual(by_mechanic["bell"]["facts"], [])
        self.assertEqual({fact["evidence_status"] for fact in by_mechanic["bell"]["prerequisites"]}, {"needs_review"})
        self.assertEqual(reopened["rule_evidence"]["counts"]["passed"], check["counts"]["passed"] - 1)
        self.assertEqual(reopened["rule_evidence"]["layers"]["G1"]["status"], "stale")
        findings = {entry["target"]: entry for entry in reopened["rule_evidence"]["layers"]["G1"]["findings"]}
        self.assertEqual(findings["assets/map.png"]["status"], "stale")
        self.assertEqual(findings["assets/notes.txt"]["status"], "pass")
        self.assertEqual(reopened["rule_evidence"]["layers"]["G2"], check["layers"]["G2"])
        self.assertEqual(self.saved_evidence(), saved)
        self.assertEqual((self.project / "gdd.md").read_bytes(), self.originals["gdd.md"])
        history = self.selected("gdd-checks")
        self.assertEqual(history["history"][0], check)
        self.assertEqual(history["next_action"], "revise_returned_passages")
        self.assertEqual(history["counts"], reopened["rule_evidence"]["counts"])
        self.assertEqual(self.return_item(current, target, "return-map-passage", *options,
                                          reason="Recheck the map trigger."), returned)

        # The returned span still overlaps the map link even without the matching extraction selection.
        rules_only = self.selected("review")
        self.assertEqual(rules_only["decisions"], [returned])
        self.assertEqual(rules_only["rule_evidence"]["layers"]["G1"]["status"], "stale")
        deferred = self.defer_observation(reopened, "defer-unrelated-polish", *options)
        after_deferral = self.selected("review", *options)
        self.assertCountEqual(after_deferral["decisions"], [returned, deferred])
        self.assertEqual(after_deferral["rule_evidence"], reopened["rule_evidence"])
        self.assertEqual(self.saved_evidence(), saved)

        (self.project / "assets" / "map.png").write_bytes(b"Changed map preview")
        stale = self.selected("gdd-checks")
        self.assertEqual(stale["next_action"], "revise_returned_passages")
        self.assertEqual(stale["layers"]["G1"]["status"], "stale")
        self.assertIn("returned a source passage", stale["layers"]["G1"]["reason"])
        (self.project / "assets" / "map.png").write_bytes(self.originals["assets/map.png"])

        newer_check = self.selected("local01-check-gdd", "--operation-id", "passage-rules-recheck")
        self.assertEqual(newer_check["counts"], check["counts"])
        history = self.selected("gdd-checks")
        self.assertEqual(history["history"][:2], [newer_check, check])
        self.assertEqual(history["next_action"], "revise_returned_passages")
        self.assertEqual(history["counts"]["passed"], check["counts"]["passed"] - 1)
        self.assertEqual(history["layers"]["G2"], check["layers"]["G2"])
        findings = {entry["target"]: entry["status"] for entry in history["layers"]["G1"]["findings"]}
        self.assertEqual(findings, {"assets/map.png": "stale", "assets/notes.txt": "pass"})


    def test_returning_a_quantity_constraint_rechecks_consumers_without_explicit_edges(self):
        definition = "At most four lights may mark the harbor route"
        self.gdd = self.gdd.replace(A, definition)
        self.edit_through_cli(self.gdd)
        mechanics, pillars = self.selection_with_dependencies(quantity_definition=definition)
        options = self.selection(mechanics, pillars, "map", "bell", "notes")
        before = self.selected("review", *options)
        map_facts = before["combination"]["mechanics"]["mechanisms"][0]["facts"]
        self.assertEqual([fact["depends_on"] for fact in map_facts], [[], []])
        self.assertEqual({fact["quantity_id"] for fact in map_facts}, {"harbor-lights"})
        self.return_item(before, self.passage(before, definition), "return-light-cap", *options)
        after = self.selected("review", *options)
        items = {item["id"]: item for item in after["combination"]["mechanics"]["mechanisms"]}
        self.assertEqual([fact["id"] for fact in items["map"]["pending_facts"]], ["open-map", "show-route"])
        self.assertEqual([fact["id"] for fact in items["bell"]["pending_facts"]], ["route-bell"])
        self.assertEqual([(fact["id"], fact["quantity_id"]) for fact in items["notes"]["facts"]],
                         [("read-notes", "notes-limit")])

    def test_rule_and_mechanic_citations_share_utf8_offsets_across_unicode_separators(self):
        self.gdd = self.gdd.replace(f"{A}. {C}", f"雾港𠮷\u2028{A}.\u2029{C}")
        self.edit_through_cli(self.gdd)
        self.selected("local01-check-gdd", "--operation-id", "unicode-rules")
        mechanics, pillars = self.selection_with_dependencies()
        options = self.selection(mechanics, pillars, "map", "notes")
        before = self.selected("review", *options)
        target = self.passage(before, A)
        map_finding = next(item for item in before["rule_evidence"]["layers"]["G1"]["findings"]
                           if item["target"] == "assets/map.png")
        finding_citation = map_finding["sources"][0]
        self.assertNotEqual(finding_citation["line"], target["passage"]["line"])
        self.assertEqual(self.gdd[target["passage"]["start"]:target["passage"]["end"]], A)
        self.assertEqual(self.gdd[finding_citation["start"]:finding_citation["end"]], "assets/map.png")
        receipt = self.return_item(before, target, "return-unicode", *options)
        after = self.selected("review", *options)
        self.assertEqual(after["decisions"], [receipt])
        self.assertTrue(any(item.get("fact_id") == "open-map" for item in self.blockers(after)))
        evidence = self.selected("gdd-checks")
        self.assertEqual(evidence["next_action"], "revise_returned_passages")
        findings = {item["target"]: item["status"] for item in evidence["layers"]["G1"]["findings"]}
        self.assertEqual(findings, {"assets/map.png": "stale", "assets/notes.txt": "pass"})

    def test_return_isolated_by_source_and_rebound_after_a_title_only_edit(self):
        self.selected("local01-check-gdd", "--operation-id", "check-original")
        original = self.selected("review")
        target = self.passage(original, "assets/map.png")
        returned = self.return_item(original, target, "return-map-link")
        accepted = self.source
        store, draft = self.start("parallel-passage-gdd", "draft", workflow_id="gds-gdd", prompt="Prepare parallel material.")
        publish_draft(store, draft, (("gdd.md", self.gdd), ("epics.md", "# Epics"), ("decision-log.md", "# Decisions")))
        self.source, = (source for source in self.cli("open", NAME)["project"]["design_inputs"]
                        if source["kind"] == "generated")
        self.selected("local01-check-gdd", "--operation-id", "check-parallel")
        parallel = self.selected("review")
        other_item = self.passage(parallel, "assets/map.png")
        self.assertNotEqual(other_item["item_id"], target["item_id"])
        self.assertEqual(parallel["decisions"], [])
        self.assertEqual(parallel["rule_evidence"]["layers"]["G1"]["status"], "pass")
        self.assertEqual(self.return_item(parallel, target, "foreign-passage", expected_exit=1)["error"]["code"],
                         "review_item_mismatch")

        self.source = accepted
        self.edit_through_cli(self.gdd.replace("# 𠮷雾港", "# Harbor with an edited title"))
        self.selected("local01-check-gdd", "--operation-id", "check-retitled")
        successor = self.selected("review")
        rebound = self.passage(successor, "assets/map.png")
        self.assertEqual(rebound["item_id"], target["item_id"])
        self.assertNotEqual(rebound["passage"]["start"], target["passage"]["start"])
        self.assertNotEqual(rebound["passage"]["sha256"], target["passage"]["sha256"])
        self.assertEqual(successor["decisions"], [returned])
        self.assertEqual(successor["rule_evidence"]["layers"]["G1"]["status"], "stale")

        revised = self.gdd.replace("Open the [harbor map]", "Open the corrected [harbor map]")
        self.edit_through_cli(revised)
        self.selected("local01-check-gdd", "--operation-id", "check-revised-passage")
        changed = self.selected("review")
        self.assertEqual(changed["decisions"], [])
        self.assertEqual(changed["rule_evidence"]["layers"]["G1"]["status"], "pass")

    def test_legacy_returns_remain_bound_to_the_original_root_but_an_independent_import_is_clean(self):
        # Recreate the old unmarked A -> B intake and its real A-rooted return receipts.
        self.edit_through_cli(self.gdd)
        self.selected("local01-check-gdd", "--operation-id", "check-a")
        first = self.selected("review")
        first_return = self.return_item(first, self.passage(first, "assets/map.png"), "return-a")
        self.edit_through_cli(self.gdd)
        self.selected("local01-check-gdd", "--operation-id", "check-b")
        second = self.selected("review")
        second_return = self.return_item(second, self.passage(second, "assets/notes.txt"), "return-b")
        with self.index.project_transaction(NAME, self.opened["id"]) as (db, _):
            db.execute("UPDATE intake_source SET edit_source_id=NULL WHERE kind='txt'")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(intake_source)")}
            for name in ("lineage_version", "edit_manifest"):
                if name in columns:
                    db.execute(f"ALTER TABLE intake_source DROP COLUMN {name}")
            saved = db.execute("SELECT receipt FROM handoff_decision ORDER BY sequence").fetchall()

        def check_returns():
            reopened = self.selected("review")
            self.assertCountEqual(reopened["decisions"], [first_return, second_return])
            for receipt in (first_return, second_return):
                item = receipt["item"]
                located = self.passage(reopened, item["passage"]["excerpt"])
                self.assertEqual(located["item_id"], item["item_id"])
            self.assertFalse(reopened["combination"]["ready_for_review"])
            self.assertEqual({b.get("item_id") for b in self.blockers(reopened) if b["code"] == "review_item_returned"},
                             {r["item"]["item_id"] for r in (first_return, second_return)})
            self.assertEqual(self.selected("gdd-checks")["next_action"], "revise_returned_passages")

        check_returns()
        # An unrelated message upgrades the schema without changing historical rows.
        self.cli("chat", NAME, "Keep old returns.")
        check_returns()
        self.cli("import-txt", NAME, str(self.root / "design.txt"))
        self.source = self.cli("open", NAME)["project"]["design_inputs"][-1]
        self.assertEqual(self.selected("gdd-checks")["counts"]["passed"], 0)
        self.selected("local01-check-gdd", "--operation-id", "check-c")
        independent = self.selected("review")
        self.assertEqual(independent["decisions"], [])
        self.assertEqual(independent["rule_evidence"]["layers"]["G1"]["status"], "pass")
        self.assertNotEqual(self.passage(independent, "assets/map.png")["item_id"], first_return["item"]["item_id"])
        with self.index.project_observation(NAME) as (db, *_):
            self.assertEqual(db.execute("SELECT receipt FROM handoff_decision ORDER BY sequence").fetchall(), saved)

    def test_changed_parent_proof_cannot_retarget_preview_or_clear_the_childs_own_return(self):
        from workbench.handoff_confirm import _review_changes
        from workbench.handoff_passages import source_lineage

        self.edit_through_cli(self.gdd)
        first = self.source
        store, draft = self.start("parallel", "draft", workflow_id="gds-gdd", prompt="Prepare parallel material.")
        publish_draft(store, draft, (("gdd.md", self.gdd), ("epics.md", "# Epics"), ("decision-log.md", "# Decisions")))
        other, = (s for s in self.cli("open", NAME)["project"]["design_inputs"] if s["kind"] == "generated")
        for label, self.source in (("a", first), ("b", other)):
            self.selected("local01-check-gdd", "--operation-id", "check-" + label)
            review = self.selected("review")
            self.return_item(review, self.passage(review, "assets/notes.txt"), "return-" + label)
        self.source = first
        self.edit_through_cli(self.gdd)
        self.selected("local01-check-gdd", "--operation-id", "check-child")
        review = self.selected("review")
        self.assertEqual([r["operation_id"] for r in review["decisions"]], ["return-a"])
        own = self.return_item(review, self.passage(review, "assets/map.png"), "return-child")
        scope = self.index.workspace_id, self.opened["id"]
        with self.index.project_observation(NAME) as (db, *_):
            self.assertIn(first["id"], source_lineage(db, scope, self.source))
            saved = db.execute("SELECT receipt FROM handoff_decision ORDER BY sequence").fetchall()
        for change, args in (("edit_source_id=? WHERE revision=3", (other["id"],)),
                             ("filename='renamed.txt' WHERE revision=2", ()),
                             ("edit_manifest=NULL WHERE revision=3", ())):
            with self.index.project_transaction(NAME, scope[1]) as (db, _):
                db.execute("UPDATE intake_source SET edit_source_id=? WHERE revision=3", (first["id"],))
                db.execute("UPDATE intake_source SET filename='design.txt' WHERE revision=2")
                db.execute("UPDATE intake_source SET " + change, args)
            with self.subTest(change=change):
                reopened = self.selected("review")
                self.assertEqual(reopened["decisions"], [own])
                self.assertEqual(self.passage(reopened, "assets/map.png")["item_id"], own["item"]["item_id"])
                self.assertIn(own["item"]["item_id"], [b.get("item_id") for b in self.blockers(reopened)])
                self.assertEqual(self.selected("gdd-checks")["next_action"], "revise_returned_passages")
                with self.index.project_observation(NAME) as (db, project, path, _):
                    for parent in (first, other):
                        result = _review_changes(db, scope, project, path, {"source": parent}, reopened, {"source"})
                        self.assertEqual(result, {"comparison_status": "source_selection_required", "changes": None})
                    self.assertEqual(db.execute("SELECT receipt FROM handoff_decision ORDER BY sequence").fetchall(), saved)

    def test_return_after_a_table_preview_invalidates_only_the_bound_rule_layers(self):
        note = "design note " * 26
        gdd = self.gdd.replace("G2: not applicable - No shared values.\r\n", "").replace(
            "G4: not applicable - No compound calculations.\r\n", ""
        ) + "\r\n".join((
            "", "## DBT", "| ID | Scope | Role | Note | Value | Unit |", "| --- | --- | --- | --- | --- | --- |",
            f"| capacity | harbor | authority | {note} | 10 | coins |",
            "| capacity | tower | authority | separate scope | 99 | coins |", "",
            "## LED", "| Calculation | ID | Role | Operation | Operand | Value | Unit | Order |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
            "| route | start | start | | | 12 | coins | |",
            "| route | clamp | step | max | DBT:capacity@harbor | | coins | 1 |",
            "| route | claim | claim | | | 10 | coins | |",
            "| station | start | start | | | 110 | coins | |",
            "| station | clamp | step | max | DBT:capacity@tower | | coins | 1 |",
            "| station | claim | claim | | | 99 | coins | |", "",
        ))
        self.edit_through_cli(gdd)
        checks = self.selected("local01-check-gdd", "--operation-id", "check-declared-rows")
        self.assertEqual(checks["counts"]["passed"], 3)
        quote = "10 | coins"
        line = next(n for n, text in enumerate(gdd.splitlines(), 1) if "capacity | harbor | authority" in text)
        store, session = self.start("table-mechanics", "mechanics")
        raw = {"quantities": [], "mechanisms": [{"id": "cap", "title": "Harbor capacity", "facts": [
            {"id": "harbor-cap", "kind": "constraint", "status": "explicit", "detail": None,
             "quantity_id": None, "depends_on": [],
             "source_refs": [{"source_id": self.source["id"], "line": line, "quote": quote}]},
        ]}]}
        result = store.load_mechanics(session).project(session, json.dumps(raw))
        store.complete(session, result)
        options = ("--mechanics-result-id", result["result_id"], "--mechanic-id", "cap")
        original = self.selected("review", *options)
        target = self.passage(original, quote)
        dbt = next(finding for finding in checks["layers"]["G2"]["findings"] if finding["scope"] == "harbor")
        self.assertLessEqual(dbt["sources"][0]["end"], target["passage"]["start"])
        receipt = self.return_item(original, target, "return-capacity", *options)
        # Rebinding remains exact when only the rule's shortened reference is selected.
        reopened = self.selected("review")
        self.assertEqual(reopened["decisions"], [receipt])
        rules = reopened["rule_evidence"]
        self.assertEqual(rules["counts"]["passed"], 1)
        self.assertEqual(rules["layers"]["G1"], checks["layers"]["G1"])
        g2 = {finding["scope"]: finding["status"] for finding in rules["layers"]["G2"]["findings"]}
        g4 = {finding["target"]: finding["status"] for finding in rules["layers"]["G4"]["findings"]}
        self.assertEqual(g2, {"harbor": "stale", "tower": "pass"})
        self.assertEqual(g4, {"route": "stale", "station": "pass"})

    def test_duplicate_passages_keep_their_identity_across_unrelated_edits_and_hold_ambiguity(self):
        gdd = self.gdd + "\r\n## Repeated notes\r\n[Copy](assets/map.png)\r\n\r\n[Copy](assets/map.png)\r\n"
        self.edit_through_cli(gdd)
        self.selected("local01-check-gdd", "--operation-id", "check-repeated-map")
        current = self.selected("review")
        targets = [item for item in current["review_items"] if item["kind"] == "passage"
                   and item["passage"]["excerpt"] == "assets/map.png"]
        first_copy, second_copy = sorted(targets, key=lambda item: item["passage"]["line"])[-2:]
        self.assertNotEqual(first_copy["item_id"], second_copy["item_id"])
        receipt = self.return_item(current, second_copy, "return-one-copy")

        changed = gdd.replace("# 𠮷雾港", "# Revised title").replace(
            "团队也考虑了内容安排。", "Changed the surrounding draft.\r\nAdded an unrelated line."
        )
        self.edit_through_cli(changed)
        self.selected("local01-check-gdd", "--operation-id", "check-repeated-map-after-edit")
        reopened = self.selected("review")
        self.assertEqual(reopened["decisions"], [receipt])
        rebound = {item["item_id"]: item for item in reopened["review_items"]}
        first_line = rebound[first_copy["item_id"]]["passage"]["line"]
        second_line = rebound[second_copy["item_id"]]["passage"]["line"]
        self.assertNotEqual(second_line, second_copy["passage"]["line"])
        findings = {item["sources"][0]["line"]: item["status"]
                    for item in reopened["rule_evidence"]["layers"]["G1"]["findings"] if item["target"] == "assets/map.png"}
        self.assertEqual((findings[first_line], findings[second_line]), ("pass", "stale"))

        self.edit_through_cli(changed + "\r\n[Copy](assets/map.png)\r\n")
        self.selected("local01-check-gdd", "--operation-id", "check-ambiguous-repeat")
        ambiguous = self.selected("review")
        self.assertEqual(ambiguous["decisions"], [receipt])
        self.assertIn("review_passage_ambiguous", {blocker["code"] for blocker in self.blockers(ambiguous)})
        g1 = ambiguous["rule_evidence"]["layers"]["G1"]
        self.assertEqual(g1["status"], "stale")
        self.assertEqual(g1["ambiguous_passage_return_ids"], [second_copy["item_id"]])
        self.assertTrue(all(finding["status"] == "pass" for finding in g1["findings"]))
