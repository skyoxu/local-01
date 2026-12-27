"""ADR-0055: pass explicit thread identity from the CLI to the live HTTP service."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import unittest
from workbench import execution_cli
from workbench.instance import Workspace
from workbench.paths import ProjectError
from workbench.tests.working_versions_edge import prepare
from workbench.tests.studio_workflow_edge import ROOT, service, until
from workbench import project_chat


class EditionCLI(unittest.TestCase):
    def test_review_commands_follow_exact_thread(self):
        parser = argparse.ArgumentParser()
        execution_cli.add_execution_commands(parser.add_subparsers(dest="command"))
        folder = Path(self.enterContext(TemporaryDirectory(dir=ROOT / "logs")))
        (folder / "private").mkdir()
        counts = Counter()
        workspace = Workspace(folder, uuid4().hex, folder / "private/service.json")
        with service(workspace, counts) as server:
            post, owner, other, _ = prepare(server, counts)
            draft, = post(project_chat.HISTORY_ROUTE, thread_id=owner)["guide_inputs"]["drafts"]
            source = draft["source_id"]
            def cli(name, *extra):
                args = parser.parse_args([name, "Harbor", "--source-id", source, *extra])
                return execution_cli.run_execution_command(server.instance, args, {})
            for name in ("local01-check-gdd", "gdd-checks", "local01-extract-mechanics"):
                with self.assertRaises(ProjectError):
                    cli(name)
                with self.assertRaises(ProjectError):
                    cli(name, "--thread-id", other)
                flags = ["--thread-id", owner]
                if name == "local01-extract-mechanics":
                    flags.extend(["--operation-id", "replay-extraction"])
                result = cli(name, *flags)
                if name == "local01-extract-mechanics":
                    self.assertEqual(result["mechanics"]["source_id"], source)
                else:
                    self.assertEqual(result["source"]["id"], source)
                until(lambda: not server.execution.running)
                if name == "local01-extract-mechanics":
                    self.assertEqual(cli(name, *flags)["task_id"], result["task_id"])

    def test_txt_cli_revises_the_named_thread_only(self):
        import contextlib
        import io
        import json
        from unittest.mock import patch
        from workbench import __main__ as cli
        folder = Path(self.enterContext(TemporaryDirectory(dir=ROOT / "logs")))
        (folder / "private").mkdir()
        path = folder / "input.txt"
        path.write_text("This game needs a single player.", encoding="utf8")
        counts = Counter()
        workspace = Workspace(folder, uuid4().hex, folder / "private/service.json")
        with service(workspace, counts) as server:
            post, owner, other, _ = prepare(server, counts)
            draft, = post(project_chat.HISTORY_ROUTE, thread_id=owner)["guide_inputs"]["drafts"]
            def revise(thread):
                args = ["local01", "import-txt", "Harbor", str(path), "--edit-source-id", draft["source_id"],
                        "--thread-id", thread, "--operation-id", "revise-from-terminal"]
                out, err = io.StringIO(), io.StringIO()
                with patch.object(cli, "ensure_instance", return_value=server.instance), patch("sys.argv", args), \
                     contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    status = cli.main()
                return status, json.loads(out.getvalue() or err.getvalue())
            self.assertNotEqual(revise(other)[0], 0)
            code, receipt = revise(owner)
            self.assertEqual(code, 0, receipt)
            self.assertEqual(receipt["status"], "revised")
            self.assertEqual(revise(owner), (code, receipt))
            self.assertEqual(receipt["thread_id"], owner)
            self.assertNotEqual(receipt["version_id"], draft["version_id"])
