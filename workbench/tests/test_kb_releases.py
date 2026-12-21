"""ADR-0053. Historical catalog identity and mode isolation without any local logs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from scripts.kb_replay import capability, run
from workbench import kb_reader as reader, kb_reader_gdd as gdd
from workbench.tests.test_kb_reader_gdd import ALLOWED


ROOT = Path(__file__).resolve().parents[3] / "local04"


class Releases(TestCase):
    def test_wrong_mode_and_unknown_versions_cannot_select_another_package(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for version in ("v2.3", "author", "../v2.6"):
                with self.assertRaisesRegex(ValueError, "unsupported_version"):
                    capability.catalog(version, root)
            for version in capability.PINS:
                folder = root / "kb/releases" / version / "evaluation"
                folder.mkdir(parents=True)
                (folder / "receipt.json").write_bytes(b'{"mode":"author"}')
                with self.assertRaisesRegex(ValueError, "wrong_receipt"):
                    capability.catalog(version, root)
            self.assertFalse((root / "logs").exists())

    @skipUnless((ROOT / "kb/releases/manifest.json").is_file(), "Local 04 release set required")
    def test_same_view_does_not_make_receipts_interchangeable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "kb/releases/v2.6/evaluation"
            folder.mkdir(parents=True)
            other = ROOT / "kb/releases/v2.5/evaluation/receipt.json"
            (folder / "receipt.json").write_bytes(other.read_bytes())
            with self.assertRaisesRegex(ValueError, "wrong_receipt"):
                capability.catalog("v2.6", root)
            (folder / "receipt.json").write_bytes((ROOT / "kb/releases/v2.6/evaluation/receipt.json").read_bytes())
            (folder / "bundle.zip").write_bytes(b"wrong version")
            with self.assertRaisesRegex(ValueError, "wrong_package"):
                capability.catalog("v2.6", root)

    @skipUnless((ROOT / "kb/releases/manifest.json").is_file(), "Local 04 release set required")
    def test_replay_versions_and_source_isolation(self):
        result = capability.replay(ROOT)
        self.assertEqual({v: (s["definitions"], s["counterexamples"]) for v,s in result.items()},
                         {"v2.4": (545, 0), "v2.5": (564, 0), "v2.6": (564, 37)})
        run.check_package(ROOT)
        with gdd.evaluation_view(ROOT) as read:
            item = run.preflight(read)["items"][3]
        self.assertEqual(reader.gdd(ALLOWED, root=ROOT)["body"], item["body"])
