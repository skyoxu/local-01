"""Verify owner access against a temporary desktop, never the live workspace (ADR-0035)."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from uuid import uuid4

from .browser import ASSETS
from .instance import PROJECTS_ROUTE, Workspace
from . import invited_tests
from .service import WorkspaceServer, REMOVE_PROJECT_ROUTE, _BROWSER_ROUTES
from .shared import DesktopGateway, LOCAL_LOGIN


class SharedTests(invited_tests.GatewayFixture, unittest.TestCase):
    def prepare(self, access):
        root = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "logs", prefix="shared-"))).resolve()
        self.workspace = Workspace(root, uuid4().hex, root / "record.json")
        self.desktop = self.enterContext(WorkspaceServer(self.workspace, 0))
        self.desktop.execution.adapters.clear()
        self.workspace.publish(self.desktop.instance)
        thread = Thread(target=self.desktop.serve_forever, args=(0.02,))
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.desktop.shutdown)
        self.live = True
        self.gateway = DesktopGateway(access, self.workspace, lambda: self.live)

    def test_secondary_host_requires_exact_primary_origin_and_distinct_browser_session(self):
        from .invited import GDD_HOST, WORKER_HOST, SESSION_JS, IDENTITY_ROUTE
        from re import search
        alias = {"X-Local01-Public-Host": GDD_HOST, "Origin": "https://" + GDD_HOST}
        self.request("/", 403, **alias)
        self.access.host = WORKER_HOST
        self.origin = self.gateway.origin = "https://" + WORKER_HOST
        self.request("/", 403, **{"X-Local01-Public-Host": GDD_HOST})
        self.request("/", 403, **{**alias, "X-Local01-Public-Host": GDD_HOST + ".example.org"})
        self.request("/", 403, **{**alias, "Cf-Access-Jwt-Assertion": self.signed(aud=["b" * 64])})
        primary = self.browser()
        self.request(IDENTITY_ROUTE, 403, **primary, **alias)
        marker = search(rb'"local01.session", "([^"]+)"', self.request(SESSION_JS, **alias))[1].decode()
        auth = {"Authorization": "Local01Browser " + marker}
        self.request(IDENTITY_ROUTE, 403, **auth)
        identity = json.loads(self.request(IDENTITY_ROUTE, **auth, **alias))
        self.assertEqual(identity["address"], alias["Origin"])
        self.assertEqual(json.loads(self.request(IDENTITY_ROUTE, **primary))["address"], self.origin)
        self.request(PROJECTS_ROUTE, 403, {"name": "Wrong"}, **auth, **{"X-Local01-Public-Host": GDD_HOST})

    def test_full_page_browser_scope_and_same_desktop(self):
        page = self.request("/")
        self.assertIn(b"/local01-access.js", page)
        self.assertIn(b"project-chat-form", page)
        self.assertIn(b"project-start-research", page)
        self.assertIn(b"project-skip-research", page)
        self.assertNotIn(b"acceptance.js", page)
        for asset in ASSETS:
            self.assertTrue(self.request(asset))
        self.assertEqual(self.gateway.routes, _BROWSER_ROUTES - LOCAL_LOGIN)
        headers = self.browser()
        for method, path in LOCAL_LOGIN:
            self.request(path, 404, {}, **headers)
        listing = json.loads(self.request(PROJECTS_ROUTE, **headers))
        base = dict(root_id=listing["root_id"], project_id=None)
        self.request(PROJECTS_ROUTE, body=dict(name="Invited", skip_research=True, **base), **headers)
        item = json.loads(self.request(PROJECTS_ROUTE, **headers))["projects"][0]
        self.assertEqual(item["name"], "Invited")
        self.request(REMOVE_PROJECT_ROUTE, body=dict(name="Invited", directory_id=item["directory_id"],
                                                     root_id=base["root_id"]), **headers)
        self.assertEqual(json.loads(self.request(PROJECTS_ROUTE, **headers))["projects"], [])
        self.assertTrue((self.workspace.path / "gdd-projects" / "Invited").is_dir())

    def test_permitted_text_uses_opaque_task_identity_and_existing_history(self):
        from time import monotonic, sleep
        from .project_chat import SEND_ROUTE, HISTORY_ROUTE

        def adapter(work, _directory):
            work.transition("session_ready", session_id="synthetic-session")
            work.before_send(running=True)
            return {"text": "Synthetic puzzle response."}

        self.desktop.execution.adapters["opencode"] = adapter
        headers = self.browser()
        root_id = json.loads(self.request(PROJECTS_ROUTE, **headers))["root_id"]
        created = json.loads(self.request(PROJECTS_ROUTE, body=dict(
            name="Puzzle", root_id=root_id, project_id=None), **headers))
        scope = dict(name="Puzzle", project_id=created["project"]["id"])
        body = dict(**scope, operation_id="permitted", base_revision=0, thread_id=None,
                    main=True, text="Design a puzzle about a lighthouse.")
        submitted = json.loads(self.request(SEND_ROUTE, body=body, **headers))["turn"]
        task = submitted["task"]
        self.assertEqual(task["directory"], "task:" + task["task_id"])
        until = monotonic() + 5
        while monotonic() < until:
            saved = json.loads(self.request(HISTORY_ROUTE, body=scope, **headers))["turns"][0]
            if saved["task"]["status"] == "completed":
                self.assertEqual(saved["reply"], "Synthetic puzzle response.")
                self.assertEqual(saved["task"]["directory"], task["directory"])
                return
            sleep(0.03)
        self.fail("The synthetic permitted turn did not finish.")

    def test_retired_material_actions_never_fetch_or_write(self):
        from unittest.mock import patch
        headers = self.browser()
        root_id = json.loads(self.request(PROJECTS_ROUTE, **headers))["root_id"]
        created = json.loads(self.request(PROJECTS_ROUTE, body=dict(
            name="Sources", root_id=root_id, project_id=None), **headers))
        scope = dict(name="Sources", project_id=created["project"]["id"])
        folder = self.workspace.path / "gdd-projects" / "Sources" / "downloads"
        self.assertNotIn(b"material-dialog", self.request("/"))
        with patch("workbench.material_fetch.fetch") as fetch:
            for action in ("read", "save", "replace"):
                body = dict(**scope, action=action, url="https://example.org/notes.md")
                self.request("/api/projects/materials", 404, body, **headers)
            fetch.assert_not_called()
        self.assertFalse(folder.exists())

    def test_remote_policy_precedes_registration_and_adapter(self):
        from base64 import b64encode
        from unittest.mock import Mock
        from .project_chat import SEND_ROUTE, HISTORY_ROUTE
        from .execution import RUN_ROUTE, RESUME_ROUTE
        from .intake import INTAKE_ROUTE
        adapter = Mock()
        self.desktop.execution.adapters.update(opencode=adapter, codex=adapter)
        headers = self.browser()
        root_id = json.loads(self.request(PROJECTS_ROUTE, **headers))["root_id"]
        created = json.loads(self.request(PROJECTS_ROUTE, body=dict(
            name="Safety", root_id=root_id, project_id=None), **headers))
        scope = dict(name="Safety", project_id=created["project"]["id"])
        common = dict(**scope, operation_id="blocked", base_revision=0)
        for path, fields in (
            (SEND_ROUTE, dict(text="download this file.exe", thread_id=None, main=True)),
            (SEND_ROUTE, dict(text="GitHub", thread_id=None, child_task_id="b" * 32)),
            (SEND_ROUTE, dict(text="summary", thread_id=None, attachment=dict(
                filename="note.txt", content_base64=b64encode(b"download this file.zip").decode()))),
            (SEND_ROUTE, dict(text="https://example.org/file", kind="research", thread_id=None)),
            (RUN_ROUTE, dict(prompt="delete files")),
            (RESUME_ROUTE, dict(prompt="download a file.bat")),
            (INTAKE_ROUTE, dict(kind="chat", text="git push")),
        ):
            reply = self.request(path, 403, {**common, **fields}, **headers)
            self.assertEqual(json.loads(reply)["error"]["code"], "restricted_request")
        self.assertEqual(json.loads(self.request(HISTORY_ROUTE, body=scope, **headers))["turns"], [])
        adapter.assert_not_called()

    def test_expiry_and_identity_change_stop_access_even_with_existing_marker(self):
        headers = self.browser()
        self.request(PROJECTS_ROUTE, **headers)
        self.live = False
        self.request(PROJECTS_ROUTE, 503, **headers)
        self.request("/", 503)
        self.live = True
        self.workspace.record.unlink()
        self.request(PROJECTS_ROUTE, 503, **headers)
        with self.assertRaises(ValueError):
            DesktopGateway(self.access, self.workspace, lambda: True)

    def test_worker_creates_research_project_on_paired_desktop(self):
        script = Path(__file__).with_name("cloudflare") / "integration.mjs"
        values = dict(config=self.config, token=self.token, port=self.port, shared=True,
                      other=self.signed(email="not-invited@example.org"))
        subprocess.run(["node", str(script)], input=json.dumps(values), text=True, timeout=35, check=True)
        project = self.desktop.project_index().open("Boat")["project"]
        self.assertEqual(project["option_state"]["choices"]["research"]["choice"], "enabled")


if __name__ == "__main__":
    unittest.main()
