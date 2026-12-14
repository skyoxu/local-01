"""AD-8 and ADR-0035. Isolated Windows service, real paired Edge and synthetic native receipts."""

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog, conversation_state, execution_results, project_chat, project_chat_branch
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import RESUME_ROUTE
from workbench.execution_intent import _OWNER
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.native import NativeOutcome
from workbench.service import WorkspaceServer
from workbench.tests.artifact_catalog_edge import ROOT, controlled_fork, until
from workbench.tests.test_conversation_state import draft, view
from workbench.tests.test_gds_execution import native_text
from workbench.tests.test_project_chat import ChatFixtureRegistry


def adapter(counts):
    def respond(work, _directory):
        counts["adapter_requests"] += 1
        if work.task["operation_id"] == "lost":
            raise NativeOutcome("missing_session", "opencode_history_missing")
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        counts["native_sends"] += 1
        if work.design_flow:
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                            workflow_id="gds-create-game-brief", mode="create", source_id=""))}
        if not work.workflow:
            return {"text": "Stored answer", "messages": [
                {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}
        if work.workflow.workflow.id == "gds-domain-research":
            return {"text": json.dumps(dict(state="awaiting_answer", step=work.workflow.steps[0],
                                            choices=["C"], question="Confirm public scope?",
                                            proposed_topic=work.workflow.initial_prompt,
                                            stage_output="## Game Domain Research Scope Confirmation\nHarbor games.",
                                            artifacts=[], records=[], citations=[]))}
        if work.prompt == "Completed sample":
            return native_text("completed", "SKILL.md", artifacts=("brief.md",))
        return native_text("blocked", "SKILL.md", question="Who plays this game?")
    return respond


def monitor(obj, name, counts, field):
    original = getattr(obj, name)

    def observed(*args, **kwargs):
        counts[field] += 1
        return original(*args, **kwargs)
    return patch.object(obj, name, observed)


@contextmanager
def service(workspace, counts, port=0):
    with WorkspaceServer(workspace, port) as server, \
            monitor(server.execution, "_schedule", counts, "dispatches"), \
            monitor(server.execution, "_publish", counts, "publication_hooks"), \
            monitor(execution_results, "publish", counts, "result_writes"):
        server.execution.gds = ChatFixtureRegistry()
        server.execution.adapters = {"opencode": adapter(counts)}
        server.execution.login.status = lambda: {"workspace_id": workspace.id, "status": "unknown"}
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(5)
            assert not worker.is_alive()


def prepare(server):
    def post(route, body):
        return server.instance.request("POST", route, body)

    def create(name):
        project = post(PROJECTS_ROUTE, {"name": name, "start_research": True})["project"]
        return dict(name=name, project_id=project["id"])

    first, second = create("Harbor"), create("Clock")

    def send(scope, operation, text, thread=None, **args):
        response = post(project_chat.SEND_ROUTE, dict(**scope, operation_id=operation, text=text, base_revision=0,
                                                     thread_id=thread, **args))
        until(lambda: not server.execution.running)
        return response["turn"]["thread_id"]

    main = send(first, "seed-A", "Same title", main=True)
    other = send(first, "seed-B", "Another chat")
    foreign = send(second, "clock", "Same title", main=True)
    send(second, "lost", "Missing native session", foreign, previous_operation="clock", main=True)
    send(first, "complete", "Completed sample", main, previous_operation="seed-A", main=True, kind="design")
    send(first, "brief", "Harbor brief", main, previous_operation="complete", main=True, kind="design")
    send(first, "research", "Public scope", main, previous_operation="brief", main=True, kind="research")
    turn = post(project_chat.HISTORY_ROUTE, dict(**first, operation_id="research"))["turn"]
    task = turn["activity"]
    assert task["status"] == "awaiting_answer"
    for number in range(1, 13):
        post(RESUME_ROUTE, dict(**first, **{k: task[k] for k in _OWNER}, operation_id=f"topic-{number}",
                                checkpoint_id=task["gds"]["checkpoint"]["id"], prompt=f"Explore topic {number}"))
        until(lambda: not server.execution.running)
        task = post(project_chat.HISTORY_ROUTE, dict(**first, operation_id="research"))["turn"]["activity"]
        assert task["status"] == "awaiting_answer"
    post(RESUME_ROUTE, dict(**first, **{k: task[k] for k in _OWNER}, operation_id="answered",
                            checkpoint_id=task["gds"]["checkpoint"]["id"], prompt="Focus on solo games"))
    until(lambda: not server.execution.running)
    send(first, "aside", "Separate idea", main, child_task_id=turn["task"]["task_id"])
    history = post(project_chat.HISTORY_ROUTE, first)
    brief, research = history["turns"][-2:]
    assert brief["activity"]["gds"]["checkpoint"]["question"] == "Who plays this game?"
    assert research["activity"]["status"] == "awaiting_answer"
    assert [r["operation_id"] for r in research["activity"]["replies"]] == [
        *(f"topic-{n}" for n in range(2, 13)), "answered"]
    assert research["activity"]["replies_before"] == "topic-2"
    assert [r["operation_id"] for r in research["discussion"]] == ["aside"]
    with patch("workbench.opencode_fork.fork", controlled_fork):
        branch = post(project_chat_branch.ROUTE, dict(**first, thread_id=main,
                      anchor_operation="seed-A", operation_id="fork"))["thread_id"]
    item, = post(artifact_catalog.LIST_ROUTE, first)["artifacts"]
    version = item["version_id"]
    root_id = server.RequestHandlerClass._root_binding(server.project_index())
    for scope, thread, data in (
        (first, other, view(drafts=[draft(versions=[version])])),
        (second, foreign, view(drafts=[draft("Clock only")], right_open=False)),
        (first, main, view(drafts=[draft("Pinned", [version], "child", "complete")]))):
        post(conversation_state.ROUTE, dict(**scope, thread_id=thread, root_id=root_id, revision=0, view=data))
    return [first, second], dict(main=main, other=other, branch=branch, pin=version[:12],
                                  task=research["activity"]["task_id"],
                                  checkpoint=research["activity"]["gds"]["checkpoint"]["id"])


def snapshot(server, projects, counts):
    assert not server.execution.running
    result = {"counts": dict(counts), "projects": {}}
    queries = {
        "bindings": "SELECT task_id,operation_id,executor,role,status,session_id,base_revision FROM executor_task",
        "checkpoints": "SELECT task_id,workflow_id,source_id,checkpoint,attempt_no FROM executor_gds",
        "events": "SELECT cursor,task_id,task FROM executor_event",
        "attempts": "SELECT operation_id,task_id,fingerprint FROM executor_attempt",
        "sends": "SELECT thread_id,operation_id,task_id FROM project_chat_turn",
        "runs": "SELECT task_id,operation_id,generation FROM executor_run",
        "results": "SELECT result_id,task_id FROM executor_parent_result",
    }
    for project in projects:
        name = project["name"]
        with server.project_index().project_observation(name, project["project_id"]) as (db, *_):
            rows = {}
            for key, query in queries.items():
                data = [tuple(row) for row in db.execute(query + " ORDER BY 1,2")]
                rows[key] = dict(count=len(data), sha256=sha256(json.dumps(data).encode()).hexdigest())
            rows["cursor"] = db.execute("SELECT MAX(cursor) FROM executor_event").fetchone()[0]
            assert rows["cursor"] and rows["bindings"]["count"] and rows["sends"]["count"]
            result["projects"][name] = rows
    return result


def exercise(server, projects, counts, target, stage, baseline, previous=None):
    tickets, files = [], []
    for _ in range(2 if stage == "reopen" else 1):
        ticket = server.instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
        file = server.workspace.path / (uuid4().hex + ".html")
        file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
        tickets.append(ticket)
        files.append(file.as_uri())
    before = snapshot(server, projects, counts)
    assert before == baseline
    profile = server.workspace.path / "private" / "isolated-edge"
    browser = dict(stage=stage, bootstrap=files, project=projects[0]["project_id"],
                   **{key: target[key] for key in ("main", "other", "branch", "pin")})
    if stage == "port":
        browser["priorTask"] = previous["task"]
    if stage in ("reopen", "restart", "port"):
        browser["profile"] = str(profile)
    run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                         input=json.dumps(browser),
                         capture_output=True, timeout=95, encoding="utf-8")
    if run.returncode:
        raise AssertionError(run.stderr[-2400:])
    assert all(server.browser_sessions.used(t) for t in tickets)
    report = json.loads(run.stdout)
    after = snapshot(server, projects, counts)
    assert report["task"] == target["task"] and report["checkpoint"] == target["checkpoint"]
    prior_cursor = previous["savedCursor"] if previous else report["priorCursor"]
    assert prior_cursor == report["firstCursor"]
    if stage == "port":
        assert prior_cursor < before["projects"]["Harbor"]["cursor"]
        assert report["selectedThread"] == previous["savedThread"] == target["other"] != target["main"]
        assert previous["port"] != report["port"] == server.server_port
    else:
        assert prior_cursor == before["projects"]["Harbor"]["cursor"]
    assert report["savedCursor"] == report["snapshotCursor"] == after["projects"]["Harbor"]["cursor"]
    assert report["selectedProject"] == projects[0]["project_id"] != report["firstProject"]
    if previous:
        assert report["reopenedWithoutSelection"]
        assert previous["selectedProject"] == report["selectedProject"] and previous["task"] == report["task"]
        report["priorCursor"] = prior_cursor
    assert before == after == baseline, (before, after)
    delta = {field: after["counts"][field] - value for field, value in before["counts"].items()}
    assert not any(delta.values())
    return dict(stage=stage, browser=report, before=before, after=after, delta=delta)


def main():
    run = uuid4().hex
    counts = Counter()
    reports = []
    with TemporaryDirectory(dir=ROOT / "logs", prefix="resume-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, run, private / "service.json")
        with service(workspace, counts) as server:
            projects, target = prepare(server)
            original, port = server.instance.instance_id, server.server_port
            baseline = snapshot(server, projects, counts)
            assert all(baseline["counts"][k] for k in (
                "dispatches", "publication_hooks", "adapter_requests", "native_sends", "result_writes"))
            for stage in ("switch", "refresh", "reopen"):
                reports.append(exercise(server, projects, counts, target, stage, baseline))
        with service(workspace, counts, port) as server:
            assert original != server.instance.instance_id and server.workspace.id == run and server.server_port == port
            reports.append(exercise(server, projects, counts, target, "restart", baseline, reports[-1]["browser"]))
        with service(workspace, counts) as server:
            assert server.server_port != port and server.workspace.id == run
            # Simulate one new progress event while Edge was closed, before measuring recovery.
            with server.project_index().project_transaction("Harbor", projects[0]["project_id"]) as (db, _):
                saved = conversation_state._present(db, "conversation_position")
                assert saved
                row = db.execute("SELECT thread,cursor FROM conversation_position").fetchone()
                assert tuple(row) == (target["other"], reports[-1]["browser"]["savedCursor"])
                db.execute("""INSERT INTO executor_event (workspace_id,project_id,task_id,task)
                              SELECT workspace_id,project_id,task_id,task FROM executor_event
                              WHERE task_id=? ORDER BY cursor DESC LIMIT 1""", (target["task"],))
            changed = snapshot(server, projects, counts)
            assert changed["counts"] == baseline["counts"]
            reports.append(exercise(server, projects, counts, target, "port", changed, reports[-1]["browser"]))
            with server.project_index().project_observation("Harbor", projects[0]["project_id"]) as (db, *_):
                row = db.execute("SELECT thread,cursor FROM conversation_position").fetchone()
                assert tuple(row) == (target["other"], reports[-1]["browser"]["savedCursor"])
    output = ROOT / "logs/local01/workflow-build/checks" / f"7.2-edge-{run}.json"
    output.parent.mkdir(exist_ok=True, parents=True)
    report = dict(run_id=run, story="7.2", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Edge, pairing, Studio, service restart on same workspace, SQLite",
                  controlled="Synthetic projects, version pin seeds, native fork, missing session, adapters and login status",
                  hook_boundary="ExecutionRuntime._publish and execution_results.publish; no external hooks installed",
                  model_boundary="All adapter requests counted. No live provider configured in this fixture.",
                  real_model_requests=0, launcher_tested=False, same_workspace_new_service=True,
                  same_origin_persistent_edge_profile=True, changed_port=True, synthetic_progress_events=1, recoveries=reports)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
