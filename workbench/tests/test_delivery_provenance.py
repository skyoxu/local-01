"""Isolated project lineage and transfer gates. AD-6/11/12, ADR-0032/35."""

from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from workbench import delivery_frozen as frozen, delivery_package as package, handoff_reader
from workbench.paths import ProjectError
from workbench.tests.test_delivery_owner import OwnerFixture


class ProvenanceTests(OwnerFixture, unittest.TestCase):
    def test_derived_design_exports_only_verified_upstream_originals(self):
        self.check_derived()

    def test_manual_input_uses_the_exact_revised_gdd_only(self):
        self.check_derived(manual=True)

    def test_derived_from_generated_group_includes_its_three_originals_and_fixed_predecessor(self):
        self.check_derived(generated=True)

    def check_derived(self, manual=False, generated=False):
        from workbench import delivery_export
        from workbench.tests.gds_publication_fixture import publish_draft, publish_brief
        from workbench.execution import ExecutionIntent
        from workbench.gds_workflow import WorkflowRequest

        prior = self.root_id
        root_source = self.source["id"]
        store, revision = self.store, self.source["revision"]
        publish_brief(store, revision)
        expected = {prior: self.originals["gdd.md"]}
        for op in (("sibling", "other", "derived") if generated else ("other", "derived")):
            if generated and op == "derived":
                upstream = [i for i in self.catalog() if i["operation_id"] == "other"]
                self.assertEqual(len(upstream), 3)
                root_source = next(i["design_id"] for i in upstream if i["native_name"] == "gdd.md")
                expected.update({i["version_id"]: dict(materials)[i["native_name"]].encode() for i in upstream})
            if manual and op == "derived":
                from workbench import artifact_revisions, gds_sources
                parent = next(i for i in self.catalog() if i["native_name"] == "gdd.md" and i["operation_id"] == "other")
                updated = self.gdd + "\nManual predecessor"
                prior = artifact_revisions.save(store, dict(self.address, operation_id="edit-prior",
                    markdown=updated, **artifact_revisions._ref(parent)))["artifact"]["version_id"]
                root_source = gds_sources._source_id(store.project_id, "generated", prior)
                expected = {prior: updated.encode()}
            request = WorkflowRequest("gds-gdd", "draft", root_source)
            task, _ = store.register(ExecutionIntent(op, "Prepare a variant.", revision, None, request))
            task = store.transition(task, "running", session_id="fixture-" + op)
            materials = (("gdd.md", self.gdd + "\r\nVariant " + op),
                         ("epics.md", "Players must follow the route. " + op),
                         ("decision-log.md", "Show cost before confirmation. " + op))
            publish_draft(store, task, materials)
        items = self.catalog()
        root, = [i for i in items if i["operation_id"] == "derived" and i["native_name"] == "gdd.md"]
        self.assertEqual(root["source_id"], root_source)
        self.root_id = root["version_id"]
        self.source = next(i for i in self.index.open(self.store.name)["project"]["design_inputs"]
                           if i["id"] == root["design_id"])
        view = self.selected_tree()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertTrue(expected.keys().isdisjoint(m["version_id"] for m in view["files"]))
        report = self.run_review("derived-review")
        self.assertEqual(report["status"], "passed", report)
        signed = self.submit(self.body())
        body = dict(self.address, snapshot_id=signed["snapshot_id"], generation=view["generation"],
                    operation_id="derived-export", export=True)
        packet = self.terminal.download("POST", delivery_export.EXPORT, body, "application/zip")[0]
        read = handoff_reader.run(SimpleNamespace(path=BytesIO(packet), member=None))
        members = read["portfolio"]["files"]
        self.assertEqual({i["version_id"] for i in members if i["kind"] == "provenance"}, set(expected))
        unrelated = "sibling" if generated else "other"
        self.assertFalse({m["version_id"] for m in members} &
                         {i["version_id"] for i in items if i["operation_id"] == unrelated})
        with ZipFile(BytesIO(packet)) as archive:
            for version, original in expected.items():
                self.assertEqual(archive.read(read["source_members"][version]), original)
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, raw = frozen.read(db, self.store.scope, signed["snapshot_id"])
        for fault in ("source_id", "project_id", "missing", "digest"):
            with self.subTest(fault=fault), self.assertRaises(ProjectError):
                bad = deepcopy(snapshot)
                item = next(i for i in bad["files"] if i["version_id"] == self.root_id)
                if fault == "source_id":
                    item["lineage"]["sources"][0]["source_id"] = "a"*64
                elif fault == "project_id":
                    item["lineage"]["project_id"] = "unrelated"
                elif fault == "missing":
                    bad["files"] = [i for i in bad["files"] if i["version_id"] != prior]
                else:
                    origin = next(i for i in bad["files"] if i["version_id"] == prior)
                    if manual:
                        origin["lineage"]["sources"][0]["sha256"] = "0"*64
                    else:
                        origin["lineage"]["validation_sha256"] = "0"*64
                package.build(bad, raw)


