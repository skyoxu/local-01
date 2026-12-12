"""Exercise the Windows file-only H1 recipient with isolated ZIP fixtures."""

from base64 import b64decode
from hashlib import sha256
import json
from zipfile import ZipFile
import unittest
import warnings

from workbench.tests.test_handoff_export import HandoffPackageFixture


class HandoffReaderTests(HandoffPackageFixture, unittest.TestCase):
    def receive(self, path, *args, expected_exit=0):
        # This nonexistent workspace would fail if inspection performed service discovery.
        workspace = self.root / "never-created-workspace"
        return self.cli("--workspace", str(workspace), "inspect-handoff", str(path), *args, expected_exit=expected_exit)

    def test_offline_recipient_reads_chinese_design_decision_and_exact_originals(self):
        receipt, prepared, original = self.package_fixture()
        recipient = self.root / "recipient"
        recipient.mkdir()
        delivery = recipient / "handoff.zip"
        self.export(receipt, delivery)
        sent = delivery.read_bytes()
        self.server.shutdown()
        result = self.receive(delivery)
        self.assertEqual(result["status"], "verified")
        for key in ("confirmation_id", "snapshot_id", "creator", "confirmed_utc", "project_revision", "source"):
            self.assertEqual(result["decision"][key], receipt[key], key)
        self.assertEqual(result["design"], {"path": "design.md", "text": self.gdd})
        self.assertEqual(result["original_gdd"], "originals/design.txt")
        self.assertEqual(result["source_members"][receipt["source"]["id"]], result["original_gdd"])
        map_link = next(item for item in result["relative_links"] if item["target"] == "assets/map.png")
        self.assertEqual((map_link["from_member"], map_link["member"]),
                         (result["original_gdd"], "originals/assets/map.png"))
        for key in ("mechanics", "pillars", "rule_evidence"):
            self.assertEqual(result["portfolio"][key], prepared["portfolio"][key])
        for name, data in {"originals/design.txt": original,
                           "originals/assets/map.png": self.originals["assets/map.png"],
                           "originals/assets/notes.txt": self.originals["assets/notes.txt"]}.items():
            member = self.receive(delivery, "--member", name)["member"]
            self.assertEqual(b64decode(member["content_base64"]), data)
            self.assertEqual(result["source_members"][member["source_id"]], name)
            self.assertEqual(member["sha256"], sha256(data).hexdigest())
        self.assertEqual(list(recipient.iterdir()), [delivery])
        self.assertEqual(delivery.read_bytes(), sent)

    def test_colliding_gb18030_source_and_attachment_folder_resolve_in_the_offline_reader(self):
        self.gdd += "\r\n[Appendix](design.txt/assets/appendix.txt#archive)\r\n"
        original_attachment = "# Archive\r\nThe original rules appendix.\r\n".encode("utf-16")
        nested = self.project / "design.txt" / "assets"
        nested.mkdir(parents=True)
        (nested / "appendix.txt").write_bytes(original_attachment)
        receipt, _, original = self.package_fixture(encoding="gb18030")
        package_path = self.root / "colliding.zip"
        first = self.export(receipt, package_path)
        self.assertEqual(first["sha256"], self.export(receipt, self.root / "colliding-repeat.zip")["sha256"])
        self.server.shutdown()

        result = self.receive(package_path)
        self.assertEqual(result["design"]["text"], self.gdd)
        links = {item["target"]: item for item in result["relative_links"]}
        appendix = links["design.txt/assets/appendix.txt#archive"]
        self.assertEqual((appendix["from_member"], appendix["anchor"]), (result["original_gdd"], "archive"))
        self.assertEqual(result["members"][appendix["member"]]["original_name"], "design.txt/assets/appendix.txt")
        self.assertNotEqual(appendix["member"], result["original_gdd"])
        with ZipFile(package_path) as archive:
            self.assertEqual(archive.read(result["original_gdd"]), original)
            self.assertEqual(archive.read(appendix["member"]), original_attachment)
            self.assertEqual(archive.read("design.md").decode(), self.gdd)
            self.assertIn(b"inspect-handoff link index", archive.read("README.md"))
            payloads = {name: archive.read(name) for name in archive.namelist() if name != appendix["member"]}
        details = {"member": appendix["member"], "role": "attachment", "original_name": "design.txt/assets/appendix.txt"}
        for remove_declaration in (False, True):
            with self.subTest(remove_declaration=remove_declaration):
                if remove_declaration:
                    manifest = json.loads(payloads["manifest.json"])
                    del manifest["members"][appendix["member"]]
                    payloads["manifest.json"] = json.dumps(manifest).encode("utf-8")
                altered = self.root / f"missing-collision-{remove_declaration}.zip"
                with ZipFile(altered, "w") as archive:
                    for name, content in payloads.items():
                        archive.writestr(name, content)
                error = self.receive(altered, expected_exit=1)["error"]
                self.assertEqual(error["code"], "missing_handoff_member")
                self.assertEqual(error["details"], details)
                self.assertIn(details["original_name"], error["message"])

    def test_utf16_design_preserves_bom_and_links_to_its_actual_archive_member(self):
        receipt, _, original = self.package_fixture(ux=False, encoding="utf-16")
        delivery = self.root / "utf16.zip"
        self.export(receipt, delivery)
        self.server.shutdown()
        result = self.receive(delivery)
        self.assertEqual(result["design"]["text"], self.gdd)
        self.assertEqual(result["original_gdd"], "originals/design.txt")
        notes = next(link for link in result["relative_links"] if link["target"] == "assets/notes.txt")
        self.assertEqual(notes["member"], "originals/assets/notes.txt")
        with ZipFile(delivery) as archive:
            self.assertEqual(archive.read(result["original_gdd"]), original)
            self.assertEqual(archive.read(notes["member"]), self.originals["assets/notes.txt"])

    def test_reader_identifies_missing_corrupt_or_misdirected_original(self):
        receipt, _, _ = self.package_fixture(ux=False)
        delivery = self.root / "handoff.zip"
        self.export(receipt, delivery)
        with ZipFile(delivery) as archive:
            payloads = {name: archive.read(name) for name in archive.namelist()}
        map_name = "originals/assets/map.png"
        notes = "originals/assets/notes.txt"
        self.server.shutdown()

        def rewrite(filename, changes):
            altered = {**payloads, **changes}
            with ZipFile(self.root / filename, "w") as archive:
                for name, data in altered.items():
                    if data is not None:
                        archive.writestr(name, data)
            return self.root / filename

        without_member = json.loads(payloads["manifest.json"])
        without_member["members"].pop(notes)
        misdirected = json.loads(payloads["manifest.json"])
        misdirected["members"][map_name]["original_name"] = "../map.png"
        for file, code, member, role in (
            (rewrite("missing.zip", {map_name: None}), "missing_handoff_member", map_name, "attachment"),
            (rewrite("dishonest.zip", {notes: None, "manifest.json": json.dumps(without_member)}),
             "missing_handoff_member", notes, "attachment"),
            (rewrite("changed.zip", {map_name: b"Same file name, different bytes."}), "handoff_member_digest",
             map_name, "attachment"),
            (rewrite("misdirected.zip", {"manifest.json": json.dumps(misdirected)}), "invalid_handoff",
             map_name, "attachment"),
            (rewrite("missing-decision.zip", {"decision.json": None}), "missing_handoff_member", "decision.json", "decision"),
        ):
            with self.subTest(file=file.name):
                error = self.receive(file, expected_exit=1)["error"]
                self.assertEqual(error["code"], code)
                self.assertEqual(error["details"], {"member": member, "role": role})
                self.assertIn(member, error["message"])

    def test_offline_reader_rejects_ux_with_an_experience_artifact_omitted_everywhere(self):
        receipt, _, _ = self.package_fixture()
        delivery = self.root / "handoff.zip"
        self.export(receipt, delivery)
        self.server.shutdown()
        missing = "native-ux/EXPERIENCE.md"
        with ZipFile(delivery) as source:
            payloads = {name: source.read(name) for name in source.namelist() if name != missing}
        portfolio = json.loads(payloads["portfolio.json"])
        ux = portfolio["direction"]["ux"]
        self.assertNotIn("session_id", ux)
        ux["artifacts"] = [entry for entry in ux["artifacts"] if entry["name"] != "EXPERIENCE.md"]
        payloads["portfolio.json"] = json.dumps(portfolio).encode("utf-8")

        manifest = json.loads(payloads["manifest.json"])
        del manifest["members"][missing]
        manifest["members"]["portfolio.json"].update(
            sha256=sha256(payloads["portfolio.json"]).hexdigest(), size_bytes=len(payloads["portfolio.json"]),
        )
        payloads["manifest.json"] = json.dumps(manifest).encode("utf-8")
        altered = self.root / "incomplete-ux.zip"
        with ZipFile(altered, "w") as archive:
            for name, content in payloads.items():
                archive.writestr(name, content)
        error = self.receive(altered, expected_exit=1)["error"]
        self.assertEqual(error["code"], "missing_handoff_member")
        self.assertEqual(error["details"], {"member": missing, "role": "native_ux"})
        self.assertIn(missing, error["message"])

    def test_ux_portfolio_requires_review_sections_and_matching_selections(self):
        receipt, _, _ = self.package_fixture()
        delivery = self.root / "handoff.zip"
        self.export(receipt, delivery)
        self.server.shutdown()
        with ZipFile(delivery) as source:
            payloads = {name: source.read(name) for name in source.namelist()}
        original = payloads["portfolio.json"]

        mechanic_field = {"field": "selection.mechanic_ids"}
        variants = (
            ("missing-mechanics", "mechanics", {"missing_fields": ["mechanics"]}, None),
            ("missing-pillars", "pillars", {"missing_fields": ["pillars"]}, None),
            ("wrong-mechanics", "mechanics_result_id", {"field": "selection.mechanics_result_id"}, "f" * 64),
            ("wrong-pillars", "pillar_result_id", {"field": "selection.pillar_result_id"}, "f" * 64),
            ("wrong-ux", "ux_result_id", {"field": "selection.ux_result_id"}, "f" * 64),
            ("wrong-mechanic-ids", "mechanic_ids", mechanic_field, ["clue"]),
            ("duplicate-mechanic-ids", "mechanic_ids", mechanic_field, ["flip", "flip"]),
            ("empty-mechanic-ids", "mechanic_ids", mechanic_field, []),
            ("null-mechanic-ids", "mechanic_ids", mechanic_field, None),
        )
        for label, field, expected, value in variants:
            with self.subTest(label=label):
                portfolio = json.loads(original)
                if "missing_fields" in expected:
                    del portfolio[field]
                else:
                    portfolio["selection"][field] = value
                if label in {"duplicate-mechanic-ids", "empty-mechanic-ids"}:
                    saved = portfolio["mechanics"]["mechanisms"][0]
                    portfolio["mechanics"]["mechanisms"] = [saved] * len(value)
                payloads["portfolio.json"] = json.dumps(portfolio).encode("utf-8")
                manifest = json.loads(payloads["manifest.json"])
                manifest["members"]["portfolio.json"].update(
                    sha256=sha256(payloads["portfolio.json"]).hexdigest(), size_bytes=len(payloads["portfolio.json"]),
                )
                payloads["manifest.json"] = json.dumps(manifest).encode("utf-8")
                altered = self.root / f"{label}.zip"
                with ZipFile(altered, "w") as archive:
                    for name, content in payloads.items():
                        archive.writestr(name, content)
                error = self.receive(altered, expected_exit=1)["error"]
                self.assertEqual(error["code"], "invalid_handoff")
                self.assertEqual(error["details"], {"member": "portfolio.json", "role": "portfolio", **expected})
                self.assertIn(field, error["message"])

    def test_distinct_windows_spellings_with_the_same_portable_key_keep_both_originals(self):
        originals = {"stra\u00dfe.txt": b"Street evidence.", "strasse.txt": b"Separate transliteration evidence."}
        for name, original in originals.items():
            try:
                with (self.project / "assets" / name).open("xb") as stream:
                    stream.write(original)
            except FileExistsError:
                self.skipTest("The fixture volume aliases these spellings.")
            self.gdd += f"\r\n[Evidence](assets/{name})\r\n"

        receipt, _, _ = self.package_fixture(ux=False)
        delivery = self.root / "portable.zip"
        self.export(receipt, delivery)
        self.server.shutdown()
        received = self.receive(delivery)
        paths = {item["target"]: item["member"] for item in received["relative_links"]}
        self.assertNotEqual(paths["assets/stra\u00dfe.txt"].casefold(), paths["assets/strasse.txt"].casefold())
        with ZipFile(delivery) as archive:
            for name, content in originals.items():
                member = paths[f"assets/{name}"]
                self.assertEqual(archive.read(member), content)
                self.assertEqual(received["members"][member]["original_name"], f"assets/{name}")

    def test_reader_rejects_unsafe_and_ambiguous_zip_member_names(self):
        for name, code in (
            ("../outside.txt", "invalid_handoff_path"),
            ("C:/absolute.txt", "invalid_handoff_path"),
            ("originals/extra/../../escape", "invalid_handoff_path"),
            ("originals/notes.txt", "duplicate_handoff_member"),
            ("ORIGINALS/NOTES.TXT", "duplicate_handoff_member"),
            ("originals/notes.txt/other", "duplicate_handoff_member"),
        ):
            with self.subTest(name=name):
                delivery = self.root / "unsafe.zip"
                with ZipFile(delivery, "w") as archive, warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("originals/notes.txt", b"Fixture notes")
                    archive.writestr(name, b"Second entry")
                self.assertEqual(self.receive(delivery, expected_exit=1)["error"]["code"], code)
        self.assertFalse((self.root.parent / "outside.txt").exists())
