"""Check revision-scoped original and sidecar snapshots on Windows (ADR-0011, AD-1)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench.gds_sources import select_design_input
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


class DesignSourceTests(unittest.TestCase):
    def test_late_recovery_uses_capture_revision_instead_of_inventing_history(self):
        base = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=base, prefix="gds-late-capture-test-")))
        harbor = root / "Harbor"
        harbor.mkdir()
        path = harbor / "gdd.md"
        path.write_bytes(b"Original v1")
        index = ProjectIndex(root)
        first = index.open("Harbor")["project"]
        old_id = first["design_inputs"][0]["id"]
        with index.project_transaction("Harbor", first["id"]) as (connection, _):
            connection.execute("DROP TABLE gds_recovered")
            connection.execute("UPDATE project SET revision=3")
        path.write_bytes(b"Live content available at v3")
        current = index.open("Harbor")["project"]
        captured = current["design_inputs"][0]
        self.assertEqual(captured["revision"], 3)
        with index.project_transaction("Harbor", first["id"]) as (connection, _):
            with self.assertRaises(ProjectError):
                select_design_input(connection, first["id"], 1, old_id)
            stored = select_design_input(connection, first["id"], 3, captured["id"])
            self.assertEqual(stored[0].original, b"Live content available at v3")

    def test_recovery_is_immutable_and_intake_ids_bind_project_and_revision(self):
        base = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=base, prefix="gds-source-test-")))
        harbor = root / "Harbor"
        harbor.mkdir()
        docs = {"gdd.md": b"# Harbor\r\nOriginal\r\n", "epics.md": b"# Historical epics\n",
                "decision-log.md": b"# Creator's original decision\n"}
        for filename, data in docs.items():
            (harbor / filename).write_bytes(data)
        index = ProjectIndex(root)
        first = index.open("Harbor")["project"]
        recovered = first["design_inputs"][0]
        self.assertEqual((recovered["revision"], recovered["filename"]), (1, "gdd.md"))
        for filename, data in docs.items():
            self.assertEqual((harbor / filename).read_bytes(), data)
        (harbor / "gdd.md").write_bytes(b"New live version")
        index.submit_intake("Harbor", first["id"],
                            IntakeSubmission("revision-two", 1, IntakeContent.txt("new.txt", b"Imported GDD")))
        second = index.open("Harbor")["project"]
        self.assertEqual(second["revision"], 2)
        self.assertEqual(second["design_inputs"][0], {**recovered, "edit_blocked": True})
        new = second["design_inputs"][1]
        with index.project_transaction("Harbor", first["id"]) as (connection, _):
            old = select_design_input(connection, first["id"], 1, recovered["id"])
            self.assertEqual({document.name: document.original for document in old}, docs)
            selected = select_design_input(connection, first["id"], 2, new["id"])
            self.assertEqual([document.original for document in selected], [b"Imported GDD"])
            with self.assertRaisesRegex(ProjectError, "project and revision"):
                select_design_input(connection, first["id"], 2, recovered["id"])
        clock = index.create("Clock")["project"]
        index.submit_intake("Clock", clock["id"],
                            IntakeSubmission("revision-one", 0, IntakeContent.txt("clock.txt", b"Clock GDD")))
        with index.project_transaction("Clock", clock["id"]) as (connection, _):
            with self.assertRaisesRegex(ProjectError, "project and revision"):
                select_design_input(connection, clock["id"], 1, recovered["id"])
