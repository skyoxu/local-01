"""ADR-0053. Exercise the real pinned v1 CLI and host failure boundaries."""

from hashlib import sha256
import json
import os
import subprocess
import sys
import shutil
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from workbench import kb_reader as reader, kb_reader_io as io

ROOT = Path(__file__).resolve().parents[3] / "local04"
PACK = "背包满时不入包"


class HostTests(unittest.TestCase):
    def test_opt_in_and_errors(self):
        with patch.dict(os.environ, LOCAL01_KB_ROOT=""):
            self.assertEqual(reader.v1(text=PACK)["status"], "not_configured")
        with patch.dict(os.environ, LOCAL01_KB_ROOT="relative"):
            self.assertEqual(reader.v1(text=PACK)["status"], "invalid_configuration")
        for args in [dict(text=""), dict(text=PACK, ref="x"), dict(ref="../x"), dict(text=PACK, kind="tool"),
                     dict(text="ok", snapshot=None), dict(text=PACK, snapshot="../../x")]:
            self.assertEqual(reader.v1(**args)["status"], "invalid_request")
        with patch.object(io, "root", side_effect=PermissionError):
            self.assertEqual(reader.v1(text=PACK)["status"], "permission_denied")

    def test_repo_relative_host_config(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ):
            home = Path(tmp) / "local01"
            config = home / "runtime" / "kb.local.json"
            config.parent.mkdir(parents=True)
            sibling = home.parent / "local04"
            sibling.mkdir()
            os.environ.pop("LOCAL01_KB_ROOT", None)
            with patch.object(io, "_WORKBENCH", home):
                config.write_text('{"LOCAL01_KB_ROOT":"../local04"}', encoding="utf-8")
                io.configure(sibling)
                self.assertNotIn("LOCAL01_KB_ROOT", os.environ)
                io.configure(home)
                self.assertEqual(os.environ["LOCAL01_KB_ROOT"], "../local04")
                self.assertEqual(io.root(), sibling)
                for bad in ("../other", "../../local04", "local04", "../local04/../other"):
                    with self.assertRaises(io.Failure):
                        io.root(bad)
                os.environ["LOCAL01_KB_ROOT"] = ""
                io.configure(home)
                self.assertEqual(io.safe(io.root), {"status":"not_configured"})
                del os.environ["LOCAL01_KB_ROOT"]
                for bad in ('{"LOCAL01_KB_ROOT":"../other"}', '{'):
                    config.write_text(bad, encoding="utf-8")
                    io.configure(home)
                    self.assertNotIn("LOCAL01_KB_ROOT", os.environ)

    def test_transport(self):
        with tempfile.TemporaryDirectory() as stage:
            for payload in ["b'{}{}'", "b'{\"x\":1,\"x\":2}'", "b'\\xff'", "b'1e999'", "b'['",
                            "b'a'*5000000", "b'[]'"]:
                with self.assertRaisesRegex(io.Failure, "invalid_result"):
                    io.call(stage, ["-c", "import sys; sys.stdout.buffer.write("+payload+")"], {})
            with self.assertRaisesRegex(io.Failure, "timeout"):
                io.call(stage, ["-c", "import time; time.sleep(30)"], {}, timeout=0.1)
            with patch.dict(os.environ, TEST_PRIVATE_SENTINEL="not inherited"):
                check = 'import os; print("{}"); assert "TEST_PRIVATE_SENTINEL" not in os.environ'
                self.assertEqual(io.call(stage, ["-c", check], {}), ({}, 0))


