"""Paired invitation page integration (ADR-0035)."""

import unittest
from ctypes import wintypes as w
from io import BytesIO
import json
from unittest.mock import Mock
from uuid import uuid4

from . import invitation_sync_tests as fixtures
from ._private_state import _function
from .invitation_credentials import recall, remember
from .invitation_page import Console, CONNECT_ROUTE
from .invitation_sync import SyncError


class PageTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.PolicyTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.page = Console(self.fixture.book, lambda book: self.fixture.client)
        self.page.host = "127.0.0.1:18001"

    def request(self, action=None, path="/manage", status=200, **changes):
        data = json.dumps(action).encode() if path != CONNECT_ROUTE else ("ticket=" + self.page.ticket).encode()
        env = dict(REQUEST_METHOD="POST", HTTP_HOST=self.page.host, REMOTE_ADDR="127.0.0.1",
                   HTTP_ORIGIN="null" if path == CONNECT_ROUTE else "http://" + self.page.host,
                   HTTP_SEC_FETCH_SITE="same-origin", HTTP_X_INVITE_SESSION=self.page.session,
                   PATH_INFO=path, CONTENT_TYPE="application/json")
        env["wsgi.input"] = BytesIO(data)
        reply = Mock()
        result = self.page({**env, **changes}, reply)[0]
        self.assertTrue(reply.call_args.args[0].startswith(str(status)))
        self.assertIn("no-store", dict(reply.call_args.args[1])["Cache-Control"])
        return json.loads(result) if path == "/manage" and status == 200 else result

    def test_local_only_and_one_use(self):
        self.request(status=403)
        self.request(path=CONNECT_ROUTE, HTTP_ORIGIN="https://remote.invalid", status=403)
        self.request(path=CONNECT_ROUTE)
        self.request(path=CONNECT_ROUTE, status=403)
        self.assertNotIn(self.page.session.encode(), self.request(path="/", REQUEST_METHOD="GET"))
        for change in (dict(REMOTE_ADDR="192.0.2.2"), dict(HTTP_HOST="localhost:18001"),
                       dict(HTTP_X_INVITE_SESSION=""), dict(HTTP_SEC_FETCH_SITE="cross-site"),
                       dict(HTTP_ORIGIN="null"), dict(HTTP_CF_ACCESS_JWT_ASSERTION="remote"),
                       dict(HTTP_ORIGIN="https://other.invalid"), dict(REQUEST_METHOD="GET")):
            self.request(dict(action="list"), status=403, **change)
        self.page.until = 0
        self.request(status=403)

    def test_page_roundtrip(self):
        self.request(path=CONNECT_ROUTE)
        email = self.fixture.guest
        data = self.request(dict(action="add", email=email))
        self.assertEqual(data["note"], "synced")
        self.assertEqual(data["guests"][email]["state"], "active")
        self.assertEqual(self.request(dict(action="add", email=email))["note"], "invalid")
        self.assertEqual(self.request(dict(action="remove", email=data["owner"]))["note"], "invalid")
        self.page.provider = Mock(side_effect=SyncError("credential"))
        out = self.request(dict(action="remove", email=email, id=data["guests"][email]["id"]))
        self.assertFalse(out["ready"])
        self.assertEqual(out["guests"][email]["state"], "removing")
        self.page.provider = lambda book: self.fixture.client
        self.assertFalse(self.request(dict(action="sync"))["guests"])

    def test_disposable_windows_credential(self):
        key = "Local01/Test/" + uuid4().hex
        value = uuid4().hex
        remember(key, value)
        try:
            self.assertEqual(recall(key), value)
        finally:
            self.assertTrue(_function("advapi32", "CredDeleteW", w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD)(key, 1, 0))
        with self.assertRaises(SyncError):
            recall(key)
