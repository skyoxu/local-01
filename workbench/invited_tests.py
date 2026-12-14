"""Private Worker gateway integration on a temporary Local 01 service (ADR-0035)."""

import http.client
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from waitress import create_server

from workbench.browser import CONNECT_ROUTE, IDENTITY_ROUTE, TICKET_ROUTE, TICKET_STATUS_ROUTE
from workbench.instance import HEALTH_ROUTE, OPEN_ROUTE, PROJECTS_ROUTE, Workspace
from workbench.invited import Access, Gateway, PORT, SAMPLE, SAMPLE_TEXT, SESSION_JS, STATIC, isolated_gateway, main
from workbench.paths import ProjectError
from workbench.service import WorkspaceServer, STOP_ROUTE, REMOVE_PROJECT_ROUTE, _BROWSER_ROUTES


class GatewayFixture:
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.config = dict(hostname="app.test.workers.dev", team_name="test", audience="a" * 64,
                           emails=["owner@example.com"], tunnel_id=str(uuid4()))
        access = Access(self.config)
        access.keys = Mock()
        access.keys.get_signing_key.return_value = SimpleNamespace(key=self.key.public_key())
        self.access = access
        self.origin = "https://" + access.host
        self.token = self.signed()
        self.prepare(access)
        server = create_server(self.gateway, host="127.0.0.1", port=0, asyncore_loop_timeout=0.05)
        self.port = server.effective_port
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        # Close on the Waitress loop. Closing a socket during Windows select() races the listener.
        def shutdown():
            server.task_dispatcher.shutdown()
            server.trigger.pull_trigger(server.close)
            thread.join(3)
            self.assertFalse(thread.is_alive(), "Gateway listener did not stop.")

        self.addCleanup(shutdown)

    def signed(self, **overrides):
        claims = dict(iss=self.access.issuer, sub="invited", aud=[self.access.audience], type="app",
                      email="owner@example.com", exp=int(time()) + 120, iat=int(time()))
        return jwt.encode({**claims, **overrides}, self.key, algorithm="RS256", headers={"kid": "test-key"})

    def request(self, path, expected=200, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        request_headers = {
            "Host": f"127.0.0.1:{PORT}", "X-Local01-Public-Host": self.access.host,
            "Cf-Access-Jwt-Assertion": self.token, "Sec-Fetch-Site": "same-origin",
            "Origin": self.origin, "Content-Type": "application/json",
        }
        request_headers.update(headers)
        try:
            connection.request("POST" if body is not None else "GET", path,
                               json.dumps(body).encode() if body is not None else None, request_headers)
            response = connection.getresponse()
            data = response.read()
            self.assertEqual(response.status, expected, path)
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertNotIn(self.desktop.instance.token.encode(), data)
            return data
        finally:
            connection.close()

    def browser(self):
        js = self.request(SESSION_JS)
        marker = re.search(rb'"local01.session", "([^"]+)"', js)[1].decode()
        self.assertFalse(self.desktop.browser_sessions.verify(marker))
        return {"Authorization": "Local01Browser " + marker}

    def test_uninvited_invalid_expired_and_wrong_application(self):
        bad_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        invalid = jwt.encode({"sub": "invited"}, bad_key, algorithm="RS256", headers={"kid": "test-key"})
        for token in ("", invalid, self.signed(email="stranger@example.com"), self.signed(exp=1),
                      self.signed(type="org"), self.signed(iss="https://wrong.example.com"),
                      self.signed(aud=["b" * 64]), self.signed(sub=""), self.signed(nbf=int(time()) + 120)):
            self.request("/", 403, **{"Cf-Access-Jwt-Assertion": token})
        self.assertFalse(self.gateway.sessions)

    def test_only_browser_operations_are_reachable(self):
        headers = self.browser()
        issued = dict(self.gateway.sessions)
        for path in (TICKET_ROUTE, TICKET_STATUS_ROUTE, STOP_ROUTE, CONNECT_ROUTE):
            self.request(path, 404, {}, **headers)
        self.request(HEALTH_ROUTE, 404, **headers)
        self.request(IDENTITY_ROUTE, 403)
        self.request(IDENTITY_ROUTE, 403, Authorization="Bearer irrelevant")
        self.request(IDENTITY_ROUTE, 403, **headers, **{"Cf-Access-Jwt-Assertion": self.signed(sub="changed")})
        self.assertEqual(self.gateway.sessions, issued)
        self.assertIsNone(self.desktop.rounds.operator)

    def test_origin_and_host_boundaries(self):
        headers = self.browser()
        issued = dict(self.gateway.sessions)
        for change in ({"Origin": "null"}, {"Origin": "https://wrong.example.com"},
                       {"Host": "localhost"}, {"X-Local01-Public-Host": "app.other.workers.dev"},
                       {"Sec-Fetch-Site": "cross-site"}, {"Content-Type": "text/plain"}):
            self.request(PROJECTS_ROUTE, 403, {}, **headers, **change)
        self.assertEqual(self.gateway.sessions, issued)
        self.assertIsNone(self.desktop.rounds.operator)

    def test_empty_or_broad_acl_fails_at_startup(self):
        for entry in ([], ["*@example.com"], ["example.com"], ["*"]):
            with self.assertRaises(ValueError):
                Access({**self.config, "emails": entry})



class InvitedTests(GatewayFixture, unittest.TestCase):
    def prepare(self, access):
        for method in ("select", "find_instance", "publish"):
            self.enterContext(patch.object(Workspace, method, side_effect=AssertionError("Desktop discovery attempted")))
        self.gateway = self.enterContext(isolated_gateway(access))
        self.desktop = self.gateway.server

    def test_assets_and_desktop_pair_are_separate(self):
        page = self.request("/")
        self.assertIn(SESSION_JS.encode(), page)
        self.assertIn(b"/acceptance.js", page)
        self.assertNotIn(b"/workspace.js", page)
        self.assertNotIn(b"project-chat-form", page)
        for path in STATIC:
            self.assertTrue(self.request(path))
        headers = self.browser()
        identity = json.loads(self.request(IDENTITY_ROUTE, **headers))
        self.assertEqual(identity["address"], self.origin)
        self.assertEqual(identity["workspace_id"], self.desktop.workspace.id)
        self.assertNotIn(self.desktop.instance.url.encode(), self.request(IDENTITY_ROUTE, **headers))

    def test_real_http_scan_open_and_create_only_in_disposable_workspace(self):
        headers = self.browser()
        listing = json.loads(self.request(PROJECTS_ROUTE, **headers))
        self.assertEqual([item["name"] for item in listing["projects"]], [SAMPLE])
        base = dict(project_id=None, root_id=listing["root_id"])
        sample = json.loads(self.request(OPEN_ROUTE, body=dict(name=SAMPLE, **base), **headers))["project"]
        self.assertEqual([row["text"] for row in sample["sources"]], [SAMPLE_TEXT])
        created = self.request(PROJECTS_ROUTE, body=dict(name="Invited", **base), **headers)
        self.assertEqual(json.loads(created)["status"], "created")
        self.request(OPEN_ROUTE, body=dict(name="Invited", **base), **headers)
        items = json.loads(self.request(PROJECTS_ROUTE, **headers))["projects"]
        self.assertEqual({item["name"] for item in items}, {SAMPLE, "Invited"})
        self.assertTrue((self.desktop.workspace.path / "gdd-projects" / "Invited").is_dir())
        self.assertFalse(self.desktop.workspace.record.exists())
        self.request(PROJECTS_ROUTE, 403, dict(name="Research", start_research=True, **base), **headers)
        self.request(REMOVE_PROJECT_ROUTE, 404, {}, **headers)

    def test_second_participant_can_read_only_the_seed_on_original_routes(self):
        operator = self.browser()
        self.assertEqual(json.loads(self.request(IDENTITY_ROUTE, **operator))["role"], "operator")
        listing = json.loads(self.request(PROJECTS_ROUTE, **operator))
        base = dict(project_id=None, root_id=listing["root_id"])
        self.request(PROJECTS_ROUTE, body=dict(name="Empty", **base), **operator)
        self.token = self.signed(sub="second")
        observer = self.browser()
        self.assertEqual(json.loads(self.request(IDENTITY_ROUTE, **observer))["role"], "observer")
        for name, sources in ((SAMPLE, [{"text": SAMPLE_TEXT}]), ("Empty", [])):
            opened = json.loads(self.request(OPEN_ROUTE, body=dict(name=name, **base), **observer))
            self.assertEqual(opened["project"]["sources"], sources)
        self.request("/api/operation", 404, **observer)
        denied = json.loads(self.request(PROJECTS_ROUTE, 403, dict(name="Denied", **base), **observer))
        self.assertEqual(denied["error"]["code"], "observer_only")
        self.assertEqual({row["name"] for row in self.desktop.project_index().scan()}, {SAMPLE, "Empty"})

    def test_unrelated_desktop_is_never_used_even_when_running(self):
        root = Path(self.enterContext(TemporaryDirectory(prefix="canary-"))).resolve()
        other = Workspace(root, uuid4().hex, root / "canary.json")
        with WorkspaceServer(other, 0) as desktop:
            with self.assertRaises(ValueError):
                Gateway(self.access, desktop)
            thread = Thread(target=desktop.serve_forever, args=(0.02,))
            thread.start()
            try:
                desktop.instance.request("POST", PROJECTS_ROUTE, {"name": "Unrelated"})
                headers = self.browser()
                listing = json.loads(self.request(PROJECTS_ROUTE, **headers))
                self.assertNotIn("Unrelated", str(listing))
                base = dict(project_id=None, root_id=listing["root_id"])
                self.request(OPEN_ROUTE, 404, dict(name="Unrelated", **base), **headers)
                self.request(PROJECTS_ROUTE, body=dict(name="Temporary", **base), **headers)
                untouched = desktop.instance.request("GET", PROJECTS_ROUTE)["projects"]
                self.assertEqual([item["name"] for item in untouched], ["Unrelated"])
                self.assertNotEqual(self.desktop.workspace.id, other.id)
            finally:
                desktop.shutdown()
                thread.join()

    def test_entrypoint_creates_an_unpublished_instance_without_a_desktop_argument(self):
        with TemporaryDirectory(prefix="gateway-config-") as config:
            path = Path(config) / "synthetic.json"
            path.write_text(json.dumps(self.config), encoding="utf-8")
            with patch("sys.argv", ["workbench.invited", "--config", str(path)]), patch("workbench.invited.serve") as serve:
                main()
            serve.assert_called_once()
            self.assertEqual(serve.call_args.kwargs["host"], "127.0.0.1")
            self.assertEqual(serve.call_args.kwargs["port"], PORT)
            instance = serve.call_args.args[0].server
            self.assertNotEqual(instance.workspace.id, self.desktop.workspace.id)
            self.assertFalse(instance.workspace.path.exists())

    def test_fresh_workspace_every_start_and_clean_shutdown(self):
        with isolated_gateway(self.access) as other:
            path = other.server.workspace.path
            self.assertNotEqual(path, self.desktop.workspace.path)
            self.assertNotEqual(other.server.workspace.id, self.desktop.workspace.id)
            self.assertEqual(len(other.server.instance.request("GET", PROJECTS_ROUTE)["projects"]), 1)
        self.assertFalse(path.exists())

    def test_dispatch_login_h1_and_every_other_browser_operation_are_disabled(self):
        from .operation_access import delivery_actions
        headers = self.browser()
        allowed = {("GET", IDENTITY_ROUTE), ("GET", PROJECTS_ROUTE), ("POST", PROJECTS_ROUTE), ("POST", OPEN_ROUTE)}
        self.assertFalse(self.desktop.execution.adapters)
        with patch.object(self.desktop.execution, "dispatch") as dispatch, patch.object(self.desktop.execution, "login") as login:
            for method, path in sorted(_BROWSER_ROUTES - allowed):
                body = {} if method == "POST" else None
                self.request(path, 404, body, **headers)
                with self.assertRaises(ProjectError) as error:
                    self.desktop.instance.request(method, path)
                # Delivery verifies the caller before the acceptance router (ADR-0035).
                delivery = method == "POST" and path in delivery_actions()
                self.assertEqual(error.exception.code, "owner_unverified" if delivery else "acceptance_only",
                                 (method, path))
            dispatch.assert_not_called()
            self.assertFalse(login.mock_calls)

    def test_worker_to_gateway_to_temporary_desktop(self):
        script = Path(__file__).with_name("cloudflare") / "integration.mjs"
        values = dict(config=self.config, token=self.token, port=self.port,
                      other=self.signed(email="not-invited@example.org"))
        subprocess.run(["node", str(script)], input=json.dumps(values), text=True, timeout=25, check=True)

if __name__ == "__main__":
    unittest.main()
