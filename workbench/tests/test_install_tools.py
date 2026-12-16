"""Desktop installer tests using disposable tools only (ADR-0031, ADR-0034, ADR-0035)."""

import hashlib
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from workbench import install_tools as tools
from workbench.paths import ProjectError


def ignore(*_):
    pass


class InstallerTests(unittest.TestCase):
    def setUp(self):
        parent = tools.ROOT / "logs"
        parent.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=parent)))
        self.base = self.root / tools.BASE
        self.offline = self.root / tools.NAME
        self.exe = self.base / tools.NATIVE / "opencode.exe"

    def test_download_pinned_release_only(self):
        class Response(BytesIO):
            status = 200
            headers = {"Content-Length": "4"}

            def geturl(self):
                return "https://release-assets.githubusercontent.com/example"

        with patch.object(tools, "SIZE", 4), patch.object(tools, "build_opener") as build:
            build.return_value.open.return_value = Response(b"data")
            tools.download(self.offline, ignore)
            self.assertEqual(build.return_value.open.call_args.args[0].full_url, tools.RELEASE)
            self.assertEqual(self.offline.read_bytes(), b"data")
            build.return_value.open.return_value = Response(b"extra")
            with self.assertRaises(tools.SetupError):
                tools.download(self.root / "incomplete", ignore)
        for target in ("http://github.com/repo", "https://github.com.example.org", "https://other.invalid"):
            with self.assertRaises(tools.SetupError):
                tools.trusted(target)

    def test_interrupted_body_resumes_or_restarts_without_mixing_bytes(self):
        def reply(body, status, headers):
            stream = BytesIO(body)
            stream.status, stream.headers, stream.geturl = status, headers, lambda: tools.RELEASE
            return stream
        for status, body, headers in ((206, b"cd", {"Content-Range": "bytes 2-3/4"}), (200, b"abcd", {})):
            with self.subTest(status=status), patch.object(tools, "SIZE", 4), \
                 patch.object(tools, "build_opener") as build, patch.object(tools, "sleep"):
                open_url = build.return_value.open
                open_url.side_effect = [reply(b"ab", 200, {}), reply(body, status, headers)]
                target = self.root / str(status)
                tools.download(target, ignore)
                self.assertEqual(target.read_bytes(), b"abcd")
                self.assertEqual(open_url.call_args.args[0].get_header("Range"), "bytes=2-")

    def test_incorrect_range_is_rejected(self):
        stream = BytesIO(b"wrong")
        stream.status = 206
        stream.headers = {"Content-Range": "bytes 7-11/12"}
        stream.geturl = lambda: tools.RELEASE
        with patch.object(tools, "build_opener") as build, self.assertRaises(tools.SetupError):
            build.return_value.open.return_value = stream
            tools.download(self.offline, ignore)

    def test_interrupted_download_leaves_no_components_or_partial_archive(self):
        def interrupt(dest, _):
            dest.write_bytes(b"partial")
            raise OSError
        with patch.object(tools, "ROOT", self.root), patch.object(tools, "download", interrupt):
            with self.assertRaises(tools.SetupError):
                tools.install(ignore)
        self.assertEqual(list(self.base.iterdir()), [])

    def test_offline_mismatch_never_unpack_or_launch(self):
        self.offline.write_bytes(b"wrong")
        with patch.object(tools, "SIZE", 5), patch.object(tools, "download", side_effect=AssertionError):
            with self.assertRaisesRegex(tools.SetupError, "校验失败"):
                tools.prepare(self.root, ignore)
        self.assertEqual(self.offline.read_bytes(), b"wrong")
        self.assertEqual(list(self.base.iterdir()), [])

    def test_preexisting_unverified_files_are_not_replaced(self):
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"preserve")
        with patch.object(tools, "download", side_effect=AssertionError), self.assertRaises(tools.SetupError):
            tools.prepare(self.root, ignore)
        self.assertEqual(self.exe.read_bytes(), b"preserve")
        self.assertFalse((self.base / tools.GDS).exists())

    def test_member_scope(self):
        prefix = tools.BASE.as_posix() + "/"
        for path in ("unexpected.txt", "../outside", prefix + tools.GDS + "/unknown/file",
                     prefix + tools.NATIVE + "/other.exe", prefix + tools.GDS + "/gds-ux/../out"):
            with self.assertRaises((ProjectError, tools.SetupError)):
                tools.member(ZipInfo(path))

    def test_transient_windows_lock_retries_without_overwriting(self):
        with patch.object(Path, "rename", side_effect=[PermissionError(), None]) as move, \
             patch.object(tools, "sleep") as pause:
            tools.place(self.root, self.base, tools.NATIVE, ignore)
            self.assertEqual(move.call_count, 2)
            pause.assert_called_once_with(1)

    @unittest.skipUnless(tools.PACKAGE_ROOT.is_dir(), "Component integration requires local GDS")
    def test_validated_components_and_repeat_launch(self):
        # Build a small fixture with the installed, manifest-verified GDS files and a synthetic binary.
        payload = b"synthetic test tool"
        registry = tools.GDSRegistry()
        with ZipFile(self.offline, "w") as archive:
            for key, _ in registry.routes():
                _, files = registry.load(key)
                for name, data in files.items():
                    archive.writestr((tools.BASE / tools.GDS / key / name).as_posix(), data)
            for name in (tools.GDS, tools.NATIVE):
                archive.writestr((tools.BASE / name / "LICENSE").as_posix(), "test")
            archive.writestr((tools.BASE / tools.NATIVE / "opencode.exe").as_posix(), payload)
        with patch.object(tools, "SIZE", self.offline.stat().st_size), \
             patch.object(tools, "DIGEST", hashlib.sha256(self.offline.read_bytes()).hexdigest()), \
             patch.object(tools, "_SHARED_AUTH_SHA256", hashlib.sha256(payload).hexdigest()), \
             patch.object(tools, "download", side_effect=AssertionError):
            tools.prepare(self.root, ignore)
            self.assertEqual(self.exe.read_bytes(), payload)
            with patch.object(tools, "unpack", side_effect=AssertionError):
                tools.prepare(self.root, ignore)
