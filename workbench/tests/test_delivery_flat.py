"""AD-12, ADR-0032. Flat delivery member names and attachment references."""

from io import BytesIO
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from workbench import delivery_frozen as frozen, delivery_package as package, handoff_reader
from workbench.tests.test_delivery_owner import OwnerFixture


class FlatTests(OwnerFixture, unittest.TestCase):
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
