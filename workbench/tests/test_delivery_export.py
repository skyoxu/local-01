"""Story 11.4. Synthetic isolated H1 and offline inspection. AD-12, ADR-0032/35."""

from copy import deepcopy
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from workbench import delivery_frozen as frozen, delivery_package as package, handoff_reader
from workbench.paths import ProjectError
from workbench.tests.test_delivery_owner import OwnerFixture


class PackageTests(OwnerFixture, unittest.TestCase):
    gdd = OwnerFixture.gdd.replace("assets/map.png", "assets/海图.png")

    def test_flat_names_preserve_every_collision_and_protect_guides(self):
        from workbench import delivery_flat
        names = ["README.MD", "docs/readme.md", "nested/file.txt", "file.TXT", "MANIFEST.json", "mechanics.md"]
        files = {str(i): {"filename": name} for i, name in enumerate(names)}
        paths = delivery_flat.layout(files, "0")
        self.assertEqual(paths, delivery_flat.layout(dict(reversed(list(files.items()))), "0"))
        self.assertEqual(len(set(n.casefold() for n in paths.values())), len(names))
        self.assertTrue(all("/" not in n for n in paths.values()))
        self.assertTrue(set(n.casefold() for n in paths.values()).isdisjoint({"manifest.json","readme.md","mechanics.md"}))

    def test_import_name_can_also_be_an_attachment_directory(self):
        ref = "design.txt/assets/appendix.txt"
        appendix = "# Archive\r\nPlayer must confirm the cost.\r\n".encode("utf-16")
        (self.project / ref).parent.mkdir(parents=True)
        (self.project / ref).write_bytes(appendix)
        text = self.gdd.replace("assets/海图.png", ref + "#archive")
        self.source = self.edit(text)
        self.root_id = next(i["version_id"] for i in self.catalog() if i.get("design_id") == self.source["id"])
        self.selected_tree()
        self.assertEqual(self.run_review("colliding")["status"], "passed")
        receipt = self.submit(self.body())
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, raw = frozen.read(db, self.store.scope, receipt["snapshot_id"])
        data = package.build(snapshot, raw)
        self.assertEqual(data, package.build(snapshot, raw))
        result = handoff_reader.run(SimpleNamespace(path=BytesIO(data), member=None))
        link, = result["relative_links"]
        self.assertEqual((link["from_member"], link["anchor"]), (result["original_gdd"], "archive"))
        self.assertEqual(result["members"][link["member"]]["original_name"], ref)
        with ZipFile(BytesIO(data)) as archive:
            self.assertEqual(archive.read(link["member"]), appendix)
            self.assertEqual(archive.read(link["from_member"]), text.encode())

    def test_active_ux_and_narrative_require_complete_source_lineage(self):
        from workbench import project_options
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources
        from workbench.tests.test_gds_execution import SyntheticRegistry

        (self.project / "assets/海图.png").write_bytes(self.originals["assets/map.png"])
        self.ready()
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                 operation_id="enable", generation=0))
        self.change(0, "root", version_id=self.root_id)
        self.change(1, "match")
        group = self.save_ux()
        store, task = self.start("story", "gds-create-narrative", workflow_id="gds-create-narrative", prompt="Draft")
        run = store.load_workflow(task, SyntheticRegistry())
        refs = gds_evidence_sources(task, run.documents, None)
        files = [{k:ref[k] for k in ("source_id", "name", "sha256")} for ref in refs]
        result = {**gds_evidence_result(task, refs, []), "workflow_step":"SKILL.md",
                  "selected_source":{"id":self.source["id"], "files":files}}
        store.complete(task, result, (("narrative-design.md", "Player must follow the keeper's signal."),))
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(2, "select", kind="ux", id=group)
        view = self.change(3, "match")
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertEqual(self.run_review("both")["status"], "passed")
        signed = self.submit(self.body())
        with self.index.project_observation(**self.address) as (db, *_):
            snapshot, raw = frozen.read(db, self.store.scope, signed["snapshot_id"])
        data = package.build(snapshot, raw)
        actual = handoff_reader.run(SimpleNamespace(path=BytesIO(data), member=None))
        for name in ("DESIGN.md", "EXPERIENCE.md", "narrative-design.md"):
            self.assertTrue(any(item["native_name"] == name for item in actual["portfolio"]["files"]))
            for fault in ("missing", "root", "sources", "source_id"):
                def alter(record, decision):
                    item = next(f for f in record["files"] if f["native_name"] == name)
                    if fault == "missing":
                        item.pop("lineage")
                    elif fault == "root":
                        item["lineage"]["gdd_version_id"] = "a"*64
                    elif fault == "sources":
                        item["lineage"]["sources"] = []
                    else:
                        item["source_id"] = "b"*64
                with self.subTest(name=name, fault=fault), self.assertRaises(ProjectError):
                    handoff_reader.run(self.repack(data, alter))

    def signed_ux(self):
        (self.project / "assets/海图.png").write_bytes(self.originals["assets/map.png"])
        self.selected_tree()
        self.change(2, "select", kind="ux", id=self.save_ux())
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.assertEqual(self.run_review("with-ux")["status"], "passed")
        receipt = self.submit(self.body())
        with self.index.project_observation(**self.address) as (db, *_):
            return frozen.read(db, self.store.scope, receipt["snapshot_id"])

    def repack(self, data, alter):
        from workbench import handoff_package
        from workbench.save_evidence import digest
        with ZipFile(BytesIO(data)) as archive:
            contents = {p:archive.read(p) for p in archive.namelist()}
        manifest = json.loads(contents["manifest.json"])
        record = json.loads(contents["portfolio.json"])
        decision = json.loads(contents["decision.json"])
        alter(record, decision)
        for role, obj in (("portfolio", record), ("decision", decision)):
            name = role + ".json"
            contents[name] = handoff_package.json_bytes(obj)
            manifest["members"][name] = handoff_package.describe(role, "utf-8", contents[name])
        manifest.update(portable_evidence_sha256=digest(record["evidence"]), decision_sha256=digest(decision))
        contents["manifest.json"] = handoff_package.json_bytes(manifest)
        output = BytesIO()
        with ZipFile(output, "w") as archive:
            for name, value in contents.items():
                archive.writestr(name, value)
        return SimpleNamespace(path=output, member=None)

    def test_ux_evidence_bound_to_decision_even_with_recomputed_manifest(self):
        snapshot, raw = self.signed_ux()
        data = package.build(snapshot, raw)
        read = handoff_reader.run(SimpleNamespace(path=BytesIO(data), member=None))
        self.assertEqual(read["decision"]["evidence_sha256"], snapshot["receipt"]["evidence_sha256"])
        self.assertNotIn("portable_binding_sha256", snapshot["receipt"])
        for fault in ("sha256", "id", "decision", "rule"):
            with self.subTest(fault=fault):
                def alter(record, decision):
                    if fault == "decision":
                        decision["evidence_sha256"] = "f"*64
                    elif fault == "rule":
                        record["evidence"]["rule"] = "unrelated"
                    else:
                        ux = record["evidence"]["report"]["combination"]["direction"]["ux"]
                        ux["artifacts"][0][fault] = "e"*64
                        decision["portable_binding_sha256"] = package._portable_binding(decision, record["evidence"])
                with self.assertRaises(ProjectError) as error:
                    handoff_reader.run(self.repack(data, alter))
                self.assertEqual(error.exception.details["member"], "portfolio.json")

    def test_core_descriptors_identify_exact_invalid_member(self):
        data = package.build(*self.signed_ux())
        with ZipFile(BytesIO(data)) as archive:
            contents = {p:archive.read(p) for p in archive.namelist()}
        for path in ("decision.json", "portfolio.json"):
            for field, value in (("role","attachment"), ("encoding","binary"), ("extra",1), ("size_bytes",True),
                                 ("size_bytes",7), ("sha256","a"*64), ("sha256",None), ("missing",None),
                                 ("malformed",None)):
                with self.subTest(path=path, field=field):
                    manifest = json.loads(contents["manifest.json"])
                    item = manifest["members"][path]
                    if field == "missing":
                        del item["role"]
                    elif field == "malformed":
                        manifest["members"][path] = value
                    else:
                        item[field] = value
                    output = BytesIO()
                    with ZipFile(output, "w") as archive:
                        for name, content in contents.items():
                            archive.writestr(name, json.dumps(manifest) if name == "manifest.json" else content)
                    with self.assertRaises(ProjectError) as error:
                        handoff_reader.run(SimpleNamespace(path=output, member=None))
                    self.assertEqual(error.exception.details["member"], path)

    def test_relocated_archive_and_damage(self):
        snapshot, raw = self.signed_ux()
        receipt = snapshot["receipt"]
        before = deepcopy(snapshot)
        data = package.build(snapshot, raw)
        self.assertEqual(before, snapshot)
        wrong = deepcopy(snapshot)
        ux = next(f for f in wrong["files"] if f["native_name"] == "DESIGN.md")
        ux["lineage"]["sources"][0]["source_id"] = "0" * 64
        with self.assertRaisesRegex(ProjectError, "wrong GDS source identity"):
            package.build(wrong, raw)
        ux["lineage"]["project_id"] = "other"
        with self.assertRaisesRegex(ProjectError, "wrong publication project"):
            package.build(wrong, raw)
        wrong = deepcopy(snapshot)
        next(f for f in wrong["files"] if f["version_id"] == self.root_id)["lineage"]["validation_sha256"] = "0"*64
        with self.assertRaisesRegex(ProjectError, "unbound fixed source"):
            package.build(wrong, raw)
        self.assertNotIn(b"fixture-ux", data)
        self.assertNotIn(b"session_id", data)
        self.assertNotIn(receipt["seen"].encode(), data)
        path = self.root / "离线" / "历史.zip"
        path.parent.mkdir()
        path.write_bytes(data)
        args = SimpleNamespace(path=path, member=None)
        result = handoff_reader.run(args)
        self.assertEqual(result["decision"]["members"], receipt["members"])
        self.assertEqual(result["design"]["text"], self.gdd)
        link, = result["relative_links"]
        attachment = "海图.png"
        legacy = package.build(snapshot, raw, version=2)
        old = handoff_reader.run(SimpleNamespace(path=BytesIO(legacy), member=None))
        self.assertEqual(old["relative_links"][0]["member"], "originals/assets/海图.png")
        self.assertEqual(link["member"], attachment)
        with ZipFile(BytesIO(data)) as archive:
            contents = {p:archive.read(p) for p in archive.namelist()}
            self.assertEqual(archive.namelist()[-1], "manifest.json")
            for key, original in raw.items():
                self.assertEqual(contents[result["source_members"][key]], original)
        self.assertTrue(all("/" not in name and "\\" not in name for name in contents))
        for name in ("README.md", "mechanics.md", "pillars.md", "verification.md"):
            self.assertTrue(contents[name].decode().startswith("# "))
        guide = contents["README.md"].decode()
        for name in ("manifest.json", "decision.json", "portfolio.json", attachment):
            self.assertIn(name, guide)
        for fault in ("guide", "missing", "unfinished", "unknown", "version", "digest", "link", "extra"):
            with self.subTest(fault=fault):
                copy = dict(contents)
                manifest = json.loads(copy.pop("manifest.json"))
                bad = attachment
                if fault == "guide":
                    from workbench import handoff_package
                    bad = "README.md"
                    copy[bad] = b"modified"
                    manifest["members"][bad] = handoff_package.describe("guide", "utf-8", copy[bad])
                elif fault == "missing":
                    del copy[attachment]
                elif fault == "digest":
                    copy[attachment] += b"changed"
                elif fault == "version":
                    manifest["members"][attachment]["version_id"] = self.root_id
                elif fault == "extra":
                    bad = "extra.txt"
                    copy[bad] = b"extra"
                else:
                    bad = "manifest.json"
                    if fault == "unknown":
                        manifest["version"] = 99
                    if fault == "link":
                        manifest["relative_links"][0]["member"] = "other.txt"
                with ZipFile(path, "w") as archive:
                    for name, value in copy.items():
                        archive.writestr(name, value)
                    if fault != "unfinished":
                        archive.writestr("manifest.json", json.dumps(manifest))
                with self.assertRaises(ProjectError) as error:
                    handoff_reader.run(args)
                self.assertEqual(error.exception.details["member"], bad)
        self.assertEqual(package.build(snapshot, raw), data)
        self.count(1)


