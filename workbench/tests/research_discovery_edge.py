"""Paired Edge, isolated project, no external provider (AD-4, ADR-0033)."""

from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service
from workbench.tests.test_research_discovery import scope


def main():
    calls, searches = [], []

    def respond(work, _directory):
        run = work.workflow
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        calls.append((work.task["task_id"], work.prompt))
        urls = []
        if run.research_search:
            topic = run.saved_checkpoint["confirmed_topic"]
            searches.append(topic)
            url = "https://example.com/games/" + str(len(searches))
            urls.append(url)
            heading = "Competitive Landscape" if "step-03-" in run.steps[0] else "Game Industry Analysis"
            result = dict(state="awaiting_answer", step=run.steps[0], choices=["C"], question="Review " + topic,
                          stage_output=f"## {heading}\n[Findings]({url})", citations=[], records=[], artifacts=[])
        elif work.prompt == "Discuss a game":
            result = scope(question="Which game shall we research?")
        elif work.prompt == "What does scope mean?":
            result = dict(state="awaiting_answer", step=run.steps[0], choices=[], question="Scope means coverage.",
                          stage_output="", citations=[], records=[], artifacts=[])
        else:
            result = scope(work.prompt.removeprefix("改题："), "Confirm this public query?")
        return {"text": json.dumps(result), "research_urls": urls}

    with TemporaryDirectory(dir=ROOT / "logs", prefix="research-discovery-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, uuid4().hex, private / "service.json")
        with service(workspace, Counter()) as server:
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
            assert len({key for key, _ in calls}) == 1
            assert searches == ["Tide game", "Puzzle game", "Puzzle game"]
            assert [value for _, value in calls] == [
                "Discuss a game", "Harbor game", "Tide game", "C", "What does scope mean?", "改题：Puzzle game", "continue", "C"]
            print(run.stdout.strip(), len(calls), "synthetic turns, 3 approved searches, 0 provider calls")


if __name__ == "__main__":
    main()
