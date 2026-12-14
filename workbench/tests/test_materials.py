"""Exclusive publication and last-moment revocation (ADR-0031, ADR-0035)."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbench import materials, operation_access, projects
from workbench.instance import Workspace
from workbench.operation_rounds import OperationRounds
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


class MaterialTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="logs"))).resolve()
        self.index = ProjectIndex(self.root)
        self.project = self.index.create("Sample")["project"]
        self.path = self.root / "Sample" / "downloads"
        rounds = OperationRounds(Workspace(self.root, "fixture", self.root / "instance.json"))
        self.valid = True
        access = rounds.enter(rounds.epoch, valid=lambda: self.valid)
        token = operation_access._current.set(access)
        self.addCleanup(operation_access._current.reset, token)

    def save(self, name="paper.txt", data=b"first"):
        with operation_access.commit(), self.index.project_transaction(
                "Sample", self.project["id"], include_path=True) as (_, _, project):
            return materials._save(project, name, data)

    def test_only_new_copies_and_exact_bytes(self):
        first = self.save()
        second = self.save(data=b"second")
        self.assertEqual(first, dict(file="paper.txt", bytes=5, sha256=sha256(b"first").hexdigest()))
        self.assertEqual(second["file"], "paper (1).txt")
        self.assertEqual({p.name:p.read_bytes() for p in self.path.iterdir()},
                         {"paper.txt":b"first", "paper (1).txt":b"second"})
        self.assertFalse(hasattr(materials, "request"))
        self.assertFalse(hasattr(materials, "_replace"))

    def test_invalid_names_and_sizes_cannot_create_a_directory(self):
        for name in ("../paper.txt", "D:/other.pdf", "file.exe", "note.url", "device.txt:stream"):
            with self.assertRaises(ProjectError):
                self.save(name)
        with self.assertRaises(ProjectError):
            self.save(data=b"x" * (materials.material_fetch.MAX_BYTES + 1))
        self.assertFalse(self.path.exists())

    def test_linked_name_refused_and_existing_content_unchanged(self):
        self.save()
        (self.path / "duplicate.txt").hardlink_to(self.path / "paper.txt")
        with self.assertRaises(ProjectError) as failure:
            self.save()
        self.assertEqual(failure.exception.code, "unsafe_path")
        self.assertEqual((self.path / "paper.txt").read_bytes(), b"first")
        self.assertEqual(len(list(self.path.iterdir())), 2)

    def revoke_after(self, action):
        def revoke(*args, **kwargs):
            result = action(*args, **kwargs)
            self.valid = False
            return result
        return revoke

    def denied(self, action):
        with self.assertRaises(ProjectError) as error:
            action()
        self.assertEqual(error.exception.code, "access_expired")

    def test_revoke_during_workspace_and_project_path_checks(self):
        root = self.root / "empty"
        attributes = projects.attributes
        with patch.object(projects, "attributes", side_effect=lambda path:
                          self.revoke_after(attributes)(path) if path == root else attributes(path)):
            self.denied(lambda: ProjectIndex(root).create("Absent"))
        self.assertFalse(root.exists())
        self.valid = True
        key = self.index._directory_id(self.path.parent)
        with patch.object(self.index, "_directory_id", side_effect=self.revoke_after(self.index._directory_id)):
            self.denied(lambda: self.index.remove_from_workbench("Sample", key))
        self.assertFalse(self.index._removed_from_workbench(self.path.parent))

    def test_revoke_during_directory_check_or_name_selection(self):
        with patch.object(materials, "attributes", side_effect=self.revoke_after(materials.attributes)):
            self.denied(self.save)
        self.assertFalse(self.path.exists())
        self.valid = True
        self.save()
        with patch.object(materials, "_free", side_effect=self.revoke_after(materials._free)):
            self.denied(self.save)
        self.assertEqual(list(self.path.iterdir()), [self.path / "paper.txt"])