class TransferFixture(OwnerFixture):
    def ux_selection(self, suffix):
        from unittest.mock import patch
        from workbench.tests import test_handoff_combination as fixture

        self.selected_tree()
        files = tuple((n, m + suffix if n == "EXPERIENCE.md" else m) for n, m in fixture.UX)
        with patch.object(fixture, "UX", files):
            group = self.save_ux()
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(2, "select", kind="ux", id=group)
        return files

    def locally_rejected(self, reason):
        state = self.run_review("local")
        self.assertEqual((state["status"], state["reason"]), ("incomplete", "local"))
        self.assertIn(reason, {item["actual"] for item in state["issues"]})
        self.assertFalse(self.get()["owner"]["can_confirm"])
        self.denied(self.body(), "delivery_preflight_required")
        self.assertEqual(self.calls, [])
        self.count()
        return state


class PrivacyTests(TransferFixture, unittest.TestCase):
    def test_absolute_path_in_gdd_stops_before_review_and_confirmation(self):
        original = self.gdd + "\nLocal note C:\\Users\\Fixture\\private.txt"
        self.source = self.edit(original)
        self.root_id = next(i["version_id"] for i in self.catalog() if i.get("design_id") == self.source["id"])
        self.selected_tree()
        self.assertNotIn("private.txt", str(self.locally_rejected("local_absolute_path")))
        with self.index.project_observation(**self.address) as (db, project, *_):
            from workbench import artifact_revisions
            items, _ = artifact_revisions.history(db, self.store.scope, project, self.root_id)
            self.assertEqual(items[self.root_id]["markdown"], original)

    def test_unquoted_private_ux_text_is_not_sent_or_signed(self):
        self.ux_selection("\n```\nfile:///C:/private.txt\n```\n")
        state = self.locally_rejected("local_absolute_path")
        self.assertTrue(any(i["native_name"] == "EXPERIENCE.md" for i in state["issues"]))

    def test_final_projection_gate_before_persisting_does_not_generate_an_archive(self):
        from unittest.mock import patch
        self.selected_tree()
        self.assertEqual(self.run_review("valid")["status"], "passed")
        body = self.body()
        with patch.object(package, "build", side_effect=AssertionError("Unexpected export")), \
             patch.object(package, "validate", side_effect=ProjectError("invalid_handoff", "Nonportable receipt.")):
            self.denied(body, "invalid_handoff")
        self.count()


class ReferenceTests(TransferFixture, unittest.TestCase):
    def test_ux_link_round_trip_and_offline_reverification(self):
        import json
        files = self.ux_selection("\nSee [palette](./DESIGN.md#visual-direction) and [use](#interaction).\n"
                                  "Reference [site](https://example.invalid/page).\n")
        self.assertEqual(self.run_review("valid-links")["status"], "passed")
        signed = self.submit(self.body())
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, raw = frozen.read(db, self.store.scope, signed["snapshot_id"])
        data = package.build(snapshot, raw)
        read = handoff_reader.run(SimpleNamespace(path=BytesIO(data), member=None))
        paths = {i["native_name"]:read["source_members"][i["version_id"]] for i in read["portfolio"]["files"]}
        source = paths["EXPERIENCE.md"]
        links = [link for link in read["relative_links"] if link["from_member"] == source]
        self.assertEqual([(link["member"], link["anchor"]) for link in links],
                         [(paths["DESIGN.md"], "visual-direction"), (source, "interaction")])
        with ZipFile(BytesIO(data)) as archive:
            for name, original in files:
                self.assertEqual(archive.read(paths[name]), original.encode())
            entries = {path:archive.read(path) for path in archive.namelist()}
        for fault in ("member", "anchor", "missing"):
            manifest = json.loads(entries["manifest.json"])
            if fault == "missing":
                manifest["relative_links"].pop()
            else:
                manifest["relative_links"][-1][fault] = "wrong"
            output = BytesIO()
            with ZipFile(output, "w") as archive:
                for path, content in entries.items():
                    archive.writestr(path, json.dumps(manifest) if path == "manifest.json" else content)
            with self.subTest(fault=fault), self.assertRaises(ProjectError) as error:
                handoff_reader.run(SimpleNamespace(path=output, member=None))
            self.assertEqual(error.exception.details["member"], "manifest.json")

    def test_ux_missing_name_and_wrong_anchor_block_before_review(self):
        self.ux_selection("\n[missing](other.md)\n[broken](DESIGN.md#absent)\n[escape](../DESIGN.md)\n")
        (self.project / "other.md").write_text("Unselected file", encoding="utf-8")
        state = self.locally_rejected("unresolved_reference")
        self.assertEqual([(i["native_name"], i["line"]) for i in state["issues"]],
                         [("EXPERIENCE.md", n) for n in (4, 5, 6)])
