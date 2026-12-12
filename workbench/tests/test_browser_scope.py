"""Browser confinement tests on synthetic Windows data (ADR-0031, ADR-0035)."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbench import browser_scope, execution_results
from workbench.paths import ProjectError


class BrowserScopeTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory(dir="logs"))).resolve()
        self.root = self.base / "approved"
        self.root.mkdir()
        self.enterContext(patch.object(browser_scope, "REPOSITORIES", (self.root,)))

    def test_only_named_roots(self):
        browser_scope.require_workspace(self.root)
        for path in (self.base, self.base / "approved-copy", self.root / ".." / "other", Path("relative")):
            with self.assertRaises(ProjectError):
                browser_scope.require_workspace(path)

    def test_static_file_single_link(self):
        file = self.root / "index.html"
        file.write_bytes(b"ok")
        self.assertEqual(browser_scope.asset(self.root, file.name), b"ok")
        os.link(file, self.base / "other")
        with self.assertRaises(ProjectError):
            browser_scope.asset(self.root, file.name)

    def test_opaque_ownership_roundtrip(self):
        task = "a" * 32
        card = dict(task_id=task, directory=str(self.base / "tasks" / task))
        shown = browser_scope.present({"turns": [card]})["turns"][0]
        self.assertEqual(shown["directory"], "task:" + task)
        with self.assertRaises(ProjectError):
            browser_scope.bind_resume(card.copy(), self.base)
        with self.assertRaises(ProjectError):
            browser_scope.bind_resume({**shown, "task_id": "b" * 32}, self.base)
        browser_scope.bind_resume(shown, self.base)
        self.assertEqual(shown, card)

    def test_existing_artifact_cannot_be_replaced_or_deleted(self):
        original = self.root / "result.json"
        original.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            execution_results._write_result(self.root, original.name, b"later")
        self.assertEqual(original.read_bytes(), b"original")
        self.assertEqual(len(list(self.root.glob(".executor-*.tmp"))), 1)
