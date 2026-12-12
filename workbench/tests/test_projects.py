"""Exercise the SQLite project index on isolated Windows paths (ADR-0011)."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sqlite3
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbench.paths import ProjectError
from workbench.projects import DATABASE, ProjectIndex


_REPO = Path(__file__).resolve().parents[2]


class ProjectIndexTests(unittest.TestCase):
    def setUp(self):
        logs = _REPO / "logs"
        logs.mkdir(exist_ok=True)
        directory = self.enterContext(TemporaryDirectory(dir=logs, prefix="local01-index-"))
        self.base = Path(directory)
        self.root = self.base / "workspace"
        self.index = ProjectIndex(self.root)

    def test_scan_missing_workspace_is_read_only(self):
        self.assertEqual(self.index.scan(), [])
        self.assertFalse(self.root.exists())

    def test_scan_and_explicit_recovery_preserve_existing_design_and_empty_projects(self):
        empty = self.root / "\u949f\u697c"
        legacy = self.root / "\u96fe\u6e2f"
        (empty / "nested").mkdir(parents=True)
        legacy.mkdir()
        design = legacy / "GDD.md"
        original = "# \u6838\u5fc3\u73a9\u6cd5\r\n".encode("utf-8")
        design.write_bytes(original)
        (self.root / "ordinary.txt").touch()
        entries = {entry["name"]: entry for entry in self.index.scan()}
        self.assertEqual(set(entries), {empty.name, legacy.name})
        self.assertEqual(entries[empty.name]["status"], "needs_initialization")
        self.assertEqual(entries[legacy.name]["status"], "recoverable")
        self.assertEqual(self.index.open(empty.name)["status"], "needs_initialization")
        self.assertFalse((empty / DATABASE).exists())
        self.assertFalse((legacy / DATABASE).exists())
        recovered = self.index.open(legacy.name)
        detail = recovered["project"]
        self.assertEqual(recovered["status"], "recovered")
        self.assertEqual(detail["revision"], 1)
        self.assertEqual(detail["design_source"], "gdd.md")
        self.assertEqual(design.read_bytes(), original)
        self.assertEqual(ProjectIndex(self.root).open(legacy.name)["project"], detail)
        self.assertEqual(self.index.create(empty.name)["status"], "initialized")
        self.assertEqual({entry["status"] for entry in self.index.scan()}, {"ready"})

    def test_projects_have_independent_details_and_duplicate_create_is_stable(self):
        first = self.index.create("Harbor")["project"]
        second = self.index.create("\u949f\u697c")["project"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["revision"], 0)
        self.assertEqual(first["messages"], [])
        self.assertIn("open", first["actions"])
        with sqlite3.connect(self.root / first["name"] / DATABASE) as connection:
            connection.execute("UPDATE project SET options = ?", ('{"research": "skipped"}',))
        connection.close()
        duplicate = ProjectIndex(self.root).create("harbor")
        self.assertEqual(duplicate["status"], "exists")
        self.assertEqual(duplicate["project"]["id"], first["id"])
        self.assertEqual(duplicate["project"]["name"], first["name"])
        self.assertEqual(duplicate["project"]["options"], {"executor": "opencode", "research": "skipped"})
        self.assertEqual(self.index.open(second["name"])["project"], second)
        self.assertEqual(len(self.index.scan()), 2)

    def test_copied_projects_have_distinct_stable_scoped_identities(self):
        original = self.index.create("Harbor")["project"]
        shutil.copytree(self.root / "Harbor", self.root / "Harbor Copy")
        duplicate = self.index.open("Harbor Copy")["project"]

        self.assertNotEqual(original["id"], duplicate["id"])
        self.assertEqual(duplicate, ProjectIndex(self.root).open("Harbor Copy")["project"])
        self.assertEqual(original, ProjectIndex(self.root).open("Harbor")["project"])

    def test_concurrent_creates_share_one_persisted_identity(self):
        with ThreadPoolExecutor(4) as threads:
            results = list(threads.map(self.index.create, ["Clock"] * 8))
        self.assertEqual(len({result["project"]["id"] for result in results}), 1)
        self.assertEqual(len(self.index.scan()), 1)

    def test_invalid_names_fail_before_creating_the_root(self):
        names = ["", ".", "..", "..\\escape", "x/y", r"C:\outside", r"\\host\share",
                 "NUL", "CoN .txt", "COM\u00b9.log", "LPT9", "CONOUT$", "a:stream",
                 "trailing. ", "control\x1f", "a?b", "\U0001f600" * 128]
        for name in names:
            with self.subTest(name=name), self.assertRaises(ProjectError) as caught:
                self.index.create(name)
            self.assertEqual(caught.exception.code, "invalid_name")
        self.assertFalse(self.root.exists())
        with self.assertRaises(ProjectError) as caught:
            self.index.open("unknown")
        self.assertEqual(caught.exception.code, "unknown_project")

    def test_reparse_points_and_database_hardlinks_are_rejected(self):
        self.root.mkdir()
        outside = self.base / "outside"
        outside.mkdir()
        junction = self.root / "junction"
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/j", str(junction), str(outside)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.addCleanup(os.rmdir, junction)
        self.assertEqual(self.index.scan(), [])
        with self.assertRaises(ProjectError) as caught:
            self.index.create(junction.name)
        self.assertEqual(caught.exception.code, "unsafe_path")
        linked_workspace = ProjectIndex(junction)
        with self.assertRaises(ProjectError) as caught:
            linked_workspace.scan()
        self.assertEqual(caught.exception.code, "unsafe_path")
        self.assertEqual(list(outside.iterdir()), [])

        victim = outside / "original"
        victim.write_bytes(b"preserve this")
        unsafe = self.root / "unsafe"
        unsafe.mkdir()
        os.link(victim, unsafe / DATABASE)
        with self.assertRaises(ProjectError) as caught:
            self.index.create(unsafe.name)
        self.assertEqual(caught.exception.code, "unsafe_path")
        self.assertEqual(victim.read_bytes(), b"preserve this")

    def test_io_error_includes_path_and_can_be_retried(self):
        self.root.mkdir()
        with patch("workbench.projects.os.scandir", side_effect=PermissionError(13, "Access denied", self.root)):
            with self.assertRaises(ProjectError) as caught:
                self.index.scan()
        self.assertEqual(caught.exception.code, "project_io")
        self.assertEqual(caught.exception.path, self.root)
        self.assertEqual(self.index.scan(), [])

    def test_interrupted_initialization_is_recoverable_without_scan_writes(self):
        project = self.root / "abandoned"
        project.mkdir(parents=True)
        database = project / DATABASE
        database.touch()
        before = database.stat().st_mtime_ns
        result = self.index.scan()
        self.assertEqual(result[0]["status"], "recoverable")
        self.assertEqual(database.stat().st_mtime_ns, before)
        self.assertEqual(database.read_bytes(), b"")
        self.assertEqual(list(project.iterdir()), [database])
        self.assertEqual(self.index.open(project.name)["status"], "recovered")
        self.assertEqual(self.index.scan()[0]["status"], "ready")

    def test_one_malformed_project_does_not_hide_valid_projects(self):
        healthy = self.index.create("healthy")["project"]
        bad = self.root / "broken"
        (bad / DATABASE).mkdir(parents=True)
        damaged = self.root / "damaged"
        damaged.mkdir()
        (damaged / DATABASE).write_bytes(b"Not a SQLite database")
        summaries = {entry["name"]: entry for entry in self.index.scan()}
        self.assertEqual(summaries[healthy["name"]]["status"], "ready")
        self.assertEqual(summaries[bad.name]["status"], "unavailable")
        self.assertEqual(summaries[bad.name]["error"]["code"], "unsafe_path")
        self.assertIn(str(bad / DATABASE), summaries[bad.name]["error"]["message"])
        self.assertEqual(summaries[damaged.name]["status"], "unavailable")
        self.assertEqual(summaries[damaged.name]["error"]["code"], "project_io")
        self.assertEqual((damaged / DATABASE).read_bytes(), b"Not a SQLite database")