@unittest.skipUnless((ROOT / "kb/tool/local_kb.py").is_file(), "Local 04 release required")
class PinnedTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, LOCAL01_KB_ROOT=str(ROOT))
        env.start()
        self.addCleanup(env.stop)

    def test_real_archive(self):
        data = reader.v1(text=PACK, kind="capability")
        self.assertEqual(data["status"], "multiple", data)
        self.assertTrue({"inventory.reject_full@0.1.0", "inventory.destroy_excess@0.1.0"}
                        <= {c["ref"] for c in data["candidates"]})
        self.assertEqual(reader.v1(kind="capability", ref="inventory.reject_full@0.1.0")["status"], "ok")
        self.assertEqual(reader.v1(kind="capability", text="bin_bit")["status"], "hit")
        self.assertEqual(reader.v1(kind="capability", text="zxunseen477123")["status"], "zero_hit")
        candidate = reader.v1(text=PACK)["candidates"][0]
        self.assertEqual(candidate["ref"], "visual.inventory_full@0.1.0")
        for pin in [reader.SNAPSHOT, "kbs-09f57e04faaea6d1"]:
            result = reader.v1(ref=candidate["ref"], snapshot=pin)
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(result["snapshot_id"], pin)
            self.assertIn("待验证", result["entry"]["visual_status"])
            self.assertEqual(result["entry"]["provenance"]["revision"],
                             "802c8067d9a01379faa5371312368bd1616789d397addee60cfb1bae8c163171")

    def test_pinned_ref_never_falls_back(self):
        self.assertEqual(reader.v1(ref="visual.inventory_full@0.2.0")["status"], "version_missing")
        self.assertEqual(reader.v1(ref="visual.unknown@0.1.0")["status"], "id_missing")
        self.assertEqual(reader.v1(text=PACK, snapshot="kbs-0000000000000000")["status"], "snapshot_missing")
        stop = Event()
        stop.set()
        self.assertEqual(reader.v1(text=PACK, cancel=stop)["status"], "cancelled")
        with patch.object(io, "call", return_value=({"status": "zero_hit"}, 0)):
            self.assertEqual(reader.v1(text=PACK)["status"], "invalid_result")

    def test_frozen_synthetic_legacy_retired_missing_corrupt(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LOCAL01_KB_ROOT=temp):
            kb = Path(temp) / "kb"
            shutil.copytree(ROOT / "kb/fixtures/contract-l01", kb)
            for path in reader.FILES:
                (kb / path).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(ROOT / "kb" / path, kb / path)
            pin = "kbs-b40e640e8fa784fd"

            def opened(name, snapshot=pin):
                return reader.v1(kind="capability", ref="demo."+name+"@1.0.0", snapshot=snapshot)

            self.assertTrue(opened("retired")["entry"]["retired"])
            self.assertTrue(opened("absent")["missing"])
            self.assertEqual(opened("sample", "kbs-6eec9bff22674670")["status"], "ok")
            (kb / "snapshots" / pin / "catalog.json").write_bytes(b"{")
            self.assertEqual(opened("sample")["reason"], "snapshot_corrupt")
            (kb / "tool/local_kb.py").write_bytes(b"")
            self.assertEqual(opened("sample")["status"], "reader_corrupt")

    def test_consumer_replay_all_frozen_cases(self):
        kb = ROOT / "kb"
        fixtures = kb / "fixtures"
        lock = (fixtures / "contract-l01.v1.lock.json").read_bytes()
        self.assertEqual(sha256(lock).hexdigest(), "0a8003df13e089381087f655c2a57be3d9a0b146b1f8b4f8d816e223a29df093")
        for name, sha in json.loads(lock).items():
            self.assertEqual(sha256((kb / name).read_bytes()).hexdigest(), sha)
        source = fixtures / "contract-l01"
        manifest = json.loads((source / "cases.json").read_bytes())
        self.assertEqual(len(manifest["cases"]), 18)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            reader._stage(kb, folder)
            broken = folder / "broken"
            pin = broken / "snapshots" / manifest["snapshot_id"]
            pin.mkdir(parents=True)
            (pin / "catalog.json").write_bytes(b"{")
            shutil.copyfile(source / "snapshots/current.json", pin.parent / "current.json")
            for case in manifest["cases"]:
                with self.subTest(name=case["name"]):
                    root = broken if case["root"] == "corrupt" else fixtures / case["root"]
                    argv = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", reader._LAUNCH,
                            *case["args"], "--kb-root", str(root)]
                    if case.get("external_log"):
                        argv.extend(["--log", str(folder / "log.json")])
                    proc = subprocess.run(argv, input=case.get("stdin", "").encode(), cwd=temp, timeout=10,
                                          capture_output=True, env={"SystemRoot": os.environ.get("SystemRoot", "")})
                    self.assertEqual(proc.returncode, case["code"], proc.stderr)
                    self.assertFalse(proc.stderr)
                    self.assertEqual(proc.stdout, (source / case["expected"]).read_bytes())
                    if case.get("external_log"):
                        self.assertEqual((folder / "log.json").read_bytes(), proc.stdout)
