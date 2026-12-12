"""Signed synthetic invitations on an unpublished desktop (ADR-0035)."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from .invitations import Registry, GuestAccess, address
from . import shared_tests
from .invited_tests import GatewayFixture
from .invited import SESSION_JS
from .instance import PROJECTS_ROUTE


class InvitationTests(GatewayFixture, unittest.TestCase):
    def prepare(self, access):
        self.folder = self.enterContext(TemporaryDirectory())
        self.book = Registry(self.folder, self.config)
        guest_access = GuestAccess(self.config, self.book)
        guest_access.keys = access.keys
        shared_tests.SharedTests.prepare(self, guest_access)

    def test_exact_address_and_owner_protection(self):
        self.assertEqual(address(" Test+one@Example.org "), "test+one@example.org")
        for value in ["*", "*@site.org", "user@site", "a,b@site.org", "x..y@site.org",
                      "ü@site.org", "x@site.org\nbad", "a." + "a" * 64 + "@site.org", None]:
            with self.assertRaises(ValueError):
                address(value)
        for action in ("add", "remove"):
            with self.assertRaises(ValueError):
                self.book.change(action, "Owner@Example.com")

    def test_guest_revocation_without_restart_and_reinvite(self):
        email = "guest@example.org"
        owner = self.token
        self.token = self.signed(email=email.upper(), sub="guest")
        self.request("/", 403)
        self.book.change("add", email)
        self.request("/", 403)
        with self.assertRaises(ValueError):
            self.book.change("add", email.upper())
        rows = self.book.read()
        rows[email]["state"] = "active"
        self.book.write(rows)
        self.token = self.signed(email=email, sub="guest", iat=rows[email]["since"] - 1)
        self.request("/", 403)
        self.token = self.signed(email=email, sub="guest")
        self.request("/", 204, **{"X-Local01-Grant": "exact-email"})
        self.assertFalse(self.gateway.sessions)
        guest = self.browser()
        self.request(PROJECTS_ROUTE, **guest)
        self.request("/invitations", 404)
        self.request("/api/invitations", 404, {}, **guest)
        with self.assertRaises(ValueError):
            self.book.change("remove", email, "stale")
        self.book.change("remove", email, rows[email]["id"])
        self.request(PROJECTS_ROUTE, 403, **guest)
        self.request(SESSION_JS, 403)
        self.request("/", 403, **{"X-Local01-Grant": "exact-email"})
        self.book.write({})
        self.book.change("add", email)
        rows = self.book.read()
        rows[email]["state"] = "active"
        self.book.write(rows)
        self.token = self.signed(email=email, sub="guest")
        self.request(PROJECTS_ROUTE, 403, **guest)
        self.request(PROJECTS_ROUTE, **self.browser())
        self.book.path.write_text("{}", encoding="utf-8")
        self.request("/", 403)
        self.token = owner
        self.request("/")
        self.request(PROJECTS_ROUTE, 403, **guest)


    def test_worker_and_signed_guest_access_same_desktop(self):
        email = "shared@example.org"
        self.book.change("add", email)
        rows = self.book.read()
        rows[email]["state"] = "active"
        self.book.write(rows)
        token = self.signed(email=email, sub="second")
        case = dict(config=self.config, port=self.port, token=token, shared=True,
                    guest=email, other=self.signed(email="not-invited@example.org"))
        script = Path(__file__).with_name("cloudflare") / "integration.mjs"
        subprocess.run(["node", str(script)], input=json.dumps(case), text=True, timeout=35, check=True)
        self.book.change("remove", email, rows[email]["id"])
        self.request("/", 403, **{"Cf-Access-Jwt-Assertion": token, "X-Local01-Grant": "exact-email"})
        listing = json.loads(self.request(PROJECTS_ROUTE, **self.browser()))
        self.assertEqual([p["name"] for p in listing["projects"]], ["Boat"])
