"""11.3 Signed-in participant over real HTTP, observations and SQLite. AD-7, AD-12, ADR-0032/35."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from threading import Event
import unittest
from unittest.mock import patch

from workbench import delivery_frozen as frozen, delivery_owner as owner, operation_rounds, operation_access
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests import test_handoff_browser as browser
from workbench.tests.artifact_catalog_edge import until
from workbench.tests.test_delivery_preflight import ServiceFixture, answer
from workbench.tests.test_owner_identity import OWNER


class OwnerFixture(ServiceFixture):
    pair = browser.HandoffBrowserTests.pair
    send = browser.HandoffBrowserTests.send

    def setUp(self):
        super().setUp()
        self.terminal = self.instance.command()

    def get(self):
        from workbench import delivery_selection
        if self.terminal.epoch != self.server.rounds.epoch:
            self.terminal = self.instance.command(observe=True)
        return self.terminal.request("POST", delivery_selection.READ, self.address)

    def body(self, tree=None, operation="decision"):
        tree = tree or self.get()
        return dict(self.address, operation_id=operation, confirmed=True, generation=tree["generation"],
                    combination_id=tree.get("combination_id"), seen=tree["owner"].get("seen"),
                    review_id=tree["preflight"].get("review_id"))

    def submit(self, body):
        if self.terminal.epoch != self.server.rounds.epoch:
            self.terminal = self.instance.command(observe=True)
        return self.terminal.request("POST", owner.CONFIRM, body)

    def denied(self, body, code):
        with self.assertRaises(ProjectError) as caught:
            self.submit(body)
        self.assertEqual(caught.exception.code, code)
        return caught.exception.details

    def defer(self, label="interaction", **changes):
        from workbench import handoff_actions
        pins = self.get()["pins"]
        report = self.selected("review", "--mechanics-result-id", pins["mechanics"]["id"],
                               "--pillar-result-id", pins["pillars"]["id"], "--mechanic-id", "flip")
        item = next(i for i in report["review_items"] if i["label"] == label)
        body = dict(self.address, **report["combination"]["selection"], source_id=self.source["id"],
                    source_revision=self.source["revision"], base_revision=report["project_revision"],
                    review_id=report["review_id"], operation_id="defer-" + label, item_id=item["item_id"],
                    observation="Tune secondary hint", reason="Nonessential accent", owner="UX team",
                    next_verification="Check hallway mockup")
        receipt = self.terminal.request("POST", handoff_actions.DEFER_ROUTE, dict(body, **changes))
        self.assertEqual(receipt["target"], item)
        return receipt

    def count(self, n=0):
        from workbench.gds_sources import _present
        with self.index.project_observation(**self.address) as (db, *_):
            for table, expected in [("delivery_confirmation", n), ("handoff_confirmation", 0),
                                    ("delivery_export", 0), ("handoff_export", 0)]:
                actual = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] if _present(db, table) else 0
                self.assertEqual(actual, expected, table)
            if not n:
                for name in ("delivery_confirmation_operation", "delivery_original"):
                    self.assertFalse(_present(db, name))


class OwnerTests(OwnerFixture, unittest.TestCase):
    def test_concurrent_unique_confirmation_and_recovery_after_lost_response(self):
        self.selected_tree()
        passed = self.run_review("review")
        body = self.body()
        with ThreadPoolExecutor(3) as workers:
            receipts = list(workers.map(self.submit, [body, body, dict(body, operation_id="repeat")]))
        first = receipts[0]
        self.assertEqual(receipts, [first]*3)
        self.assertEqual((first["creator"], first["review_id"]), (OWNER, passed["review_id"]))
        self.assertEqual(first["revision"], self.source["revision"])
        self.assertRegex(first["confirmed_utc"], r"[+]00:00$")
        self.count(1)
        self.denied(dict(body, seen="other"), "operation_conflict")
        self.assertEqual(self.get()["owner"]["current"], first)
        (self.project / "assets/map.png").write_bytes(b"newer draft")
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, raw = frozen.read(db, self.store.scope, first["snapshot_id"])
            self.assertEqual(snapshot["evidence"]["preflight"], passed)
            self.assertFalse(snapshot["evidence"]["report"]["combination"]["pillars"]["dispositions"])
            self.assertEqual(raw[self.root_id], self.originals["gdd.md"])
            self.assertIn(self.originals["assets/map.png"], raw.values())
            for member in first["members"]:
                self.assertEqual(member["sha256"], sha256(raw[member["version_id"]]).hexdigest())
        for op in ("decision", "repeat"):
            read = self.terminal.request("POST", owner.RECEIPT, dict(self.address, operation_id=op))
            self.assertEqual(read["receipt"], first)
        self.assertEqual(len(self.calls), 1)
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("UPDATE delivery_original SET original=? WHERE version_id=?", (b"bad", self.root_id))
        self.denied(body, "invalid_confirmation_snapshot")
        self.assertEqual(self.get()["owner"]["history"][0]["status"], "invalid")

    def test_project_catalog_marks_only_exact_members_of_verified_snapshots(self):
        from workbench import artifact_catalog
        from workbench.tests.gds_publication_fixture import publish_brief
        self.selected_tree()
        self.run_review("approved")
        first = self.submit(self.body())
        group = self.save_ux()
        publish_brief(self.store, self.source["revision"], "sibling")
        items = self.catalog()
        sibling, = [i for i in items if i["operation_id"] == "sibling"]
        brief, = [i for i in items if i["operation_id"] == "fixture-brief"]
        self.assertEqual(brief["sha256"], sibling["sha256"])
        self.assertNotEqual(sibling["status"], "signed")
        expected = {m["version_id"] for m in first["members"] if m["kind"] == "artifact"}
        self.assertEqual({i["version_id"] for i in items if i["status"] == "signed"}, expected)
        for key in expected:
            read = self.instance.request("POST", artifact_catalog.READ_ROUTE, dict(self.address, version_id=key))
            self.assertEqual(read["artifact"]["status"], "signed")
        self.assertEqual(self.get()["owner"]["current"], first)
        self.change(2, "select", kind="ux", id=group)
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.assertEqual(self.run_review("withux")["status"], "passed")
        second = self.submit(self.body(operation="second"))
        self.assertTrue(any(i["result_id"] == group and i["status"] == "signed" for i in self.catalog()))
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("UPDATE delivery_original SET original=? WHERE snapshot_id=? AND version_id=?",
                       (b"damaged", second["snapshot_id"], self.root_id))
        items = self.catalog()
        self.assertTrue(any(i["result_id"] == group for i in items))
        self.assertEqual({i["version_id"] for i in items if i["status"] == "signed"}, expected)

    def test_all_non_passing_preflights_denied_by_service(self):
        self.selected_tree()
        def check(reason):
            details = self.denied(self.body(), "delivery_preflight_required")
            self.assertEqual(details["reason"], reason)
            self.count()
        check("ready")
        sent, release = Event(), Event()
        def fail(work):
            sent.set()
            release.wait(10)
            raise NativeOutcome("unavailable", "model_call_failed")
        self.provider = fail
        try:
            self.run_review("hold", wait=False)
            self.assertTrue(sent.wait(5))
            check("running")
        finally:
            release.set()
        until(lambda: not self.server.execution.running)
        check("model_call_failed")
        self.provider = lambda work: answer(work, "uncertain")
        self.run_review("unknown")
        check("uncertain")
        self.provider = lambda work: answer(work, "conflict")
        self.run_review("dispute")
        check("conflict")
        self.denied(dict(self.body(), defer=True), "invalid_request")
        self.count()
        self.assertEqual(len(self.calls), 3)

    def test_explicit_session_owner_and_commit_revalidation(self):
        self.selected_tree()
        self.run_review("approved")
        body = self.body()
        for flag in ("c", "continue", 1, False, None):
            self.denied(dict(body, confirmed=flag), "confirmation_required")
        self.denied(dict(body, creator=OWNER), "invalid_request")
        self.denied(dict(body, project_id="other"), "project_changed")
        status, raw = self.send(owner.CONFIRM, json.dumps(body), headers=self.pair())
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (409, "review_changed"))
        check = operation_access.before_sql_commit
        def expire():
            operation_access._decision.entrance = None
            check()
        with patch.object(operation_access, "before_sql_commit", expire):
            self.denied(body, "owner_unverified")
        self.assertTrue(self.get()["owner"]["can_confirm"])
        self.count()
        self.assertEqual(len(self.calls), 1)

    def test_selection_round_trip_unrelated_draft_and_evidence_changes(self):
        from workbench import artifact_lineage, artifact_revisions
        self.selected_tree()
        self.run_review("approved")
        body = self.body()
        group = self.save_ux()
        root = next(i for i in self.catalog() if i["version_id"] == self.root_id)
        brief = next(i for i in self.catalog() if i["native_name"] == "brief.md")
        other = artifact_revisions.save(self.store, dict(self.address, operation_id="edit", markdown="Only solo.",
            **artifact_revisions._ref(brief)))["artifact"]
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="reuse", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(other)))
        self.assertEqual(self.body(), body)
        self.change(2, "select", kind="brief", id=other["version_id"])
        changed = self.denied(body, "delivery_changed")
        self.assertIn("members", changed["changes"])
        members, = [d for d in changed["comparison"]["differences"] if d["section"] == "members"]
        self.assertEqual(members["removed"], [brief["filename"] + " · " + brief["version_id"]])
        self.assertEqual(members["added"], [other["filename"] + " · " + other["version_id"]])
        self.change(3, "select", kind="brief", id=brief["version_id"])
        self.change(4, "select", kind="ux", id=group)
        self.assertIn("choices", self.denied(body, "delivery_changed")["changes"])
        self.change(5, "clear", kind="ux")
        self.denied(body, "delivery_changed")
        self.denied(self.body(), "delivery_preflight_required")
        self.assertEqual(self.run_review("restore", budget=False)["requested"], 0)
        self.denied(dict(body, generation=6), "review_changed")
        updated = self.body()
        self.selected("local01-check-gdd", "--operation-id", "new-evidence")
        self.assertIn("evidence", self.denied(updated, "delivery_changed")["changes"])
        self.count()
        self.assertEqual(len(self.calls), 1)

    def test_deferral_rejects_core_and_freezes_named_observation_only_after_recheck(self):
        self.selected_tree()
        self.run_review("approved")
        before = self.body()
        for args, code in [({"label": "G1"}, "review_item_not_deferrable"),
                           ({"owner": " "}, "invalid_review_decision"),
                           ({"next_verification": " "}, "invalid_review_decision")]:
            with self.assertRaises(ProjectError) as error:
                self.defer(**args)
            self.assertEqual(error.exception.code, code)
            self.assertEqual(self.body(), before)
        decision = self.defer()
        self.assertEqual((decision["decision"], decision["item"]["label"], decision["owner"],
                          decision["next_verification"]), ("defer", "Tune secondary hint", "UX team", "Check hallway mockup"))
        self.assertIn("decisions", self.denied(before, "delivery_changed")["changes"])
        self.denied(self.body(), "delivery_preflight_required")
        self.assertEqual(self.get()["owner"]["decisions"], [decision])
        self.count()
        self.assertEqual(self.run_review("recheck", budget=False)["status"], "passed")
        receipt = self.submit(self.body())
        self.assertNotEqual(receipt["review_id"], before["review_id"])
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, _ = frozen.read(db, self.store.scope, receipt["snapshot_id"])
            for field in ("binding", "report"):
                self.assertEqual(snapshot["evidence"][field]["decisions"], [decision])
        self.assertEqual(len(self.calls), 1)

    def test_broken_selection_does_not_imply_changed_decisions_or_rules(self):
        self.selected_tree()
        group = self.save_ux()
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(2, "select", kind="ux", id=group)
        self.run_review("with-ux")
        self.submit(self.body())
        self.damage(group)
        view = self.get()
        self.assertFalse(view["eligible"])
        for key in ("signature_comparison", "preflight_comparison"):
            self.assertEqual(view["owner"][key]["differences"], [])
            self.assertEqual(view["owner"][key]["unknown"], ["decisions", "evidence", "members"])

    def test_returned_material_blocks_and_unknown_operation_is_read_only(self):
        self.selected_tree()
        self.run_review("approved")
        body = self.body()
        review = self.selected("review")
        target = next(i for i in review["review_items"] if i["label"] == "assets/map.png")
        self.selected("return-review-item", target["item_id"], "Clarify", "--operation-id", "return",
                      "--project-id", review["project_id"], "--base-revision", str(review["project_revision"]),
                      "--review-id", review["review_id"])
        refusal = self.denied(body, "delivery_changed")
        self.assertIn("decision", [g["location"] for g in refusal["gaps"]])
        self.assertEqual(refusal["changes"], ["decisions"])
        self.assertIn("evidence", refusal["comparison"]["unknown"])
        self.assertEqual(self.get()["owner"]["decisions"][0]["item"], target)
        read = self.terminal.request("POST", owner.RECEIPT, dict(self.address, operation_id="decision"))
        self.assertEqual(read["status"], "not_registered")
        self.count()

    def test_snapshot_mention_uses_verified_original_only_and_never_replaces_members(self):
        from workbench import artifact_mentions, artifact_revisions, mention_bindings
        from workbench.tests.gds_publication_fixture import publish_brief
        self.selected_tree()
        self.run_review("approved")
        signed = self.submit(self.body())
        publish_brief(self.store, self.source["revision"], "extra")
        other = next(i for i in self.catalog() if i["operation_id"] == "extra")
        snapshot = self.change(2, "snapshot", snapshot_id=signed["snapshot_id"])
        self.assertFalse(snapshot["owner"]["can_confirm"])
        self.assertEqual(snapshot["owner"]["current"], signed)
        with self.assertRaises(ProjectError):
            self.change(3, "match")
        self.denied(self.body(snapshot, "wrong"), "delivery_changed")
        (self.project / "assets/map.png").write_bytes(b"later")
        query = dict(self.address, slot="chat", thread_id="", text="", child=None, checkpoint=None, pins={},
                     delivery_generation=3)
        with patch.object(artifact_revisions, "history", side_effect=AssertionError("Read newer draft")):
            from workbench import delivery_selection
            same = self.instance.request("POST", delivery_selection.READ, self.address)
            self.assertEqual(same, {k:v for k,v in snapshot.items() if k not in ("applied_generation","operation_id")})
            self.assertFalse(same["owner"]["can_export"])
            self.assertEqual(same["owner"]["export_reason"], "owner_unverified")
            verified = self.get()
            self.assertTrue(verified["owner"]["can_export"])
            self.assertEqual(verified["owner"]["current"], same["owner"]["current"])
            self.assertEqual(verified["members"], same["members"])
            items = self.instance.request("POST", artifact_mentions.ROUTE, query)["artifacts"]
            self.assertEqual({i["version_id"] for i in items}, {r["version_id"] for r in snapshot["members"]})
            with self.index.project_transaction(**self.address) as (db, row):
                def bind(item):
                    data = {k:item[k] for k in ("version_id","sha256")}
                    mention_bindings.bind(db, self.store.scope, dict(mentions=[data], delivery_generation=3),
                        dict(versions=[item["version_id"]]), "reference", "chat", "Discuss")
                with self.assertRaises(ProjectError) as error:
                    bind(other)
                self.assertEqual(error.exception.code, "artifact_changed")
                bind(next(i for i in items if i["version_id"] == self.root_id))
                content, = mention_bindings.content(db, self.store.scope, row, "reference")
                self.assertEqual(content["text"], self.gdd)
        self.assertEqual(self.get()["owner"]["current"], signed)
        self.assertEqual(len(self.calls), 1)
        self.count(1)
        self.change(3, "directory")
        with self.assertRaises(ProjectError):
            self.instance.request("POST", artifact_mentions.ROUTE, query)
