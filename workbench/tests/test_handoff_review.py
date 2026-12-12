"""Verify E05.1 through the Windows CLI and authenticated loopback (ADR-0011, ADR-0032)."""

import codecs
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from workbench.handoff_review import ROUTE
from workbench.instance import Workspace
from workbench.paths import ProjectError
from workbench.projects import DATABASE
from workbench.service import WorkspaceServer


REPOSITORY = Path(__file__).resolve().parents[2]
NAME = "Harbor"
GDD = ("# Harbor\r\nFollow the light [notes](assets/notes.txt) [map](assets/./map.png?view=detail).\r\n"
       "G2: not applicable - No shared values.\r\n"
       "G3: applicable\r\n"
       "G4: not applicable - No compound calculations.\r\n")
NOTES = "Fog covers the 港口.\r\n"
MAP = b"\x89PNG\x00\xff"


class HandoffReviewFixture:
    gdd = GDD

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=REPOSITORY / "logs", prefix="local01-review-")))
        private = self.root / "local-app-data"
        private.mkdir()
        self.environment = {**os.environ, "LOCALAPPDATA": str(private)}
        self.workbench = self.root / "workbench"
        self.workbench.mkdir()
        with patch.dict(os.environ, {"LOCALAPPDATA": str(private)}):
            workspace = Workspace.select(self.workbench)
            server = self.enterContext(WorkspaceServer(workspace, 0))
        workspace.publish(server.instance)
        self.addCleanup(workspace.record.unlink, missing_ok=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        self.server = server
        self.instance = server.instance
        self.project = self.workbench / "gdd-projects" / NAME
        assets = self.project / "assets"
        assets.mkdir(parents=True)
        self.originals = {"gdd.md": codecs.BOM_UTF8 + self.gdd.encode("utf-8"),
                          "assets/notes.txt": codecs.BOM_UTF16_LE + NOTES.encode("utf-16-le"),
                          "assets/map.png": MAP}
        for name, data in self.originals.items():
            (self.project / name).write_bytes(data)
        (assets / "ignored.txt").write_bytes(b"Not referenced")
        self.opened = self.cli("open", NAME)["project"]
        self.source, = self.opened["design_inputs"]

    def cli(self, *args, expected_exit=0):
        process = subprocess.run(
            [sys.executable, "-B", str(REPOSITORY / "local01_cli.py"),
             "--workspace", str(self.workbench), *args],
            cwd=self.root, env=self.environment, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(process.returncode, expected_exit, (args, process.stdout, process.stderr))
        return json.loads(process.stdout if expected_exit == 0 else process.stderr)

    def selected(self, command, *args, name=NAME, expected_exit=0):
        return self.cli(command, name, "--source-id", self.source["id"],
                        "--source-revision", str(self.source["revision"]), *args, expected_exit=expected_exit)


class HandoffReviewTests(HandoffReviewFixture, unittest.TestCase):
    def test_cli_reopens_exact_current_source_and_distinguishes_head_revision(self):
        self.cli("chat", NAME, "A separate project note")
        (self.project / "gdd.md").write_bytes(b"# Later local edit\nThis was never selected.\n")
        database = self.project / DATABASE
        before = database.read_bytes()
        report = self.selected("review")
        self.assertEqual(report, self.selected("review"))
        self.assertEqual((report["project_name"], report["project_id"]), (NAME, self.opened["id"]))
        self.assertEqual((report["project_revision"], report["source"]["revision"]), (2, 1))
        self.assertEqual(report["source"]["id"], self.source["id"])
        self.assertEqual(report["source"]["sha256"], sha256(self.originals["gdd.md"]).hexdigest())
        self.assertEqual(report["source_choices"], [self.source])
        documents = {item["name"]: item for item in report["documents"]}
        self.assertEqual(documents.keys(), self.originals.keys())
        for name, raw in self.originals.items():
            with self.subTest(name=name):
                self.assertEqual((documents[name]["sha256"], documents[name]["size_bytes"]),
                                 (sha256(raw).hexdigest(), len(raw)))
        self.assertEqual((documents["gdd.md"]["text"], documents["gdd.md"]["kind"]), (GDD, "gdd"))
        self.assertEqual((documents["assets/notes.txt"]["text"], documents["assets/notes.txt"]["encoding"]),
                         (NOTES, "utf-16-le"))
        self.assertEqual(documents["assets/map.png"]["encoding"], "binary")
        self.assertNotIn("text", documents["assets/map.png"])
        self.assertNotIn("original", documents["assets/map.png"])
        evidence = report["rule_evidence"]
        self.assertIsNone(evidence["receipt"])
        self.assertEqual((evidence["layers"]["G1"]["status"], evidence["counts"]["passed"]), ("pending", 0))
        self.assertEqual(before, database.read_bytes())

    def test_review_compares_checks_against_captured_material_and_keeps_receipt_identity(self):
        checked = self.selected("local01-check-gdd", "--operation-id", "check-original")
        evidence = self.selected("review")["rule_evidence"]
        self.assertEqual(evidence["layers"], checked["layers"])
        self.assertEqual(evidence["counts"], checked["counts"])
        self.assertEqual(evidence["counts"]["passed"], 1)
        self.assertEqual([evidence["layers"][key]["status"] for key in ("G1", "G2", "G3", "G4")],
                         ["pass", "not_applicable", "pending", "not_applicable"])
        self.assertEqual(evidence["receipt"], {
            "kind": "stored", **{key: checked[key] for key in (
                "project_revision", "source", "operation_id", "result_id", "checked_utc",
            )},
        })

        (self.project / "assets" / "map.png").write_bytes(b"Changed binary")
        changed = self.selected("review")
        structure = changed["rule_evidence"]["layers"]["G1"]
        self.assertEqual(structure["status"], "stale")
        findings = {item["target"]: item for item in structure["findings"]}
        map_finding = findings["assets/./map.png?view=detail"]
        self.assertEqual((map_finding["status"], map_finding["observed_status"]), ("stale", "pass"))
        self.assertNotIn("evidence_origin", map_finding)
        notes_finding = findings["assets/notes.txt"]
        self.assertEqual(notes_finding["status"], "pass")
        self.assertEqual(notes_finding["evidence_origin"]["result_id"], checked["result_id"])
        self.assertEqual(changed["rule_evidence"]["counts"]["passed"], 0)
        self.assertEqual(changed["rule_evidence"]["receipt"], evidence["receipt"])
        map_ref = next(item for item in changed["documents"] if item["name"] == "assets/map.png")
        self.assertEqual(map_ref["sha256"], sha256(b"Changed binary").hexdigest())

        (self.project / "assets" / "notes.txt").unlink()
        missing = self.selected("review")["rule_evidence"]["layers"]["G1"]
        self.assertIn(("missing_file", "assets/notes.txt"), [
            (item["code"], item["target"]) for item in missing["findings"]
        ])

    def test_selection_required_and_missing_reference_previews_never_dispatch_or_write(self):
        (self.project / "assets" / "notes.txt").unlink()
        database = self.project / DATABASE
        before = database.read_bytes()
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            missing = self.cli("review", NAME)
            preview = self.selected("review")["rule_evidence"]
        self.assertEqual((missing["selection_status"], missing["source"], missing["documents"]),
                         ("selection_required", None, []))
        self.assertEqual(missing["source_choices"], [self.source])
        self.assertEqual(missing["rule_evidence"]["next_action"], "select_gdd")
        self.assertTrue(all(item["status"] == "pending" for item in missing["rule_evidence"]["layers"].values()))
        self.assertEqual(preview["next_action"], "run_checks")
        self.assertIsNone(preview["receipt"])
        self.assertEqual(preview["counts"]["passed"], 0)
        issue, = preview["layers"]["G1"]["findings"]
        self.assertEqual((issue["code"], issue["target"], issue["status"]), ("missing_file", "assets/notes.txt", "issue"))
        self.assertEqual(before, database.read_bytes())

    def test_service_rejects_stale_foreign_partial_and_unscoped_review(self):
        other = self.cli("create", "Other")["project"]
        selection = {"name": NAME, "project_id": self.opened["id"], "source_id": self.source["id"],
                     "source_revision": self.source["revision"]}
        with self.assertRaises(ProjectError) as wrong_project:
            self.instance.request("POST", ROUTE, {**selection, "project_id": other["id"]})
        self.assertEqual(wrong_project.exception.code, "project_changed")
        for body in ({**selection, "name": "Other", "project_id": other["id"]},
                     {**selection, "source_revision": None}):
            with self.subTest(body=body), self.assertRaises(ProjectError) as wrong_source:
                self.instance.request("POST", ROUTE, body)
            self.assertEqual(wrong_source.exception.code, "gds_source_mismatch")
        with closing(HTTPConnection("127.0.0.1", self.instance.port, timeout=3)) as connection:
            connection.request("POST", ROUTE, json.dumps(selection), {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 401)
                self.assertNotIn("documents", json.load(response))
        successor = self.root / "new.txt"
        successor.write_bytes(b"# New source\nTake the other route.\n")
        self.cli("import-txt", NAME, str(successor))
        rejected = self.selected("review", expected_exit=1)
        self.assertEqual(set(rejected), {"error"})
        self.assertEqual(rejected["error"]["code"], "gds_source_mismatch")

    def test_review_does_not_initialize_existing_design_or_blank_state(self):
        recoverable = self.project.parent / "Recoverable"
        recoverable.mkdir()
        (recoverable / "gdd.md").write_bytes(b"# Uninitialized\n")
        self.assertEqual(self.cli("review", "Recoverable", expected_exit=1)["error"]["code"],
                         "project_uninitialized")
        self.assertFalse((recoverable / DATABASE).exists())
        (recoverable / DATABASE).touch()
        self.assertEqual(self.cli("review", "Recoverable", expected_exit=1)["error"]["code"],
                         "project_uninitialized")
        self.assertEqual((recoverable / DATABASE).read_bytes(), b"")
