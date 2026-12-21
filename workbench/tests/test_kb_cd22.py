"""ADR-0053. No provider build tree or historical scratch files in these fixtures."""
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from scripts.kb_cd22 import controls22, gate, link_only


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

    def test_l1_controls_use_only_queries_and_match_the_original_receipt(self):
        with gate.offline() as root, patch.object(gate, "native", wraps=gate.native) as cli:
            first, digest = link_only.capability_pairs(root)
            self.assertEqual(first, 20)
            self.assertEqual(digest, "34fd7c64acf1fc36839de62b4d5437b6f9b59a7b4c2da7bbdb4eb2fef418823c")
            request = cli.call_args.args[1]
            self.assertEqual(set(request), set(gate.HEADER) | {"items"})
            self.assertEqual(len(request["items"]), 20)
            for q in request["items"]:
                self.assertEqual(set(q), {"command", "id", "text", "profile", "level", "limit"})

    def test_l1_wrong_answers_and_changed_labels_fail(self):
        wrong = dict(gate.HEADER, schema="local-capability.result.v2", catalog_version="2026.12.3",
                     status="batch", items=[{"matches": []}]*20)
        with patch.object(gate, "native", return_value=wrong), self.assertRaisesRegex(ValueError, "L1 controls"):
            link_only.capability_pairs(None)
        (self.src/"v21/expected-l1.json").write_bytes(b"[]")
        with patch.object(gate, "native") as cli, self.assertRaisesRegex(ValueError, "control changed"):
            link_only.capability_pairs(None)
        cli.assert_not_called()

    def test_link_only_requires_both_original_releases(self):
        with patch.object(link_only, "samples", return_value=[]), patch.object(gate, "native") as cli:
            with self.assertRaises(FileNotFoundError):
                link_only.compare()
            old = self.install("v2.1")
            copyfile(self.pack/"receipt.json", old/"receipt.json")
            with self.assertRaisesRegex(ValueError, "control changed"):
                link_only.compare()
            copyfile(KB/"kb/releases/v2.1/evaluation/receipt.json", old/"receipt.json")
            (self.pack/"bundle.zip").rename(self.pack/"unused.zip")
            with self.assertRaises(FileNotFoundError):
                link_only.compare()
            copyfile(old/"bundle.zip", self.pack/"bundle.zip")
            with self.assertRaisesRegex(ValueError, "bundle"):
                link_only.compare()
            cli.assert_not_called()

    @skipUnless((gate.OUT/"frozen.json").is_file(), "Local 01 frozen CD22 sample receipts required")
    def test_historical_link_only_score_from_releases(self):
        from scripts.kb_cd22 import assess
        self.install("v2.1")
        with patch.object(gate, "OUT", assess.OUT):
            result = link_only.compare()
        self.assertEqual(gate.sha(gate.encode(result)+b"\n"),
                         "322238a51da8e95adc4c8a46f232b8b1787e8bf1baa047936a4edc4c8d650d41")
