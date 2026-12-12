"""The committed desktop resources are usable with the original paired service (ADR-0031)."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from workbench import browser


class StudioAssets(TestCase):
    def test_same_origin_desktop_package(self):
        root = Path(__file__).resolve().parents[2]
        for name in ("workspace-request.js", "workspace.css"):
            handler = Mock(path="/" + name)
            browser.send_asset(handler)
            status, payload, _, policy = handler._send.call_args.args
            self.assertEqual(status, 200)
            self.assertEqual(policy, browser.PAGE_POLICY)
            source = (root / "workbench-ui" / "src" / "live" / name).read_text(encoding="utf8")
            self.assertTrue(payload.decode().replace("\r\n", "\n").startswith(source.rstrip()))
            self.assertIn(b"Generated from workbench-ui/src/live", payload)
        self.assertFalse({"/studio.js", "/studio.css"}.intersection(browser.ASSETS))
        self.assertIn("script-src 'self'", browser.PAGE_POLICY)
