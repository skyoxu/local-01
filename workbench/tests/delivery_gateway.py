"""Signed synthetic guest with a private test registry. ADR-0035."""

import unittest

from workbench.invitations import GuestAccess, Registry
from workbench.invited import PORT
from workbench.invited_tests import GatewayFixture
from workbench.shared import DesktopGateway


def loopback_worker(self, access, gateway):
    def worker(env, respond):
        local = f"127.0.0.1:{self.port}"
        if (env.get("HTTP_HOST") != local or env.get("HTTP_ORIGIN", "http://" + local) != "http://" + local
                or env.get("REQUEST_METHOD") == "POST" and "HTTP_ORIGIN" not in env):
            respond("403 Forbidden", [("Content-Length", "0")])
            return [b""]
        env["HTTP_HOST"] = f"127.0.0.1:{PORT}"
        env["HTTP_X_LOCAL01_PUBLIC_HOST"] = access.host
        if "HTTP_ORIGIN" in env:
            env["HTTP_ORIGIN"] = gateway.origin
        return gateway(env, respond)

    return worker


def session(self, *, for_browser=False):
    guest = "tester@example.org"
    class Session(GatewayFixture, unittest.TestCase):
        def prepare(inner, access):
            registry = Registry(self.root, inner.config)
            registry.change("add", guest)
            rows = registry.read()
            rows[guest]["state"] = "active"
            registry.write(rows)
            member = GuestAccess(inner.config, registry)
            member.keys = access.keys
            inner.desktop = self.server
            inner.gateway = DesktopGateway(member, self.server.workspace, lambda: True)
            inner.addCleanup(inner.gateway.sharing.close)
            if for_browser:
                inner.gateway = loopback_worker(inner, access, inner.gateway)
    Session.setUpClass()
    remote = Session()
    self.addCleanup(remote.doCleanups)
    remote.setUp()
    return remote, guest
