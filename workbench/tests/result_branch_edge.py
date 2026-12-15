"""Paired Edge result fork with an isolated workspace and a controlled native adapter. AD-3/8."""
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.instance import Workspace
from workbench.tests.resume_edge import ROOT, service
from workbench.tests import test_project_chat_result


def main():
    case = test_project_chat_result.ResultForkTests()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="result-branch-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, uuid4().hex, private / "service.json")
        with service(workspace, Counter()) as server:
            server.execution.adapters = {"opencode": case.adapter}
            api = server.instance
            case.sample(api, False)
            ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
            file = root / "pair.html"
            file.write_text(bootstrap_form(api.url, ticket), encoding="utf-8", newline="\n")
            run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                 input=file.as_uri(), capture_output=True, timeout=90, encoding="utf-8")
            if run.returncode:
                raise AssertionError(str([x[0] for x in case.calls]) + run.stderr[-1600:])
            assert server.browser_sessions.used(ticket)
            assert len(case.calls) == 3 and case.calls[-1][0] == "Discuss the tide"
            data = json.loads(case.calls[-1][1].split("\n")[-1])
            assert data["branch_results"][0]["artifacts"][0]["markdown"] == "# Brief\nFrozen tide"
            print(run.stdout.strip(), "0 external calls")


if __name__ == "__main__":
    main()
