"""AD-8 / ADR-0035. Recover an independent pre-chat research task in paired Studio."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import EVENTS_ROUTE
from workbench.gds_workflow import GDS_ADAPTER_ROUTE
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service, until


def main():
    run = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="research-recall-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with service(Workspace(root, run, private / "service.json"), counts) as server:
            def post(route, body):
                return server.instance.request("POST", route, body)

            project = post(PROJECTS_ROUTE, dict(name="Harbor", start_research=True))["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            receipt = post(GDS_ADAPTER_ROUTE, dict(**scope, operation_id="saved-scope", base_revision=0,
                           workflow_id="gds-domain-research", prompt="Harbor puzzle games"))
            until(lambda: not server.execution.running)
            lookup = dict(**scope, task_id=receipt["task_id"], cursor=0)
            task = post(EVENTS_ROUTE, lookup)["task"]
            assert task["status"] == "awaiting_answer"
            before = counts["native_sends"]
            ticket = post(TICKET_ROUTE, {"source": "launcher"})["ticket"]
            file = root / "pair.html"
            file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
            data = dict(bootstrap=file.as_uri(), project=project["id"], task=task["task_id"],
                        checkpoint=task["gds"]["checkpoint"]["id"])
            result = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                    input=json.dumps(data), capture_output=True, timeout=55, encoding="utf-8")
            if result.returncode:
                raise AssertionError(result.stderr[-2200:])
            until(lambda: not server.execution.running)
            updated = post(EVENTS_ROUTE, lookup)["task"]
            assert server.browser_sessions.used(ticket)
            assert updated["session_id"] == task["session_id"] and updated["operation_id"] != task["operation_id"]
            assert counts["native_sends"] == before + 1
            evidence = json.loads(result.stdout)
    target = ROOT / "logs/local01/workflow-build/checks" / f"research-recall-edge-{run}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, Studio pairing, local service and SQLite",
                  controlled="Synthetic independent research and model adapter", live_model_requests=0,
                  external_search_requests=0, same_session=True, **evidence)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(target.relative_to(ROOT))


if __name__ == "__main__":
    main()
