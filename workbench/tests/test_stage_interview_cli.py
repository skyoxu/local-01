"""Explicit stage CLI continuity through the service boundary (AD-8, ADR-0035)."""

import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from workbench import interview_cli, interviews
from workbench.execution import ExecutionStore
from workbench.execution_cli import run_execution_command
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.paths import ProjectError
from workbench.tests.gds_publication_fixture import publish_brief
from workbench.tests.resume_edge import ROOT, service


class StageCommands(unittest.TestCase):
    def test_web_stage_read_and_resume_by_original_id(self):
        parser = argparse.ArgumentParser()
        interview_cli.add_command(parser.add_subparsers(dest="command"))
        path = Path(self.enterContext(TemporaryDirectory(dir=ROOT / "logs", prefix="stage-cli-")))
        (path / "private").mkdir()
        calls = Counter()
        workspace = Workspace(path, uuid4().hex, path / "private" / "service.json")
        with service(workspace, calls) as server:
            api = server.instance
            project = api.request("POST", PROJECTS_ROUTE, {"name": "Harbor", "skip_research": True})["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            store = ExecutionStore(server.project_index(), "Harbor", project["id"], workspace.id,
                                   workspace.record.parent, server.execution.worker_id)
            task = publish_brief(store, 0)["task_id"]

            def web(**fields):
                return api.request("POST", interviews.ROUTE, dict(**scope, stage_task=task, **fields))

            def cli(*args):
                command = parser.parse_args([interviews.COMMAND, "Harbor", *args])
                return run_execution_command(api, command, {})

            offer = web()
            state = web(action="accept", version_id=offer["offer"]["materials"][0]["version_id"], revision=0,
                        version=0, interview_id=offer["id"], operation_id="accept")
            paused = web(action="pause", version=state["version"], revision=0, interview_id=state["id"], operation_id="pause")
            self.assertIsNone(cli("view")["interview"])
            self.assertEqual(cli("view", "--task-id", task)["interview"], web())
            self.assertEqual(cli("view", "--interview-id", state["id"])["interview"], web())
            args = ("resume", "--interview-id", state["id"], "--operation-id", "resume",
                    "--version", str(paused["version"]), "--revision", "0")
            result = cli(*args)
            self.assertEqual(result, cli(*args))
            self.assertEqual(result["id"], state["id"])
            self.assertEqual(web()["status"], "active")
            with self.assertRaisesRegex(ProjectError, "matching stage"):
                cli("pause", "--task-id", "f" * 32, "--interview-id", state["id"])
            self.assertEqual(cli("pause", "--task-id", task)["status"], "paused")
            self.assertEqual(calls["adapter_requests"], 0)
