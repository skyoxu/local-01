"""Verify authenticated historical H1 export through the normal Windows CLI."""

from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from workbench import handoff_confirm, handoff_export, handoff_export_cli, handoff_package
from workbench.execution import EXECUTION_ROUTES
from workbench.operation_access import verified_owner
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.projects import DATABASE
from workbench.tests.test_handoff_combination import UX, HandoffCombinationFixture
from workbench.tests.test_handoff_prepare import PreparedReviewFixture
from workbench.tests.test_handoff_review import NAME, REPOSITORY


class HandoffPackageFixture(PreparedReviewFixture):
    gdd = HandoffCombinationFixture.gdd + "\r\n[Notes](assets/notes.txt)\r\n"

    def setUp(self):
        evidence = REPOSITORY / "logs" / "local01" / "verification"
        evidence.mkdir(parents=True, exist_ok=True)
        with patch("workbench.tests.test_handoff_review.TemporaryDirectory",
                   lambda **options: TemporaryDirectory(dir=evidence, prefix=options["prefix"])):
            super().setUp()
        self.enterContext(patch("workbench.operation_access.verified_owner", return_value="fixture-owner"))

    def package_fixture(self, *, ux=True, encoding="utf-8-sig"):
        self.cli("chat", NAME, "The creator keeps an isolated project note in the fixture.")
        original = self.gdd.encode(encoding)
        intake = IntakeSubmission("fixture-source-v3", 2, IntakeContent.txt("design.txt", original), self.source["id"])
        self.index.submit_intake(NAME, self.opened["id"], intake)
        self.source = self.index.open(NAME)["project"]["design_inputs"][-1]
        ux_result = self.save_ux("fixture-private-session") if ux else None
        review, options = self.seen_review(ux=ux_result)
        prepared = self.prepare_cli(review, *options)
        result = self.instance.request("POST", handoff_confirm.ROUTE, {
            "name": NAME, "project_id": self.opened["id"], "preparation_id": prepared["preparation_id"],
            "review_id": prepared["review_id"], "base_revision": prepared["project_revision"],
            "operation_id": "fixture-confirmation", "confirmed": True,
        })
        self.assertEqual((result["project_revision"], result["source"]["revision"]), (3, 3))
        return result, prepared, original

    def export(self, receipt, path, *, name=NAME, project_id=None, expected_exit=0):
        return self.cli("export-handoff", name, receipt["confirmation_id"], "--project-id",
                        project_id or self.opened["id"], "--output", str(path), expected_exit=expected_exit)


