"""Exercise the real Windows CLI and authenticated loopback service (AD-2)."""

from base64 import b64encode
import codecs
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from workbench.browser import CONNECT_ROUTE, IDENTITY_ROUTE, TICKET_ROUTE, TICKET_STATUS_ROUTE
from workbench.instance import EXECUTOR_ROUTE, Workspace
from workbench.paths import ProjectError
from workbench.intake import INTAKE_ROUTE


REPOSITORY = Path(__file__).resolve().parents[2]


class WorkspaceServiceTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(dir=REPOSITORY / "logs", prefix="local01-cli-"))
        self.root = Path(directory)
        private = self.root / "local-app-data"
        private.mkdir()
        self.environment = {**os.environ, "LOCALAPPDATA": str(private)}
        self.workspace = self.workspace_at("workbench-one")

    def workspace_at(self, name):
        workspace = self.root / name
        workspace.mkdir()
        self.addCleanup(self.stop, workspace)
        return workspace

    def cli(self, workspace, *args, expected_exit=0):
        result = subprocess.run(
            [sys.executable, "-B", str(REPOSITORY / "local01_cli.py"),
             "--workspace", str(workspace), *args],
            cwd=self.root,
            env=self.environment,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        self.assertEqual(result.returncode, expected_exit, (args, result.stderr, result.stdout))
        return json.loads(result.stdout if expected_exit == 0 else result.stderr)

    def stop(self, workspace):
        self.cli(workspace, "stop")
        deadline = monotonic() + 5
        while self.cli(workspace, "status")["status"] != "stopped":
            self.assertLess(monotonic(), deadline, "Test service failed to stop.")
            sleep(0.1)

    def test_concurrent_launch_reuses_verified_loopback_service(self):
        self.assertEqual(self.cli(self.workspace, "status"), {"status": "stopped"})
        with ThreadPoolExecutor(2) as threads:
            results = [threads.submit(self.cli, self.workspace, "list") for _ in range(2)]
            self.assertEqual([future.result() for future in results], [{"projects": []}] * 2)
        self.assertFalse((self.workspace / "gdd-projects").exists())
        status = self.cli(self.workspace, "status")
        self.assertEqual(status, self.cli(self.workspace, "status"))
        self.assertEqual(status["status"], "ready")
        port = int(status["url"].rsplit(":", 1)[1])
        with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as connection:
            connection.request("GET", "/api/projects")
            with connection.getresponse() as response:
                self.assertEqual(response.status, 401)

    def test_real_cli_can_scan_initialize_recover_and_open(self):
        project = "\u96fe\u6e2f"
        created = self.cli(self.workspace, "create", project)
        self.assertEqual(created["status"], "created")
        self.assertEqual(self.cli(self.workspace, "create", project)["status"], "exists")
        opened = self.cli(self.workspace, "open", project)
        self.assertEqual(opened["project"]["id"], created["project"]["id"])
        directory = self.workspace / "gdd-projects"
        (directory / "existing").mkdir()
        (directory / "existing" / "gdd.md").write_text("# Existing design\n", encoding="utf-8")
        (directory / "empty").mkdir()
        scanned = {row["name"]: row["status"] for row in self.cli(self.workspace, "list")["projects"]}
        self.assertEqual(scanned, {"empty": "needs_initialization", "existing": "recoverable", project: "ready"})
        self.assertFalse((directory / "empty" / ".local01.sqlite3").exists())
        self.assertEqual(self.cli(self.workspace, "open", "existing")["status"], "recovered")
        self.assertEqual(self.cli(self.workspace, "open", "empty")["status"], "needs_initialization")
        self.assertEqual(self.cli(self.workspace, "create", "empty")["status"], "initialized")
        invalid = self.cli(self.workspace, "create", "..", expected_exit=1)
        self.assertEqual(invalid["error"]["code"], "invalid_name")

    def test_executor_preference_is_project_local_and_validated(self):
        harbor = self.cli(self.workspace, "create", "Harbor")["project"]
        clock = self.cli(self.workspace, "create", "Clock")["project"]
        projects = self.workspace / "gdd-projects"
        with closing(sqlite3.connect(projects / "Harbor" / ".local01.sqlite3")) as connection, connection:
            options = json.loads(connection.execute("SELECT options FROM project").fetchone()[0])
            self.assertNotIn("executor", options)
        self.assertEqual(self.cli(self.workspace, "executor", "Harbor")["executor"], "opencode")
        self.assertEqual(self.cli(self.workspace, "executor", "Clock", "codex")["executor"], "codex")
        with patch.dict(os.environ, {"LOCALAPPDATA": self.environment["LOCALAPPDATA"]}):
            instance = Workspace.select(self.workspace).find_instance()
        self.assertIsNotNone(instance)
        for body, code in (
            ({"name": "Clock", "project_id": clock["id"], "executor": "other"}, "invalid_executor"),
            ({"name": "Harbor", "project_id": clock["id"], "executor": "codex"}, "project_changed"),
        ):
            with self.assertRaises(ProjectError) as rejected:
                instance.request("POST", EXECUTOR_ROUTE, body)
            self.assertEqual(rejected.exception.code, code)
        self.stop(self.workspace)
        self.assertEqual(self.cli(self.workspace, "open", "Harbor")["project"], harbor)
        self.assertEqual(self.cli(self.workspace, "executor", "Clock")["executor"], "codex")

    def test_cli_preserves_chat_txt_bytes_offsets_and_recovered_gdd(self):
        name = "\u96fe\u6e2f"
        directory = self.workspace / "gdd-projects" / name
        directory.mkdir(parents=True)
        gdd = directory / "gdd.md"
        existing = b"\xef\xbb\xbf# Existing GDD\r\n"
        gdd.write_bytes(existing)
        opened = self.cli(self.workspace, "open", name)["project"]
        self.assertEqual((opened["revision"], opened["sources"]), (1, []))
        self.assertEqual(opened["design_preview"], {
            "status": "ready", "text": "# Existing GDD\r\n", "encoding": "utf-8-sig",
        })

        text = " \u96fe\u6e2f \U0001f30a e\u0301 "
        chat_args = ("chat", name, text, "--operation-id", "capture-chat")
        chat = self.cli(self.workspace, *chat_args)
        self.assertEqual(chat["revision"], 2)
        self.assertEqual(chat["source"]["text"], text)
        self.assertEqual(chat["source"]["offsets"]["end"], len(text))

        txt_text = "\u6b22\u8fce\r\n\u96fe\u6e2f\U0001f30a\r\n"
        original = codecs.BOM_UTF16_LE + txt_text.encode("utf-16-le")
        path = self.root / "\u89c4\u5219.TXT"
        path.write_bytes(original)
        imported = self.cli(self.workspace, "import-txt", name, path.name)
        self.assertEqual(imported["revision"], 3)
        self.assertEqual(imported["source"]["text"], txt_text)
        self.assertEqual(imported["source"]["filename"], path.name)
        self.assertEqual(imported["source"]["encoding"], "utf-16-le")
        self.assertEqual(imported["source"]["offsets"], {
            "unit": "unicode_code_point", "start": 0, "end": 9, "line_starts": [0, 4, 9],
        })
        self.assertEqual(self.cli(self.workspace, *chat_args), chat)
        stored = self.cli(self.workspace, "open", name)["project"]
        self.assertEqual(stored["sources"], [chat["source"], imported["source"]])
        self.assertEqual(stored["design_source"], "gdd.md")
        self.assertEqual(gdd.read_bytes(), existing)
        with closing(sqlite3.connect(directory / ".local01.sqlite3")) as connection:
            rows = connection.execute("SELECT original FROM intake_source ORDER BY id").fetchall()
        self.assertEqual(rows, [(text.encode("utf-8"),), (original,)])

        gdd.unlink()
        reopened = self.cli(self.workspace, "open", name)["project"]
        self.assertEqual(reopened["design_preview"], {"status": "unavailable"})
        self.assertEqual(reopened["revision"], 3)
        self.assertEqual(reopened["sources"], stored["sources"])

    def test_cli_preserves_windows_chinese_and_large_txt_originals(self):
        self.cli(self.workspace, "create", "Harbor")
        text = "\u89c4\u5219\r\n\u6f6e\u6c50\U00020000"
        samples = (
            ("gb18030", text.encode("gb18030"), text),
            ("utf-8-sig", codecs.BOM_UTF8 + text.encode("utf-8"), text),
            ("utf-16-be", codecs.BOM_UTF16_BE + text.encode("utf-16-be"), text),
            ("utf-32-le", codecs.BOM_UTF32_LE + text.encode("utf-32-le"), text),
            ("utf-32-be", codecs.BOM_UTF32_BE + text.encode("utf-32-be"), text),
            ("utf-8", b"a" * (300 * 1024), "a" * (300 * 1024)),
        )
        for revision, (encoding, original, decoded) in enumerate(samples, 1):
            with self.subTest(encoding=encoding):
                (self.root / "sample.TXT").write_bytes(original)
                receipt = self.cli(self.workspace, "import-txt", "Harbor", "sample.TXT")
                self.assertEqual(receipt["revision"], revision)
                self.assertEqual(receipt["source"]["encoding"], encoding)
                self.assertEqual(receipt["source"]["text"], decoded)
        database = self.workspace / "gdd-projects" / "Harbor" / ".local01.sqlite3"
        with closing(sqlite3.connect(database)) as connection:
            persisted = connection.execute("SELECT original FROM intake_source ORDER BY id").fetchall()
        self.assertEqual(persisted, [(original,) for _, original, _ in samples])

    def test_invalid_intake_preserves_prior_revision_and_sources(self):
        self.cli(self.workspace, "create", "Harbor")
        self.cli(self.workspace, "chat", "Harbor", "Stored text", "--operation-id", "one")
        before = self.cli(self.workspace, "open", "Harbor")["project"]
        for filename, content, error in (
            ("notes.md", b"readable", "unsupported_format"),
            ("renamed.txt", b"\x89PNG\r\n\x1a\n", "invalid_txt"),
            ("renamed-utf8.txt", b"GIF89a\x00\x00", "invalid_txt"),
            ("bad.txt", b"\xc3\x28", "invalid_txt"),
            ("missing.txt", None, "txt_read"),
        ):
            with self.subTest(filename=filename):
                if content is not None:
                    (self.root / filename).write_bytes(content)
                result = self.cli(self.workspace, "import-txt", "Harbor", filename, expected_exit=1)
                self.assertEqual(result["error"]["code"], error)
        invalid_chat = self.cli(self.workspace, "chat", "Harbor", " \t ", expected_exit=1)
        self.assertEqual(invalid_chat["error"]["code"], "invalid_chat")
        changed = self.cli(self.workspace, "chat", "Harbor", "Changed", "--operation-id", "one", expected_exit=1)
        self.assertEqual(changed["error"]["code"], "operation_conflict")
        future = self.cli(self.workspace, "chat", "Harbor", "Future", "--base-revision", "8", expected_exit=1)
        self.assertEqual(future["error"]["code"], "invalid_revision")
        self.assertEqual(self.cli(self.workspace, "open", "Harbor")["project"], before)

    def test_concurrent_cli_keeps_both_originals_and_only_one_current_revision(self):
        self.cli(self.workspace, "create", "Harbor")
        self.cli(self.workspace, "create", "Tower")
        args = [
            ("chat", "Harbor", text, "--base-revision", "0", "--operation-id", operation)
            for text, operation in (("Harbor revision A", "shared-id"), ("Harbor revision B", "other-id"))
        ]
        with ThreadPoolExecutor(2) as threads:
            futures = [threads.submit(self.cli, self.workspace, *arguments) for arguments in args]
            receipts = {receipt["status"]: receipt for receipt in (future.result() for future in futures)}
        self.assertEqual(set(receipts), {"current", "competing"})
        current, competing = (receipts[status]["source"] for status in ("current", "competing"))
        self.assertEqual(current["revision"], 1)
        self.assertEqual(competing["revision"], 1)
        self.assertEqual(competing["compared_to"], current["id"])
        self.assertIn(f"-{current['text']}", competing["diff"])
        self.assertIn(f"+{competing['text']}", competing["diff"])
        self.assertEqual(self.cli(self.workspace, "open", "Tower")["project"]["sources"], [])
        tower = self.cli(self.workspace, "chat", "Tower", "Tower only", "--operation-id", "shared-id")
        self.assertEqual(tower["status"], "current")

        self.stop(self.workspace)
        reopened = self.cli(self.workspace, "open", "Harbor")["project"]
        self.assertEqual(reopened["revision"], 1)
        self.assertEqual(reopened["sources"], [current, competing])
        self.assertEqual(self.cli(self.workspace, "open", "Tower")["project"]["sources"], [tower["source"]])
        self.assertEqual(self.cli(self.workspace, *args[0])["source"]["operation_id"], "shared-id")

    def test_stale_submission_compares_with_accepted_successor_after_reload(self):
        self.cli(self.workspace, "create", "Harbor")
        first = self.cli(self.workspace, "chat", "Harbor", "A", "--base-revision", "0")
        head = self.cli(self.workspace, "chat", "Harbor", "C", "--base-revision", "1")
        stale = self.cli(self.workspace, "chat", "Harbor", "B", "--base-revision", "0", "--operation-id", "stale")
        self.assertEqual((first["revision"], head["revision"], stale["revision"]), (1, 2, 2))
        source = stale["source"]
        self.assertEqual(source["compared_to"], first["source"]["id"])
        self.assertEqual(source["compared_revision"], 1)
        self.assertIn("-A", source["diff"])
        self.assertIn("+B", source["diff"])
        self.assertNotIn("-C", source["diff"])

        self.stop(self.workspace)
        reloaded = self.cli(self.workspace, "open", "Harbor")["project"]
        self.assertEqual(reloaded["revision"], 2)
        self.assertEqual(reloaded["sources"], [first["source"], head["source"], source])
        self.assertEqual(self.cli(self.workspace, "chat", "Harbor", "B", "--operation-id", "stale"), stale)

    def test_cli_reports_operation_identity_when_committed_response_is_lost(self):
        self.cli(self.workspace, "create", "Harbor")
        code = """
from http.client import IncompleteRead
import json
import sys
from workbench.instance import Instance
from workbench.intake import INTAKE_ROUTE
from local01_cli import main

original = Instance.request
fault = sys.argv.pop(1)

def request(self, method, route, body=None, **kwargs):
    result = original(self, method, route, body, **kwargs)
    if route == INTAKE_ROUTE:
        raise {
            "reset": ConnectionResetError("Connection reset after commit."),
            "truncated": IncompleteRead(b"{", 12),
            "invalid-json": json.JSONDecodeError("Truncated JSON.", "{", 1),
        }[fault]
    return result

Instance.request = request
raise SystemExit(main())
"""
        for revision, fault in enumerate(("reset", "truncated", "invalid-json")):
            with self.subTest(fault=fault):
                outcome = subprocess.run(
                    [sys.executable, "-B", "-c", code, fault, "--workspace", str(self.workspace),
                     "chat", "Harbor", fault],
                    cwd=REPOSITORY, env=self.environment, capture_output=True, encoding="utf-8", timeout=15,
                )
                self.assertEqual(outcome.returncode, 1)
                report = json.loads(outcome.stderr)["error"]
                self.assertEqual(report["code"], "outcome_unknown")
                self.assertEqual(report["base_revision"], revision)
                self.assertRegex(report["operation_id"], r"^[a-f0-9]{32}$")
                receipt = self.cli(self.workspace, "chat", "Harbor", fault, "--operation-id",
                                   report["operation_id"], "--base-revision", str(report["base_revision"]))
                self.assertEqual(receipt["revision"], revision + 1)
                self.assertEqual(receipt["source"]["operation_id"], report["operation_id"])
        self.assertEqual(len(self.cli(self.workspace, "open", "Harbor")["project"]["sources"]), 3)

    def test_instance_ownership_does_not_depend_on_metadata_directory(self):
        self.cli(self.workspace, "list")
        other_private = self.root / "alternate-app-data"
        other_private.mkdir()
        code = (
            "from workbench.instance import Workspace; "
            "import sys; "
            "lock = Workspace.select(sys.argv[1]).claim(); "
            "print(lock.__enter__()); "
            "lock.__exit__(None, None, None)"
        )
        contender = subprocess.run(
            [sys.executable, "-B", "-c", code, str(self.workspace)],
            cwd=REPOSITORY,
            env={**self.environment, "LOCALAPPDATA": str(other_private)},
            capture_output=True,
            encoding="utf-8",
            timeout=5,
        )
        self.assertEqual(contender.returncode, 0, contender.stderr)
        self.assertEqual(contender.stdout.strip(), "False")

    def test_running_service_reads_updated_project_root(self):
        self.cli(self.workspace, "create", "Original")
        status = self.cli(self.workspace, "status")
        config = self.workspace / "local01.toml"
        config.write_text('projects_root = "./new-designs"\n', encoding="utf-8")

        self.assertEqual(self.cli(self.workspace, "list"), {"projects": []})
        self.assertEqual(self.cli(self.workspace, "status"), status)
        self.cli(self.workspace, "create", "New")
        self.assertTrue((self.workspace / "new-designs" / "New").is_dir())
        self.assertFalse((self.workspace / "gdd-projects" / "New").exists())
        self.assertTrue((self.workspace / "gdd-projects" / "Original").is_dir())

    def test_browser_ticket_is_single_use_and_browser_session_is_scoped(self):
        endpoint = self.cli(self.workspace, "list")
        self.assertEqual(endpoint, {"projects": []})
        previous = os.environ["LOCALAPPDATA"]
        try:
            os.environ["LOCALAPPDATA"] = self.environment["LOCALAPPDATA"]
            instance = Workspace.select(self.workspace).find_instance()
        finally:
            os.environ["LOCALAPPDATA"] = previous
        self.assertIsNotNone(instance)
        ticket = instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
        mock_form = f"ticket={ticket}"

        def request(method, path, body=None, headers=None):
            with closing(HTTPConnection("127.0.0.1", instance.port, timeout=3)) as connection:
                connection.request(method, path, body=body, headers=headers or {})
                with connection.getresponse() as response:
                    return response.status, response.read().decode("utf-8")

        form_headers = {"Content-Type": "application/x-www-form-urlencoded", "Origin": instance.url}
        self.assertEqual(request("POST", CONNECT_ROUTE, mock_form, form_headers)[0], 403)
        form_headers["Origin"] = "null"
        status, html = request("POST", CONNECT_ROUTE, mock_form, form_headers)
        self.assertEqual(status, 200)
        assignment = next(line for line in html.splitlines() if line.startswith("sessionStorage."))
        session = json.loads(assignment.split(", ", 1)[1].removesuffix(");"))
        self.assertEqual(request("POST", CONNECT_ROUTE, mock_form, form_headers)[0], 401)
        self.assertEqual(instance.request("POST", TICKET_STATUS_ROUTE, {"ticket": ticket}), {"connected": False})
        self.assertEqual(request("GET", IDENTITY_ROUTE)[0], 401)

        headers = {"Authorization": f"Local01Browser {session}"}
        status, content = request("GET", IDENTITY_ROUTE, headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(content), {
            "address": instance.url, "instance_id": instance.instance_id, "workspace_id": instance.workspace_id,
        })
        self.assertEqual(instance.request("POST", TICKET_STATUS_ROUTE, {"ticket": ticket}), {"connected": True})
        self.assertEqual(request("POST", "/api/stop", headers=headers)[0], 403)
        headers["Origin"] = "https://example.invalid"
        self.assertEqual(request("GET", IDENTITY_ROUTE, headers=headers)[0], 403)

        project = self.cli(self.workspace, "create", "Harbor")["project"]
        body = {
            "name": "Harbor", "project_id": project["id"], "kind": "txt", "operation_id": "browser",
            "base_revision": 0, "filename": "browser.TXT",
            "content_base64": b64encode(b"Browser text\r\n").decode("ascii"),
        }
        headers["Content-Type"] = "application/json"
        self.assertEqual(request("POST", INTAKE_ROUTE, json.dumps(body), headers)[0], 403)
        del headers["Origin"]
        self.assertEqual(request("POST", INTAKE_ROUTE, json.dumps(body), headers)[0], 403)
        headers["Origin"] = instance.url
        bad_path = {**body, "filename": "../browser.TXT"}
        self.assertEqual(request("POST", INTAKE_ROUTE, json.dumps(bad_path), headers)[0], 400)
        bad_content = {**body, "content_base64": "!@#"}
        self.assertEqual(request("POST", INTAKE_ROUTE, json.dumps(bad_content), headers)[0], 400)
        wrong_project = {**body, "project_id": "wrong"}
        self.assertEqual(request("POST", INTAKE_ROUTE, json.dumps(wrong_project), headers)[0], 409)
        self.assertEqual(self.cli(self.workspace, "open", "Harbor")["project"], project)
        status, contents = request("POST", INTAKE_ROUTE, json.dumps(body), headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(contents)["source"]["text"], "Browser text\r\n")

        status, contents = request("GET", "/api/projects", headers=headers)
        self.assertEqual(status, 200)
        root = json.loads(contents)["root_id"]
        selection = {"root_id": root, "name": "Harbor", "project_id": project["id"]}
        self.assertEqual(request("POST", "/api/projects/open", json.dumps(selection), headers)[0], 200)
        wrong = {**selection, "project_id": "other-project"}
        self.assertEqual(request("POST", "/api/projects/open", json.dumps(wrong), headers)[0], 409)

        folder = self.workspace / "gdd-projects" / "Harbor"
        design = folder / "preserve.txt"
        design.write_bytes(b"Keep the existing project files.")
        before = self.cli(self.workspace, "open", "Harbor")["project"]
        deletion = {"root_id": root, "name": "Harbor",
                    "directory_id": json.loads(contents)["projects"][0]["directory_id"]}
        route = "/api/projects/remove"
        self.assertEqual(request("POST", route, json.dumps(deletion), {
            "Content-Type": "application/json", "Origin": instance.url,
        })[0], 401)
        self.assertEqual(request("POST", route, json.dumps({**deletion, "root_id": "old"}), headers)[0], 409)
        self.assertEqual(request("POST", route, json.dumps({**deletion, "directory_id": "old"}), headers)[0], 409)
        self.assertEqual(json.loads(request("GET", "/api/projects", headers=headers)[1])["projects"][0]["name"],
                         "Harbor")
        for _ in range(2):
            status, receipt = request("POST", route, json.dumps(deletion), headers)
            self.assertEqual((status, json.loads(receipt)), (200, {"status": "removed"}))
        self.assertEqual(json.loads(request("GET", "/api/projects", headers=headers)[1])["projects"], [])
        self.assertEqual(request("POST", "/api/projects/open", json.dumps(selection), headers)[0], 404)
        self.assertEqual(request("POST", "/api/projects", json.dumps({**selection, "project_id": None}), headers)[0],
                         404)
        self.assertEqual(self.cli(self.workspace, "open", "Harbor")["project"], before)
        self.assertEqual(design.read_bytes(), b"Keep the existing project files.")

        (self.workspace / "local01.toml").write_text('projects_root = "./different"\n', encoding="utf-8")
        create = {"root_id": root, "name": "Harbor", "project_id": None}
        status, changed = request("POST", "/api/projects", json.dumps(create), headers)
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(changed)["error"]["code"], "root_changed")
        self.assertFalse((self.workspace / "different").exists())

    def test_relative_root_configuration_and_workspace_identity_are_independent(self):
        another = self.workspace_at("workbench-two")
        (another / "local01.toml").write_text('projects_root = "./designs"\n', encoding="utf-8")
        first = self.cli(self.workspace, "create", "Harbor")
        self.assertEqual(self.cli(another, "list"), {"projects": []})
        self.assertFalse((another / "designs").exists())
        second = self.cli(another, "create", "Harbor")
        self.assertTrue((another / "designs" / "Harbor").is_dir())
        self.assertNotEqual(first["project"]["id"], second["project"]["id"])
        self.assertNotEqual(
            self.cli(self.workspace, "status")["pid"], self.cli(another, "status")["pid"]
        )


if __name__ == "__main__":
    unittest.main()
