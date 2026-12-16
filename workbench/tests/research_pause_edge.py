"""Paired Edge, isolated project, no external provider (AD-4, ADR-0033)."""

from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service, until
from workbench.tests.test_research_repeat import RepeatSearchTests


def main():
    calls = []

    from unittest.mock import patch
    scenario = RepeatSearchTests()
    scenario.attempts, scenario.step, scenario.prepared = [], 6, False

    def respond(work, directory):
        calls.append((work.task["task_id"], work.prompt))
        run = work.workflow
        if not run:
            work.transition("session_ready", session_id=work.task["session_id"] or "discussion-session")
            work.before_send(running=True)
            return {"text":"Synthetic discussion reply"}
        if run.saved_checkpoint.get("final_answered"):
            work.transition("session_ready", session_id=work.task["session_id"])
            work.before_send(running=True)
            final = dict(state="completed", step=run.steps[0], question="", choices=[], records=[], stage_output="",
                         artifacts=[dict(name="domain-research.md", markdown=run.saved_checkpoint["reviewed_document"])],
                         citations=["http://example.org/extra", "http://example.org/extra"])
            return {"text": json.dumps(final), "research_urls": []}
        result = scenario.adapter(work, directory)
        if run.research_search and run.steps[0].split("/")[-1].startswith("step-06-"):
            # ADR-0040. The preview and final text intentionally disagree with both URL lists.
            payload = json.loads(result["text"])
            payload["stage_output"] = "# Final synthesis\nUnlisted [item](http://example.org/a%40b?x=1#topic)."
            payload["citations"] = ["different"]
            result["text"] = json.dumps(payload)
        # ADR-0035. Hold the live second step until Edge has checked both motion preferences.
        if run.research_search and len(scenario.attempts) == 1:
            until((root / "motion-checked").exists)
        return result

    with TemporaryDirectory(dir=ROOT / "logs", prefix="research-pause-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, uuid4().hex, private / "service.json")
        with service(workspace, Counter()) as server, patch("workbench.execution_runs.observe_process", return_value="ended"):
            server.execution.adapters = {"opencode": respond}
            server.instance.request("POST", PROJECTS_ROUTE, {"name": "Harbor", "start_research": True})
            ticket = server.instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
            file = root / (uuid4().hex + ".html")
            file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
            run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                 input=file.as_uri(), capture_output=True, timeout=95, encoding="utf-8")
            if run.returncode:
                raise AssertionError(str([x[1] for x in calls]) + run.stderr[-1650:])
            assert server.browser_sessions.used(ticket)
            print(run.stdout.strip())
            assert len({task for task, value in calls if value=="C"}) == 1


if __name__ == "__main__":
    main()