class ExportTests(OwnerFixture, unittest.TestCase):
    def sign(self):
        self.selected_tree()
        self.defer()
        self.assertEqual(self.run_review("review")["status"], "passed")
        self.receipt = self.submit(self.body())
        self.count(1)
        self.assertTrue(self.get()["owner"]["can_export"])
        return dict(self.address, snapshot_id=self.receipt["snapshot_id"], generation=2, operation_id="bundle", export=True)

    def download(self, body):
        from workbench import delivery_export
        return self.terminal.download("POST", delivery_export.EXPORT, body, "application/zip")[0]

    def test_cli_and_replay_after_later_draft(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        from workbench import artifact_revisions
        body = self.sign()
        with ThreadPoolExecutor(2) as workers:
            packets = list(workers.map(self.download, (body, body)))
        self.assertEqual(packets[0], packets[1])
        record, = self.get()["owner"]["exports"]
        self.assertEqual(record["root_id"], self.root_id)
        self.assertEqual(record["members_sha256"], self.receipt["members_sha256"])
        self.assertEqual(record["status"], "generated")
        with self.assertRaises(ProjectError) as error:
            self.download(dict(body, snapshot_id="f"*32))
        self.assertEqual(error.exception.code, "operation_conflict")
        self.edit("An unsigned later draft.")
        (self.project / "assets/map.png").write_bytes(b"new draft")
        path = self.root / "offline.zip"
        with patch.object(artifact_revisions, "history", side_effect=AssertionError("Read a newer draft")):
            args = ["export-delivery", self.store.name, self.receipt["snapshot_id"], "--project-id", self.store.project_id,
                    "--generation", "2", "--output", str(path), "--operation-id", "cli-export"]
            report = self.cli(*args)
            self.assertEqual(report["status"], "exported")
            self.assertEqual(self.cli(*args)["status"], "already_present")
            self.assertEqual(packets[0], path.read_bytes())
        read = self.cli("inspect-handoff", str(path))
        self.assertEqual(read["decision"]["snapshot_id"], self.receipt["snapshot_id"])
        decision, = read["portfolio"]["evidence"]["binding"]["decisions"]
        self.assertEqual((decision["owner"], decision["next_verification"]), ("UX team", "Check hallway mockup"))
        self.assertEqual({row["operation_id"] for row in self.get()["owner"]["exports"]}, {"bundle","cli-export"})
        self.assertEqual(len(self.calls), 1)

    def test_reject_stale_unknown_unauthorized_and_incomplete_without_export(self):
        from unittest.mock import patch
        from workbench import operation_access, operation_rounds
        body = self.sign()
        def denied(code, **changes):
            with self.assertRaises(ProjectError) as error:
                self.download(dict(body, **changes))
            self.assertEqual(error.exception.code, code)
        denied("unknown_confirmation", snapshot_id="f"*32)
        denied("invalid_request", export="continue")
        denied("invalid_request", creator=self.receipt["creator"])
        denied("delivery_changed", generation=1)
        denied("project_changed", project_id="other")
        from workbench import delivery_owner
        with self.assertRaises(ProjectError) as missing:
            self.instance.download("POST", delivery_owner.EXPORT, body, "application/zip")
        self.assertEqual(missing.exception.code, "owner_unverified")
        check = operation_access.before_sql_commit
        def expire():
            operation_access._decision.entrance = None
            check()
        with patch.object(operation_access, "before_sql_commit", expire):
            denied("owner_unverified")
        self.assertFalse(self.get()["owner"]["exports"])
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("DELETE FROM delivery_original WHERE version_id=?", (self.root_id,))
        denied("invalid_confirmation_snapshot")
        self.assertFalse(self.get()["owner"]["exports"])
        self.terminal.request("POST", operation_rounds.END, {"action":"end"})
        self.server.rounds.enter(self.server.rounds.epoch, "a"*64)
        self.terminal = self.instance.command(observe=True)
        denied("invalid_confirmation_snapshot")
        self.count(1)

    def test_reopen_first_of_two_signed_combinations_on_same_root(self):
        from hashlib import sha256
        from workbench import delivery_export, delivery_owner

        self.selected_tree()
        self.assertEqual(self.run_review("first")["status"], "passed")
        first = self.submit(self.body(operation="confirm-a"))
        body = dict(self.address, snapshot_id=first["snapshot_id"], generation=2, operation_id="zip-a", export=True)
        original = self.download(body)
        record, = self.get()["owner"]["exports"]
        group = self.save_ux()
        self.change(2, "select", kind="ux", id=group)
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.assertEqual(self.run_review("second")["status"], "passed")
        second = self.submit(self.body(operation="confirm-b"))
        self.assertEqual(first["root_id"], second["root_id"])
        for key in ("snapshot_id", "confirmation_id", "combination_id", "review_id", "members_sha256"):
            self.assertNotEqual(first[key], second[key])
        other = self.download(dict(body, operation_id="zip-b", generation=3, snapshot_id=second["snapshot_id"]))
        self.assertNotEqual(original, other)
        selected = self.change(3, "snapshot", snapshot_id=first["snapshot_id"])
        self.assertEqual(selected["owner"]["current"], first)
        self.assertEqual(selected["owner"]["history"], [second, first])
        self.assertNotIn("ux", selected["pins"])
        replay = self.download(dict(body, generation=selected["generation"], operation_id="reopen-a"))
        self.assertEqual(replay, original)
        read = handoff_reader.run(SimpleNamespace(path=BytesIO(replay), member=None))
        self.assertEqual(read["decision"], {k:v for k,v in first.items() if k != "seen"})
        self.assertEqual(read["portfolio"]["evidence"]["binding"]["pins"], selected["pins"])
        for route, op, expected in ((delivery_owner.RECEIPT, "confirm-a", first),
                                    (delivery_export.RECEIPT, "zip-a", record)):
            receipt = self.terminal.request("POST", route, dict(self.address, operation_id=op))
            self.assertEqual(receipt["receipt"], expected)
        latest, _, earliest = self.get()["owner"]["exports"]
        self.assertEqual(latest["operation_id"], "reopen-a")
        self.assertEqual(earliest, record)
        self.assertEqual(latest["sha256"], sha256(original).hexdigest())
        for key in ("snapshot_id", "confirmation_id", "members_sha256", "root_id", "revision"):
            self.assertEqual(latest[key], first[key])
        self.assertEqual(len(self.calls), 2)

    def test_dispute_exclusion_requires_recheck_and_survives_offline_export(self):
        from workbench.tests.test_delivery_preflight import answer

        self.selected_tree()
        self.provider = lambda work: answer(work, "conflict")
        dispute = self.run_review("dispute")
        self.assertEqual(dispute["status"], "conflict")
        issue, = [f for f in dispute["findings"] if f["finding"] == "conflict"]
        ref = issue["left"]
        reason = "The optional route is outside this design's single-player scope."
        pending = self.run_review("exclude", action="exclude", id=issue["id"], side="left",
                                  quote=ref["excerpt"], reason=reason)
        self.assertEqual((pending["status"], pending["reason"]), ("incomplete", "recheck"))
        self.denied(self.body(), "delivery_preflight_required")
        self.count()
        checked = self.run_review("manual-recheck", budget=False)
        self.assertEqual(checked["status"], "passed")
        self.assertEqual(checked["operation_id"], "manual-recheck")
        signed = self.submit(self.body(operation="confirm-reviewed"))
        self.assertEqual(signed["review_id"], checked["review_id"])
        packet = self.download(dict(self.address, operation_id="export-reviewed", generation=2,
                                    snapshot_id=signed["snapshot_id"], export=True))
        read = handoff_reader.run(SimpleNamespace(path=BytesIO(packet), member=None))
        self.assertEqual(read["decision"]["review_id"], checked["review_id"])
        recorded = read["portfolio"]["evidence"]["preflight"]
        self.assertEqual(recorded, checked)
        retained, = [f for f in recorded["findings"] if f["id"] == issue["id"]]
        self.assertEqual({k:v for k,v in retained.items() if k != "exclusion"}, issue)
        self.assertEqual(retained["exclusion"], dict(id=issue["id"], side="left", quote=ref["excerpt"],
                         reason=reason, offset=0, version_id=ref["version_id"], sha256=ref["sha256"], line=ref["line"]))
        with ZipFile(BytesIO(packet)) as archive:
            for side in ("left", "right"):
                cited = retained[side]
                original = archive.read(read["source_members"][cited["version_id"]]).decode("utf-8-sig")
                self.assertEqual(original.splitlines()[cited["line"] - 1].strip(), cited["excerpt"])
        self.assertEqual(len(self.calls), 1)
