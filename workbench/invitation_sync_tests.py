"""Offline policy fixtures, including partial failures (ADR-0035)."""

from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from uuid import uuid4

from .invitation_sync import Cloud, SyncError
from .invitations import Registry


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(TemporaryDirectory())
        self.owner = "owner@example.org"
        self.guest = "guest@example.net"
        self.book = Registry(self.root, dict(emails=[self.owner], team_name="sample", hostname="a.b.workers.dev",
                                            audience="a" * 64, tunnel_id=str(uuid4())))
        self.client = Cloud(dict(application=str(uuid4()), account="b" * 32, policy=str(uuid4())), "t" * 40)
        self.app = dict(id=self.client.app, aud=self.book.audience, session_duration="72h",
                        policies=[dict(id=self.client.policy)])
        self.policy = dict(id=self.client.policy, name="Only here", app_count=1, decision="allow",
                           mfa_config=dict(mfa_disabled=True), session_duration="72h",
                           connection_rules={"rdp": {"allowed_clipboard_local_to_remote_formats": []}},
                           include=[dict(email=dict(email=self.owner))])
        self.sent = []
        self.client.api = self.fake

    def fake(self, path, body=None):
        if path == "apps/" + self.client.app:
            self.assertIsNone(body)
            return self.app.copy()
        self.assertEqual(path, "policies/" + self.client.policy)
        if body:
            self.sent.append(body)
            self.policy.update(body)
        return self.policy.copy()

    def test_only_intended_list_and_no_duplicate_write(self):
        self.client.sync(self.book, check_only=True)
        self.assertFalse(self.sent)
        self.book.change("add", self.guest)
        self.client.sync(self.book)
        self.client.sync(self.book)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["mfa_config"], {"mfa_disabled": True})
        self.assertEqual(self.sent[0]["session_duration"], "72h")
        self.assertEqual(self.sent[0]["connection_rules"], {"rdp": {"allowed_clipboard_local_to_remote_formats": []}})
        self.assertEqual(self.book.read()[self.guest]["state"], "active")
        self.book.change("remove", self.guest, self.book.read()[self.guest]["id"])
        self.client.sync(self.book)
        self.assertEqual(self.policy["include"], [dict(email=dict(email=self.owner))])
        self.assertFalse(self.book.read())

    def test_no_grant_after_uncertain_write_and_no_implicit_regrant(self):
        self.book.change("add", self.guest)
        before = self.policy.copy()
        self.client.api = Mock(side_effect=[self.app, before, {}, self.app, before])
        with self.assertRaises(SyncError):
            self.client.sync(self.book)
        self.assertEqual(self.book.read()[self.guest]["state"], "pending")
        self.client.api = self.fake
        self.client.sync(self.book)
        self.policy = before
        with self.assertRaises(SyncError):
            self.client.sync(self.book)
        self.assertEqual(self.book.read()[self.guest]["state"], "removing")
        self.assertEqual(len(self.sent), 1)

    def test_wrong_shared_or_broad_policy_never_written(self):
        self.book.change("add", self.guest)
        old = self.policy.copy()
        for change in (dict(app_count=2), dict(decision="bypass"), dict(include=[dict(everyone={})]),
                       dict(include=old["include"] + [dict(email=dict(email="unknown@example.org"))]),
                       dict(require=[{}]), dict(session_duration="1h"), dict(id=str(uuid4()))):
            self.policy = {**old, **change}
            with self.assertRaises(SyncError):
                self.client.sync(self.book)
        self.policy = old
        self.app["aud"] = "z" * 64
        with self.assertRaises(SyncError):
            self.client.sync(self.book)
        self.assertFalse(self.sent)

    def test_changed_connection_policy_blocks_activation(self):
        self.book.change("add", self.guest)
        changed = dict(self.policy, connection_rules={}, include=[
            dict(email=dict(email=x)) for x in [self.owner, self.guest]])
        self.client.api = Mock(side_effect=[self.app, self.policy, {}, self.app, changed])
        with self.assertRaises(SyncError):
            self.client.sync(self.book)
        self.assertEqual(self.book.read()[self.guest]["state"], "pending")