class HandoffExportTests(HandoffPackageFixture, unittest.TestCase):
    def paired_export(self, receipt, expected=200):
        body = {"name": NAME, "project_id": receipt["project_id"], "confirmation_id": receipt["confirmation_id"]}
        with closing(HTTPConnection("127.0.0.1", self.instance.port, timeout=5)) as client:
            client.request("POST", handoff_export.ROUTE, json.dumps(body), self.pair())
            with client.getresponse() as response:
                raw = response.read()
                self.assertEqual(response.status, expected)
                if expected != 200:
                    return json.loads(raw)
                self.assertEqual(response.headers.get_content_type(), "application/zip")
                for field, header in handoff_export.IDENTITY_HEADERS.items():
                    self.assertEqual(response.getheader(header), receipt[field])
                self.assertEqual(response.getheader(handoff_export.DIGEST_HEADER), sha256(raw).hexdigest())
                self.assertEqual(response.getheader("Content-Disposition"),
                                 f'attachment; filename="handoff-{receipt["confirmation_id"]}.zip"')
                return raw

    def test_legacy_export_keeps_original_signer_and_rechecks_session(self):
        # ADR-0035. Signed-in participants can re-export another signer's frozen bytes.
        from workbench import operation_access, operation_rounds
        receipt, _, _ = self.package_fixture(ux=False)
        self.assertNotEqual(receipt["creator"], operation_rounds.LOCAL)
        output = self.root / "historical.zip"
        with patch("workbench.operation_access.verified_owner", new=verified_owner):
            original = handoff_package.build
            def expire(*args):
                payload = original(*args)
                operation_access._decision.entrance = None
                return payload
            with patch.object(handoff_package, "build", expire):
                self.assertEqual(self.paired_export(receipt, 403)["error"]["code"], "owner_unverified")
                self.assertEqual(self.export(receipt, output, expected_exit=1)["error"]["code"], "owner_unverified")
                self.assertFalse(output.exists())
            self.instance.request("POST", operation_rounds.END, {"action": "end"})
            self.server.rounds.enter(self.server.rounds.epoch, "a"*64)
            self.assertEqual(self.export(receipt, output)["status"], "exported")
            self.assertEqual(self.paired_export(receipt), output.read_bytes())

    def test_reexports_original_v3_even_after_v4_and_later_confirmation(self):
        receipt, prepared, original = self.package_fixture()
        first = self.root / "first.zip"
        second = self.root / "second.zip"
        initial = self.export(receipt, first)
        self.assertEqual(initial["status"], "exported")
        self.assertEqual(self.paired_export(receipt), first.read_bytes())

        self.source = self.edit(self.gdd + "\r\nV4 fixture adds a later draft note.\r\n")
        self.assertEqual(self.source["revision"], 4)
        (self.project / "assets" / "map.png").write_bytes(b"A map changed by the v4 editor.")
        review, options = self.seen_review(tag="v4")
        current = self.prepare_cli(review, *options)
        latest = self.instance.request("POST", handoff_confirm.ROUTE, {
            "name": NAME, "project_id": self.opened["id"], "preparation_id": current["preparation_id"],
            "review_id": current["review_id"], "base_revision": current["project_revision"],
            "operation_id": "fixture-v4-confirmation", "confirmed": True,
        })
        self.assertNotEqual(latest["confirmation_id"], receipt["confirmation_id"])
        database = self.project / DATABASE
        database_before = database.read_bytes()
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            self.assertEqual(self.export(receipt, first)["status"], "already_present")
            final = self.export(receipt, second)
            self.assertEqual(self.paired_export(receipt), second.read_bytes())
        self.assertEqual(database.read_bytes(), database_before)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(initial["sha256"], final["sha256"])
        self.assertEqual(final["sha256"], sha256(second.read_bytes()).hexdigest())
        self.assertEqual(final["size_bytes"], second.stat().st_size)

        with ZipFile(second) as archive:
            self.assertEqual(archive.namelist(), sorted(archive.namelist()))
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["confirmation_id"], receipt["confirmation_id"])
            self.assertEqual(manifest["snapshot_id"], receipt["review_id"])
            for name, item in manifest["members"].items():
                self.assertEqual((item["sha256"], item["size_bytes"]),
                                 (sha256(archive.read(name)).hexdigest(), len(archive.read(name))))
            self.assertEqual(archive.read("design.md").decode("utf-8"), self.gdd)
            self.assertEqual(archive.read("originals/design.txt"), original)
            self.assertEqual(archive.read("originals/assets/map.png"), self.originals["assets/map.png"])
            self.assertEqual(archive.read("originals/assets/notes.txt"), self.originals["assets/notes.txt"])
            for name, text in UX:
                self.assertEqual(archive.read(f"native-ux/{name}"), text.encode("utf-8"))
            decision = json.loads(archive.read("decision.json"))
            self.assertEqual(decision, {"version": 1, **{key: receipt[key] for key in handoff_package.DECISION_FIELDS}})
            portfolio_bytes = archive.read("portfolio.json")
            saved = prepared["portfolio"]
            saved["direction"]["ux"].pop("session_id")
            self.assertEqual(json.loads(portfolio_bytes), saved)
            self.assertNotIn(str(self.project).encode("utf-8"), portfolio_bytes)
            self.assertNotIn(self.instance.token.encode("ascii"), second.read_bytes())
            self.assertNotIn(b"fixture-fixture-private-session", portfolio_bytes)

    def test_receiver_cannot_pick_an_unscoped_or_unrecorded_confirmation(self):
        receipt, _, _ = self.package_fixture(ux=False)
        output = self.root / "wrong.zip"
        other = self.cli("create", "Other")["project"]["id"]
        for name, project_id, confirmation_id, code in (
            (NAME, other, receipt["confirmation_id"], "project_changed"),
            ("Other", other, receipt["confirmation_id"], "unknown_confirmation"),
            (NAME, self.opened["id"], "0" * 32, "unknown_confirmation"),
            (NAME, self.opened["id"], "latest", "invalid_confirmation_reference"),
        ):
            with self.subTest(code=code):
                result = self.export({"confirmation_id": confirmation_id}, output, name=name,
                                     project_id=project_id, expected_exit=1)
                self.assertEqual(result["error"]["code"], code)
                self.assertFalse(output.exists())

        route = handoff_export.ROUTE
        self.assertNotIn(route, EXECUTION_ROUTES)
        exact = {"name": NAME, "project_id": self.opened["id"], "confirmation_id": receipt["confirmation_id"]}
        for headers, expected in (
            ({"Content-Type": "application/json"}, (401, "not_authenticated")),
            ({**self.pair(), "Origin": "https://example.test"}, (403, "invalid_origin")),
        ):
            status, raw = self.send(route, json.dumps(exact), headers=headers)
            self.assertEqual((status, json.loads(raw)["error"]["code"]), expected)

        self.assertTrue(self.paired_export(receipt).startswith(b"PK\x03\x04"))

    def test_export_rejects_a_different_destination_or_incomplete_frozen_record(self):
        receipt, _, _ = self.package_fixture(ux=False)
        occupied = self.root / "occupied.zip"
        occupied.write_bytes(b"Existing creator file")
        result = self.export(receipt, occupied, expected_exit=1)
        self.assertEqual(result["error"]["code"], "export_destination_exists")
        self.assertEqual(occupied.read_bytes(), b"Existing creator file")

        with self.index.project_transaction(NAME, self.opened["id"]) as (db, _):
            db.execute("DELETE FROM handoff_confirmation_original WHERE name='assets/map.png'")
        output = self.root / "incomplete.zip"
        result = self.export(receipt, output, expected_exit=1)
        self.assertEqual(result["error"]["code"], "invalid_confirmation_original")
        self.assertIn("assets/map.png", result["error"]["message"])
        self.assertFalse(output.exists())
        self.assertFalse(list(self.root.glob(".local01-handoff-*")))

    def test_noncolliding_archive_retains_the_pre_repair_bytes(self):
        receipt = {"status": "confirmed", "workspace_id": "w" * 64, "project_id": "fixed-project",
                   "project_name": "Harbor", "project_revision": 3, "source": {"revision": 3},
                   "confirmation_id": "1" * 32, "review_id": "2" * 64, "snapshot_id": "2" * 64,
                   "creator": "Fixture Creator", "confirmed_utc": "2026-12-10T00:00:00+00:00"}
        originals = [
            {"kind": "gdd", "name": "design.txt", "source_id": "3" * 64, "encoding": "utf-8",
             "original": b"# Harbor\n[Map](assets/map.png)\n"},
            {"kind": "attachment", "name": "assets/map.png", "source_id": "4" * 64, "encoding": "binary",
             "original": b"fixed map"},
        ]
        data = handoff_package.build(receipt, {"direction": {"ux": None}}, originals)
        self.assertEqual(sha256(data).hexdigest(), "f395214c2bc8114cedb3960a3fbb99ccc2d264f86ecb9f5401b900873d400b41")

    def test_publish_retains_concurrent_destination_and_cleans_interrupted_output(self):
        output = self.root / "candidate.zip"
        with patch.object(Path, "rename", side_effect=PermissionError("Fixture publish interrupted")):
            with self.assertRaises(PermissionError):
                handoff_export_cli._publish(output, b"Complete archive bytes")
        self.assertFalse(output.exists())
        self.assertFalse(list(self.root.glob(".local01-handoff-*")))

        rename = Path.rename

        def concurrently_created(temporary, target):
            target.write_bytes(b"Another writer's file")
            return rename(temporary, target)

        with patch.object(Path, "rename", concurrently_created), self.assertRaises(ProjectError) as failure:
            handoff_export_cli._publish(output, b"Complete archive bytes")
        self.assertEqual(failure.exception.code, "export_destination_exists")
        self.assertEqual(output.read_bytes(), b"Another writer's file")
        self.assertFalse(list(self.root.glob(".local01-handoff-*")))
