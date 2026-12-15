"""AD-8 / ADR-0035. Browser queue, geometry and interruption with an isolated local service."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service, until


def main():
    run = uuid4().hex
    counts = Counter()
    operations = []

    def controlled(work, directory):
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        operations.append(work.task["operation_id"])
        for _ in range(12):
            if work.stop.wait(.18):
                work.check_stop()
            work.reply_delta(" Test")
        return {"text": "Received " + work.prompt, "messages": [
            {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}

    with TemporaryDirectory(dir=ROOT / "logs", prefix="composer-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with service(Workspace(root, run, private / "service.json"), counts) as server:
            server.execution.adapters = {"opencode": controlled}
            project = server.instance.request("POST", PROJECTS_ROUTE, dict(name="Harbor", skip_research=True))["project"]
            ticket = server.instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
            file = root / "pair.html"
            file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf8", newline="\n")
            data = dict(bootstrap=file.as_uri(), project=project["id"])
            child = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                   input=json.dumps(data), capture_output=True, timeout=100, encoding="utf-8")
            if child.returncode:
                raise AssertionError(child.stderr[-2000:])
            until(lambda: not server.execution.running)
            evidence = json.loads(child.stdout)
            assert len(set(operations)) == len(operations) == len(evidence["sends"])
    target = ROOT / "logs/local01/workflow-build/checks" / f"composer-edge-{run}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, Studio pairing, local service and SQLite",
                  controlled="Synthetic project, controlled native stream", live_model_requests=0, **evidence)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(target.relative_to(ROOT))


if __name__ == "__main__":
    main()
