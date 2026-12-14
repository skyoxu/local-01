"""Verify GDS manifest and native scope boundaries with synthetic files (AD-4, ADR-0031)."""

from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from workbench import gds_registry as registry
from workbench import opencode_native as opencode
from workbench.native import NativeOutcome
from workbench.paths import ProjectError


REPO = Path(__file__).resolve().parents[2]


class CatalogTests(unittest.TestCase):
    def test_exact_routes_and_missing_or_modified_dependency(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=REPO / "logs", prefix="gds-registry-test-")))
        package = registry.GDSRegistry(root / "pinned")
        expected = (
            ("gds-brainstorm-game", "direct"), ("gds-create-game-brief", "direct"),
            ("gds-create-narrative", "adapted"), ("gds-domain-research", "adapted"),
            ("gds-gdd", "adapted"), ("gds-prd", "direct"), ("gds-ux", "adapted"),
        )
        catalog = package.catalog()
        self.assertEqual(catalog["release"], "v0.7.2")
        self.assertEqual(tuple((item["id"], item["route"]) for item in catalog["entries"]), expected)
        self.assertTrue(all(item["diagnostic"] == "gds_package_missing" for item in catalog["entries"]))
        excluded = package.root / "gds-game-architecture"
        excluded.mkdir(parents=True)
        (excluded / "SKILL.md").write_bytes(b"# Excluded")
        for workflow_id in (excluded.name, "../gds-gdd", "GDS-GDD", None):
            with self.subTest(workflow_id=workflow_id), self.assertRaises(ProjectError) as denied:
                package.load(workflow_id)
            self.assertEqual(denied.exception.code, "gds_workflow_denied")
        workflow = package.require("gds-gdd")
        folder = package.root / workflow.id
        (folder / "steps").mkdir(parents=True)
        files = {"SKILL.md": b"# Synthetic GDS", "steps/a.md": b"# Synthetic step"}
        for name, content in files.items():
            (folder / name).write_bytes(content)
        manifest = "".join(f"{name}\t{sha256(files[name]).hexdigest()}\n" for name in sorted(files))
        fixture_workflow = replace(workflow, count=len(files), digest=sha256(manifest.encode("utf-8")).hexdigest())
        with patch.dict(registry._BY_ID, {workflow.id: fixture_workflow}):
            self.assertEqual(package.load(workflow.id)[1], files)
            present = [entry["id"] for entry in package.catalog()["entries"] if entry["available"]]
            self.assertEqual(present, [workflow.id])
            step = folder / "steps/a.md"
            step.write_bytes(b"# Modified")
            with self.assertRaises(ProjectError) as modified:
                package.load(workflow.id)
            self.assertEqual(modified.exception.code, "gds_package_invalid")
            step.unlink()
            external = root / "outside.md"
            external.write_bytes(files["steps/a.md"])
            os.link(external, step)
            with self.assertRaises(ProjectError) as linked:
                package.load(workflow.id)
            self.assertEqual(linked.exception.code, "gds_package_invalid")

    def test_opencode_requires_exact_selected_catalog_id_path_and_body(self):
        selected = Path(r"C:\fixture\selected-skills\gds-gdd\SKILL.md")
        content = "# Synthetic selected body"
        accepted = {"id": "gds-gdd", "name": "gds-gdd", "path": str(selected), "content": content}
        digest = sha256(content.encode("utf-8")).hexdigest()
        def catalog(skills, *, policy=True):
            def request(method, path):
                self.assertEqual(method, "GET")
                if path == "/api/plugin":
                    return [{"id": "opencode.config.policy"}] if policy else []
                self.assertEqual(path, "/api/skill")
                self.assertTrue(policy, "A missing policy must stop before inspecting skills.")
                return skills
            return SimpleNamespace(request=request)

        with patch.dict(opencode._GDS_BODY_DIGESTS, {"gds-gdd": digest}):
            with self.assertRaises(NativeOutcome) as missing:
                opencode._check_scope(catalog([accepted], policy=False), selected)
            self.assertEqual(missing.exception.diagnostic, "executor_scope_unverified")
            self.assertEqual(opencode._check_scope(catalog([accepted]), selected), content)
            for skills in (
                [], [accepted, accepted], [{**accepted, "id": "gds-prd"}],
                [{**accepted, "path": r"C:\host\SKILL.md"}], [{**accepted, "content": "Unexpected digest"}],
            ):
                with self.subTest(skills=skills), self.assertRaises(NativeOutcome) as rejected:
                    opencode._check_scope(catalog(skills), selected)
                self.assertEqual(rejected.exception.diagnostic, "executor_scope_unverified")
