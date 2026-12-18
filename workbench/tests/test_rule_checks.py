"""Verify capture and evidence reuse within one project observation (AD-1, AD-4, INV-9)."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbench.handoff_review import project_review
from workbench.projects import ProjectIndex
from workbench import rule_check_documents, rule_checks


class RuleEvidenceObservationTests(unittest.TestCase):
    def test_refresh_recomputes_all_layers_and_only_replaces_an_obsolete_check(self):
        from workbench import save_evidence
        from contextlib import ExitStack
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Harbor").mkdir()
            (root / "Harbor/gdd.md").write_text("# Harbor\nTurn a dial.", encoding="utf-8")
            index = ProjectIndex(root, "workspace")
            project = index.open("Harbor")["project"]
            source, = project["design_inputs"]
            scope = ("workspace", project["id"])
            request = dict(name="Harbor", project_id=project["id"], source_id=source["id"],
                           source_revision=source["revision"])
            with patch.dict(save_evidence.LAYER_RULES, G3="rt-1"):
                first = rule_checks.run(index, scope, dict(request, operation_id="old", base_revision=1))
            with ExitStack() as stack:
                checks = [stack.enter_context(patch.object(rule_checks, key, wraps=getattr(rule_checks, key)))
                          for key in ("inspect_structure", "inspect_dbt", "inspect_rt", "inspect_led")]
                observed = rule_checks.view(index, scope, request)
                self.assertEqual([f.call_count for f in checks], [1]*4)
            self.assertEqual(observed["layers"]["G3"]["status"], "stale")
            self.assertEqual(observed["history"], [first])
            current = rule_checks.run(index, scope, dict(request, operation_id="renew", base_revision=1))
            for _ in range(2):
                refreshed = rule_checks.view(index, scope, request)
                self.assertEqual(refreshed["history"], [current, first])
                self.assertNotEqual(refreshed["layers"]["G3"]["status"], "stale")

    def test_comparison_and_private_originals_use_one_capture_per_attachment(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            harbor = root / "Harbor"
            harbor.mkdir()
            (harbor / "gdd.md").write_bytes(
                b"# Harbor\nThe chart [front](chart.png) and [back](chart.png) identify the route.\n"
                b"G2: not applicable - No shared values.\n"
            )
            attachment = harbor / "chart.png"
            raw = b"G2: applicable\n"
            attachment.write_bytes(raw)
            index = ProjectIndex(root, "workspace")
            model = index.open("Harbor")["project"]
            selected, = model["design_inputs"]
            scope = ("workspace", model["id"])
            request = {"name": "Harbor", "project_id": model["id"], "source_id": selected["id"],
                       "source_revision": selected["revision"]}
            stored = rule_checks.run(index, scope, {**request, "operation_id": "initial", "base_revision": 1})
            self.assertEqual(stored["layers"]["G2"]["status"], "not_applicable")
            capture = rule_check_documents._capture

            def change_after_capture(project, name, *, material_pins=None):
                material = capture(project, name, material_pins=material_pins)
                attachment.write_bytes(b"Later binary")
                return material

            with patch.object(rule_check_documents, "_capture", side_effect=change_after_capture) as captured:
                with index.project_observation("Harbor", model["id"]) as (connection, project, path, _):
                    report, originals = project_review(connection, scope, project, path, request)
                captured.assert_called_once_with(harbor, "chart.png", material_pins=None)

            self.assertEqual(originals[1].input.original, raw)
            self.assertEqual(report["documents"][1]["sha256"], sha256(raw).hexdigest())
            self.assertEqual(report["rule_evidence"]["layers"], stored["layers"])
            self.assertEqual(rule_checks.view(index, scope, request)["layers"]["G1"]["status"], "stale")
