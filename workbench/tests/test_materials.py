"""Project-bound writes and confirmation tests (ADR-0031, ADR-0035)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbench import materials
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


class MaterialTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="logs"))).resolve()
        self.index = ProjectIndex(self.root)
        self.project = self.index.create("Sample")["project"]
        self.scope = {"name": "Sample", "project_id": self.project["id"]}
        self.path = self.root / "Sample" / "downloads"
        self.fetch = self.enterContext(patch.object(materials.material_fetch, "fetch"))
        self.fetch.return_value = ("paper.txt", b"first")

    def save(self):
        return materials.request(self.index, {**self.scope, "url": "https://example.org/paper.txt",
                                              "action": "save"}, "session")

    def confirm(self, proof, session="session"):
        return materials.request(self.index, {**self.scope, "action": "replace", "confirmation": proof}, session)

    def test_new_copy_and_confirmation_preserve_both(self):
        first = self.save()
        self.assertNotIn("confirmation", first)
        self.fetch.return_value = ("paper.txt", b"second")
        second = self.save()
        self.assertEqual(second["file"], "paper (1).txt")
        self.assertEqual((self.path / "paper.txt").read_bytes(), b"first")
        proof = second["confirmation"]
        for bad, session in ((proof, "other"), ({**proof, "original": "other.txt"}, "session")):
            with self.assertRaises(ProjectError):
                self.confirm(bad, session)
        receipt = self.confirm(proof)
        self.assertEqual((self.path / receipt["previous"]).read_bytes(), b"first")
        self.assertEqual((self.path / "paper.txt").read_bytes(), b"second")
        with self.assertRaises(ProjectError):
            self.confirm(proof)
        self.assertEqual(self.fetch.call_count, 2)

    def test_stale_and_expired_confirmation(self):
        self.save()
        proof = self.save()["confirmation"]
        with patch.object(materials.time, "time", return_value=proof["expires"]+1), self.assertRaises(ProjectError):
            self.confirm(proof)
        (self.path / "paper.txt").write_bytes(b"new")
        with self.assertRaises(ProjectError):
            self.confirm(proof)
        self.assertEqual((self.path / "paper.txt").read_bytes(), b"new")

    def test_no_arbitrary_destination_and_no_fetch_for_wrong_scope(self):
        for override in ({"project_id": "other"}, {"path": "elsewhere"}, {"filename": "test.exe"}):
            with self.assertRaises(ProjectError):
                materials.request(self.index, {**self.scope, "url": "https://example.org/paper.txt",
                                               "action": "save", **override}, "session")
        self.fetch.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_read_without_saving(self):
        self.fetch.return_value = {"text": "Article", "truncated": False}
        reply = materials.request(self.index, {**self.scope, "url": "https://example.org/",
                                               "action": "read"}, "session")
        self.assertEqual(reply["text"], "Article")
        self.assertFalse(self.path.exists())
