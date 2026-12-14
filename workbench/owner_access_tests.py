"""Owner-window lifetime and connector selection (ADR-0035)."""

import base64
from io import BytesIO
import json
from threading import Event
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from . import owner_access as owner


class WindowTests(unittest.TestCase):
    def test_no_extension_on_reconnect_or_backward_clock(self):
        with patch.object(owner.time, "monotonic", return_value=100) as elapsed, \
                patch.object(owner.time, "time", return_value=500) as now:
            lease = owner.Lease()
            self.assertFalse(lease.active())
            lease.connected()
            self.assertEqual(lease.end, 500 + 72 * 3600)
            self.assertTrue(lease.active())
            now.return_value += 60
            lease.connected()
            self.assertEqual(lease.end, 500 + 72 * 3600)
            now.return_value = 0
            elapsed.return_value += 72 * 3600
            self.assertFalse(lease.active())

    def test_resume_never_renews_the_existing_window(self):
        with patch.object(owner.time, "monotonic", return_value=150) as elapsed, \
                patch.object(owner.time, "time", return_value=500) as now:
            lease = owner.Lease(600)
            lease.connected()
            self.assertEqual(lease.end, 600)
            self.assertEqual(lease.elapsed_end, 250)
            self.assertTrue(lease.active())
            now.return_value = 1
            elapsed.return_value = 250
            self.assertFalse(lease.active())
            now.return_value = 601
            expired = owner.Lease(600)
            expired.connected()
            self.assertFalse(expired.active())

    def test_expiry_on_resume_and_early_shutdown(self):
        lease = owner.Lease()
        lease.connected()
        with patch.object(owner.time, "time", return_value=lease.end):
            self.assertFalse(lease.active())
        panel = owner.OwnerWindow.__new__(owner.OwnerWindow)
        panel.process, panel.server, panel.lease = Mock(), Mock(), lease
        panel.gateway = Mock()
        panel.process.poll.return_value = None
        server = panel.server
        panel.stop()
        self.assertFalse(lease.active())
        panel.process.terminate.assert_called_once()
        server.close.assert_called_once()
        panel.gateway.sharing.close.assert_called_once_with()

    def test_only_the_configured_connector_can_register(self):
        identifier = str(uuid4())
        fixture = base64.b64encode(json.dumps({"t": identifier, "padding": "X" * 64}).encode()).decode()
        self.assertEqual(owner.connector_token("cloudflared.exe service install " + fixture, identifier), fixture)
        for text in ("irrelevant", fixture, "another command " + fixture):
            with self.assertRaises(ValueError):
                owner.connector_token(text, str(uuid4()))
        connected = Event()
        owner.observe(BytesIO(b"Connecting\n"), connected)
        self.assertFalse(connected.is_set())
        owner.observe(BytesIO(b"INF Registered tunnel connection connIndex=0\n"), connected)
        self.assertTrue(connected.is_set())

    def test_masked_input_checks_tunnel_and_clears_on_mismatch(self):
        panel = owner.OwnerWindow.__new__(owner.OwnerWindow)
        panel.process = panel.server = None
        panel.lease = owner.Lease()
        panel.root, panel.status, panel.secret = Mock(), Mock(), Mock()
        panel.tunnel_id = str(uuid4())
        panel.secret.get.return_value = base64.b64encode(json.dumps(
            {"t": str(uuid4()), "padding": "X" * 64}).encode()).decode()
        panel.start()
        panel.root.clipboard_get.assert_not_called()
        panel.secret.delete.assert_called_once_with(0, "end")
        self.assertIsNone(panel.process)
        self.assertNotIn(panel.secret.get.return_value, str(panel.status.set.call_args))

    def test_registration_opens_once_and_desktop_change_closes(self):
        panel = owner.OwnerWindow.__new__(owner.OwnerWindow)
        panel.process, panel.server, panel.listener = Mock(), Mock(), Mock()
        panel.root, panel.status, panel.gateway = Mock(), Mock(), Mock()
        panel.connected, panel.lease = Event(), owner.Lease()
        panel.process.poll.return_value = None
        panel.wait_until = owner.time.monotonic() + 60
        panel.tick()
        self.assertFalse(panel.lease.active())
        panel.connected.set()
        panel.tick()
        self.assertTrue(panel.lease.active())
        panel.check_at = 0
        panel.gateway.workspace.find_instance.return_value = None
        panel.tick()
        self.assertFalse(panel.lease.active())
        panel.process.terminate.assert_called_once()
