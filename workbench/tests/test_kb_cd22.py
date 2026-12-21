"""ADR-0053. No provider build tree or historical scratch files in these fixtures."""
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from scripts.kb_cd22 import controls22, gate


KB = gate.KB


@skipUnless((KB/"kb/releases/v2.2/evaluation/bundle.zip").is_file(), "Local 04 v2.2 required")
class ReleaseTests(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory()))
        self.provider = home/"local04"
        self.out = home/"local01"/"results"
        self.releases = self.provider/"kb/releases"
        self.src = self.provider/"kb/capabilities"
        self.pack = self.releases/"v2.2/evaluation"
        for name in ("pairs.json", "v21/cases.json", "v21/expected-l1.json",
                     "v21/receipts.json", "v22/receipts.json"):
            target = self.src/name
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(KB/"kb/capabilities"/name, target)
        self.install("v2.2")
        self.enterContext(patch.multiple(gate, KB=self.provider, SRC=self.src, RELEASES=self.releases,
                                         PACK=self.pack, OUT=self.out))

    def install(self, version):
        folder = self.releases/version/"evaluation"
        folder.mkdir(parents=True)
        for name in ("bundle.zip", "receipt.json"):
            copyfile(KB/"kb/releases"/version/"evaluation"/name, folder/name)
        return folder

    def tearDown(self):
        self.assertFalse((self.provider/"logs").exists())
        self.assertFalse((self.provider/"artifacts").exists())

    def test_gate_from_release_only(self):
        with gate.offline() as root:
            self.assertEqual({p.name for p in root.iterdir()}, {"view.json", "reader.py", "reader22.py"})
            result = gate.preflight(root)
        self.assertEqual((result["records"]["smoke"], result["records"]["paired"]), (14, 16))
        self.assertEqual(gate.sha(gate.encode(result)+b"\n"),
                         "fdfd03eb806e3a3d09a85af07fd90d372a38ad8e73d916d775557b38384da40e")

    def test_gate_rejects_missing_or_wrong_release_before_running(self):
        with patch.object(gate, "native") as cli:
            (self.pack/"bundle.zip").rename(self.pack/"unused.zip")
            with self.assertRaises(FileNotFoundError), gate.offline():
                self.fail()
            (self.pack/"bundle.zip").write_bytes(b"other version")
            with self.assertRaisesRegex(ValueError, "bundle"), gate.offline():
                self.fail()
            (self.pack/"receipt.json").write_bytes(b'{"mode":"author"}')
            with self.assertRaisesRegex(ValueError, "receipt"), gate.offline():
                self.fail()
            cli.assert_not_called()

    def test_changed_control_or_wrong_reply_is_not_accepted(self):
        for name, queries in controls22.probes(self.src).items():
            reply = dict(gate.HEADER, schema="local-capability.result.v2", catalog_version="2026.12.3",
                         status="batch", items=[dict(id=q["id"]) for q in queries])
            with patch.object(gate, "native", return_value=reply), self.assertRaisesRegex(ValueError, name):
                gate.checked_batch(None, queries, controls22.PROBES[name][1], name)
        (self.src/"v21/cases.json").write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "control changed"):
            controls22.probes(self.src)
