"""AD-8 / ADR-0035. Recover an independent pre-chat research task in paired Studio."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import conversation_state, navigation, project_chat, project_options
from workbench.paths import ProjectError
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import EVENTS_ROUTE
from workbench.gds_workflow import GDS_ADAPTER_ROUTE
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service, until


def hidden_research(server, post, scope):
    # AD-8 / ADR-0035. Only the current default chat can continue a project checkpoint.
    def send(operation, text, **extra):
        turn = post(project_chat.SEND_ROUTE, dict(**scope, operation_id=operation, text=text,
                    base_revision=0, thread_id=None, **extra))["turn"]
        until(lambda: not server.execution.running)
        return turn

    original = send("saved-scope", "Harbor puzzle games", kind="research", main=True)
    current = send("clean-chat", "New conversation")
    other = send("other-chat", "Unrelated conversation")
    task = original["task"]["task_id"]
    address = dict(**scope, root_id=server.RequestHandlerClass._root_binding(server.project_index()))
    def denied(thread, code="session_mismatch", target=task):
        try:
            post(conversation_state.ROUTE, dict(**address, thread_id=thread, locate_task=target))
        except ProjectError as error:
            assert error.code == code, error.code
        else:
            raise AssertionError("Unexpected task access")

    denied(current["thread_id"])
    post(navigation.ROUTE, dict(**address, thread_id=original["thread_id"], action="hide", value=True))
    denied(original["thread_id"], "unknown_chat_thread")
    denied(other["thread_id"])
    denied(None)
    denied(current["thread_id"], target="0" * 32)
    return task, original["thread_id"], current["thread_id"]


def main(hidden=False):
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
            if hidden:
                task_id, original, current = hidden_research(server, post, scope)
            else:
                receipt = post(GDS_ADAPTER_ROUTE, dict(**scope, operation_id="saved-scope", base_revision=0,
                               workflow_id="gds-domain-research", prompt="Harbor puzzle games"))
                until(lambda: not server.execution.running)
                task_id = receipt["task_id"]
            lookup = dict(**scope, task_id=task_id, cursor=0)
            task = post(EVENTS_ROUTE, lookup)["task"]
            assert task["status"] == "awaiting_answer"
            before = counts["native_sends"]
            ticket = post(TICKET_ROUTE, {"source": "launcher"})["ticket"]
            file = root / "pair.html"
            file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
            data = dict(bootstrap=file.as_uri(), project=project["id"], task=task["task_id"],
                        checkpoint=task["gds"]["checkpoint"]["id"], hidden=hidden)
            result = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                    input=json.dumps(data), capture_output=True, timeout=55, encoding="utf-8")
            if result.returncode:
                raise AssertionError(result.stderr[-2200:])
            until(lambda: not server.execution.running)
            updated = post(EVENTS_ROUTE, lookup)["task"]
            assert server.browser_sessions.used(ticket)
            assert updated["session_id"] == task["session_id"] and updated["operation_id"] != task["operation_id"]
            assert counts["native_sends"] == before + 1
            if hidden:
                history = post(project_chat.HISTORY_ROUTE, scope)
                assert history["thread_id"] == current
                assert [t["operation_id"] for t in history["turns"]] == ["clean-chat"]
                with server.project_index().project_observation("Harbor") as (db, *_):
                    assert original in navigation.read(db, (run, project["id"]))["hidden"]
                index = server.project_index()
                generation = project_options.request(index, scope)["choices"]["research"]["generation"]
                project_options.request(index, dict(**scope, scope="research", action="skip",
                                                    generation=generation, operation_id="skip-after-recovery"))
                try:
                    post(conversation_state.ROUTE, dict(**scope, root_id=server.RequestHandlerClass._root_binding(index),
                         thread_id=current, locate_task=task_id))
                except ProjectError as error:
                    assert error.code == "session_mismatch", error.code
                else:
                    raise AssertionError("Stale research became available after skipping")
            evidence = json.loads(result.stdout)
    target = ROOT / "logs/local01/workflow-build/checks" / f"research-recall-edge-{run}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, Studio pairing, local service and SQLite",
                  controlled="Synthetic research and model adapter", live_model_requests=0,
                  external_search_requests=0, hidden_owner=hidden, same_session=True, **evidence)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(target.relative_to(ROOT))


if __name__ == "__main__":
    main(hidden="--hidden" in sys.argv)
