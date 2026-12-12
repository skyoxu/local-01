from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench.gds_sources import DesignInput
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.rule_check_documents import SourceDocument, evidence
from workbench.rule_checks import read_original, run, view


class OriginalCheckEvidence(unittest.TestCase):
    def test_frozen_attachment_is_read_by_exact_project_source_and_unicode_span(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            name = "Test"
            project = root / name
            project.mkdir()
            (project / "gdd.md").write_text("# Game\n必需表：proof.md\n", encoding="utf-8")
            original = "# 附表\n| 奖励 | 数量 |\n| --- | --- |\n| 奖励 | 2 |\n"
            attachment = project / "proof.md"
            attachment.write_bytes(original.encode("utf-8"))
            index = ProjectIndex(root, "scope")
            model = index.open(name)["project"]
            source = model["design_inputs"][0]
            scope = ("scope", model["id"])
            owner = {"name": name, "project_id": scope[1], "source_id": source["id"],
                     "source_revision": source["revision"]}
            result = run(index, scope, {**owner, "base_revision": model["revision"], "operation_id": "first"})
            self.assertEqual("pass", result["layers"]["G1"]["status"])
            ref = result["layers"]["G1"]["findings"][0]["sources"][1]
            attachment.write_text("# Different\n", encoding="utf-8")
            request = {**owner, "document_id": ref["source_id"], **{
                key: ref[key] for key in ("sha256", "line", "start", "end", "excerpt")
            }}
            output = read_original(index, scope, request)
            self.assertEqual(ref, output["citation"])
            self.assertEqual("| 奖励 | 2 |", output["context"][-1]["text"])
            with self.assertRaises(ProjectError):
                read_original(index, scope, {**request, "start": request["start"] + 1})
            other = index.create("Other")["project"]["id"]
            with self.assertRaises(ProjectError):
                read_original(index, ("scope", other), {**request, "name": "Other", "project_id": other})

    def test_live_referenced_attachment_can_open_while_frozen_history_remains(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "Test"
            project.mkdir()
            (project / "gdd.md").write_text("# Game\nRequired table: proof.csv\n", encoding="utf-8")
            attachment = project / "proof.csv"
            attachment.write_bytes(b"item,prize\nharbor,2\n")
            (project / "other.csv").write_bytes(b"item,prize\ntower,9\n")
            index = ProjectIndex(root, "scope")
            chosen = index.open("Test")["project"]
            scope = ("scope", chosen["id"])
            source = chosen["design_inputs"][0]
            owner = {"name": "Test", "project_id": scope[1], "source_id": source["id"],
                     "source_revision": source["revision"]}

            def read(ref):
                return read_original(index, scope, {**owner, "document_id": ref["source_id"], **{
                    key: ref[key] for key in ("sha256", "line", "start", "end", "excerpt")
                }})

            original = run(index, scope, {**owner, "operation_id": "initial", "base_revision": 1})
            old = original["layers"]["G1"]["findings"][0]["sources"][1]
            attachment.write_bytes(b"item,prize\nharbor,3\n")
            report = view(index, scope, owner)
            self.assertEqual("stale", report["layers"]["G1"]["status"])
            current = report["layers"]["G1"]["findings"][0]["sources"][1]
            self.assertEqual("harbor,3", read(current)["citation"]["excerpt"])
            self.assertEqual("harbor,2", read(old)["citation"]["excerpt"])
            other = SourceDocument(source["id"], DesignInput("other.csv", b"item,prize\ntower,9\n",
                                                               "utf-8", "item,prize\ntower,9\n"))
            with self.assertRaises(ProjectError):
                read(evidence(other, 2))
            index.submit_intake("Test", scope[1], IntakeSubmission(
                "new", 1, IntakeContent.txt("updated.txt", b"# Game\nNew version.\n"), source["id"],
            ))
            with self.assertRaises(ProjectError):
                read(current)
            self.assertEqual("harbor,2", read(old)["citation"]["excerpt"])
