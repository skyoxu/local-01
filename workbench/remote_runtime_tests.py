"""Local launchers and share expiry across restarts (ADR-0035)."""

from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import invitation_page, owner_access as owner, remote_runtime as runtime


class DesktopTests(unittest.TestCase):
    def test_root_launchers_use_one_interpreter_and_never_pass_credentials(self):
        root = Path(__file__).resolve().parents[1]
        python = root / "runtime/venv/Scripts/pythonw.exe"
        self.assertEqual(invitation_page.PYTHON, python)
        self.assertEqual(owner.CONNECTOR, root / "runtime/cloudflared/cloudflared-windows-amd64.exe")
        for filename, module in [("邀请管理.pyw", "invitation_page"), ("Cloudflare 连接器.pyw", "owner_access")]:
            with self.subTest(filename=filename), patch.object(runtime, "CONNECTOR", Path(__file__)), \
                    patch.object(runtime.subprocess, "Popen") as start:
                runpy.run_path(str(root / filename), run_name="__main__")
                start.assert_called_once_with([str(python), "-B", "-m", "workbench." + module], cwd=root)

    def test_missing_connector_does_not_start_anything(self):
        with TemporaryDirectory() as directory, patch.object(runtime, "CONNECTOR", Path(directory) / "absent"), \
                patch.object(runtime, "error") as error, patch.object(runtime.subprocess, "Popen") as start:
            runtime.launch("workbench.owner_access")
            start.assert_not_called()
            error.assert_called_once()

    def test_reopening_cannot_renew_a_live_lease(self):
        with TemporaryDirectory() as directory, patch.object(owner.time, "time", return_value=1000) as now:
            path = Path(directory) / "config" / "cloudflare-until.json"
            self.assertIsNone(owner.resume_deadline(path))
            first = owner.Lease(path=path)
            self.assertFalse(first.active())
            self.assertFalse(path.exists())
            first.connected()
            end = 1000 + 72 * 3600
            self.assertEqual(first.end, end)
            now.return_value = 1600
            self.assertEqual(owner.resume_deadline(path), end)
            self.assertEqual(owner.resume_deadline(path, end + 1), end)
            second = owner.Lease(path=path)
            second.connected()
            self.assertEqual(second.end, end)
            shorter = owner.Lease(deadline=1900, path=path)
            shorter.connected()
            self.assertEqual(owner.resume_deadline(path), 1900)
            now.return_value = 1900
            self.assertFalse(shorter.active())
            self.assertIsNone(owner.resume_deadline(path))

    def test_one_extension_survives_reconnect_without_sliding_or_changing_new_shares(self):
        with TemporaryDirectory() as directory, patch.object(owner.time, "time", return_value=1000) as now:
            path = Path(directory) / "deadline.json"
            owner.save(path, 1100)
            for original, hours in [(1099, 120), (1100, 121), (1100, True), (1100, 0)]:
                with self.assertRaises(ValueError):
                    owner.extend_deadline(path, original, hours)
            end = 1100 + 120 * 3600
            self.assertEqual(owner.extend_deadline(path, 1100, 120), end)
            with self.assertRaises(ValueError):
                owner.extend_deadline(path, 1100, 120)
            for instant in (1000, 1101, 2000):
                now.return_value = instant
                lease = owner.Lease(owner.resume_deadline(path), path)
                lease.connected()
                self.assertTrue(lease.active())
                self.assertEqual(lease.end, end)
            now.return_value = end
            self.assertFalse(lease.active())
            self.assertIsNone(owner.resume_deadline(path))
            fresh = owner.Lease(path=path)
            fresh.connected()
            self.assertEqual(fresh.end, end + 72 * 3600)

    def test_invalid_extension_fails_closed_and_explicit_cap_still_shortens(self):
        with TemporaryDirectory() as directory, patch.object(owner.time, "time", return_value=1000):
            path = Path(directory) / "deadline.json"
            for value in ({"original": 1100, "until": 1100 + 121 * 3600},
                          {"original": True, "until": 1200}, {"until": 1200}, 1000 + 73 * 3600):
                owner.save(path, value)
                with self.assertRaises(ValueError):
                    owner.resume_deadline(path)
            owner.save(path, 999)
            owner.extend_deadline(path, 999, 120)
            lease = owner.Lease(2000, path)
            lease.connected()
            self.assertEqual(owner.resume_deadline(path), 2000)

    def test_fixed_owner_window_is_exact_and_expires(self):
        with TemporaryDirectory() as directory, patch.object(owner.time, "time", return_value=1797767523) as now:
            path = Path(directory) / "deadline.json"
            end = int(owner.dt.datetime(2027, 1, 1, 23, 59, 59, tzinfo=owner.BEIJING).timestamp())
            authorized = dict(original=1797335524, until=1797767524, owner_until=end)
            for field, value in authorized.items():
                for bad in (value + 1, float(value)):
                    owner.save(path, {**authorized, field: bad})
                    with self.assertRaises(ValueError):
                        owner.resume_deadline(path)
            owner.save(path, authorized)
            with self.assertRaises(ValueError):
                owner.extend_deadline(path, 1797335524, 1)
            for instant in (1797767523, 1797767525, end - 1):
                now.return_value = instant
                lease = owner.Lease(owner.resume_deadline(path), path)
                lease.connected()
                self.assertTrue(lease.active())
                self.assertEqual(lease.end, end)
                self.assertEqual(owner.resume_deadline(path, end - 1), end - 1)
            now.return_value = end
            self.assertFalse(lease.active())
            self.assertIsNone(owner.resume_deadline(path))
            fresh = owner.Lease(path=path)
            fresh.connected()
            self.assertEqual(fresh.end, end + 72 * 3600)

    def test_bad_deadline_and_write_error_fail_closed(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "deadline.json"
            for value in ("not-json", "true", "-3", "9999999999999"):
                path.write_text(value, encoding="utf-8")
                with self.assertRaises(ValueError):
                    owner.resume_deadline(path)
            lease = owner.Lease(path=Path(directory) / "new.json")
            with patch.object(owner, "save", side_effect=OSError), self.assertRaises(OSError):
                lease.connected()
            self.assertFalse(lease.active())
