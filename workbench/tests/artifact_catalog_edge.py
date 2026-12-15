"""Run with python -B -X utf8 -m workbench.tests.artifact_catalog_edge (AD-6, ADR-0031, ADR-0034, ADR-0035).

Use a new loopback server and a new Edge profile. Only chat, design and native fork adapters are
controlled. No production workspace, credentials, launcher instance, pairing bypass or model call.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog, artifact_revisions
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import EVENTS_ROUTE
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.project_chat import SEND_ROUTE
from workbench.service import WorkspaceServer
from workbench.tests.test_guide_brief import DATA, draft as brief_draft, envelope, review
from workbench.tests.test_project_chat import ChatFixtureRegistry


ROOT = Path(__file__).resolve().parents[2]
STAMP = "2026-12-13T14:30:25+00:00"


def until(predicate):
    deadline = monotonic() + 25
    while monotonic() < deadline:
        if predicate():
            return
        sleep(0.05)
    raise AssertionError("Timed out waiting for the controlled publication.")


def seed(instance):
    project = instance.request("POST", PROJECTS_ROUTE, {"name": "Harbor", "skip_research": True})["project"]
    instance.request("POST", PROJECTS_ROUTE, {"name": "Clock", "skip_research": True})
    scope = {"name": project["name"], "project_id": project["id"]}
    origins = {}
    for marker in ("A", "B"):
        turn = instance.request("POST", SEND_ROUTE, {
            **scope, "base_revision": 0, "thread_id": None, "operation_id": "seed-" + marker, "text": "Tide " + marker,
        })["turn"]
        origins[marker] = turn["thread_id"]
        task = turn["task"]["task_id"]
        until(lambda: instance.request("POST", EVENTS_ROUTE, {**scope, "task_id": task, "cursor": 0})["task"]["status"]
              == "completed")
    return scope, origins


def adapter_for(calls):
    def adapter(work, _):
        marker = (work.workflow.initial_prompt if work.workflow else work.prompt)[-1]
        assert marker in ("A", "B")
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.design_flow:
            calls.append("design-" + marker)
            return {"text": json.dumps({"project_id": work.store.project_id, "base_revision": work.task["base_revision"],
                                        "workflow_id": "gds-create-game-brief", "mode": "create", "source_id": ""})}
        if not work.workflow:
            calls.append("chat-" + marker)
            return {"text": "Answer " + marker, "messages": [
                {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}
        if work.workflow.mode == "guided":
            if work.workflow.attempt_no == 1:
                calls.append("review-" + marker)
                return {"text": envelope("brief-review", DATA, stage_output=brief_draft() + "\nDraft " + marker)}
            assert work.workflow.attempt_no == 2 and work.prompt == "accept"
        calls.append("brief-" + marker)
        if marker == "A":
            # Allow the second thread to complete before the first, without holding a write lock.
            expected = review(suffix="\nDraft B") if work.workflow.mode == "guided" else "# Harbor\nDraft B"

            def second_published():
                if work.stop.is_set():
                    raise ValueError("Fixture stopped.")
                with work.store.index.project_observation(work.store.name, work.store.project_id) as (db, *_):
                    return db.execute(
                        "SELECT 1 FROM executor_gds_candidate WHERE markdown=?", (expected,),
                    ).fetchone()
            until(second_published)
        if work.workflow.mode == "guided":
            return {"text": envelope("brief-review", DATA, "", state="completed", stage_output="")}
        return {"text": json.dumps({
            "state": "completed", "step": "SKILL.md", "question": "", "choices": [], "records": [],
            "artifacts": [{"name": "brief.md", "markdown": "# Harbor\nDraft " + marker}],
        })}
    return adapter


def controlled_fork(store, task, marker, thread, stop):
    assert marker == "msg_seed-A" and not stop.is_set()
    (store.private_root / "tasks" / thread).mkdir()
    return "ses_branch_" + thread


def durable(server, project, calls):
    """Compare actual task identities without persisting private session values or prompts."""
    queries = {
        "tasks": "SELECT task_id, operation_id, executor, status, session_id FROM executor_task ORDER BY task_id",
        "checkpoints": "SELECT task_id, json_extract(checkpoint, '$.id'), attempt_no FROM executor_gds ORDER BY task_id",
        "attempts": "SELECT task_id, operation_id, fingerprint FROM executor_attempt ORDER BY task_id, operation_id",
        "runs": "SELECT task_id, operation_id, generation FROM executor_run ORDER BY task_id, operation_id",
        "results": "SELECT sequence, task_id, result_id FROM executor_parent_result ORDER BY sequence",
        "events": "SELECT cursor, task_id, json_extract(task, '$.operation_id') FROM executor_event ORDER BY cursor",
        "publication": "SELECT operation_id, version_id, digest FROM artifact_publication ORDER BY operation_id",
    }
    with server.project_index().project_observation(project["name"], project["project_id"]) as (db, *_):
        rows = {key: [tuple(row) for row in db.execute(sql)] for key, sql in queries.items()}
    assert len(rows["tasks"]) == 6
    assert len(rows["attempts"]) == len(rows["runs"]) == 8
    assert all(status == "completed" and session for _, _, _, status, session in rows["tasks"])
    assert len({row[4] for row in rows["tasks"]}) == 6
    assert len(rows["checkpoints"]) == 2 and all(row[1] for row in rows["checkpoints"])
    assert len(rows["results"]) == 4 and len(rows["publication"]) == 1
    return {"cursor": rows["events"][-1][0], "calls": len(calls),
            "records": {key: {"count": len(items), "sha256": sha256(json.dumps(items).encode()).hexdigest()}
                        for key, items in rows.items()}}


def verify(server, project, origins, observed):
    with server.project_index().project_observation(project["name"], project["project_id"]) as (db, *_):
        rows = db.execute(
            """SELECT candidate_id, task_id, artifact_name, markdown, sha256
               FROM executor_gds_candidate ORDER BY rowid""",
        ).fetchall()
        assert [r["markdown"] for r in rows] == [review(suffix="\nDraft B"), review(suffix="\nDraft A")]
        assert {r["artifact_name"] for r in rows} == {"brief.md"}
        draft, = db.execute("SELECT * FROM artifact_revision").fetchall()
        assert db.execute("SELECT count(*) FROM artifact_publication").fetchone()[0] == 1
        assert draft["parent_id"] == rows[1]["candidate_id"]
        assert observed["interrupted"] == {"operation": draft["operation_id"], "version": draft["version_id"]}
        assert draft["requested_name"] == "Harbor edit.md"
        assert observed["rejected"] == "artifact_name_conflict"
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='artifact_name_request'").fetchone()
        assert draft["markdown"] == "# Harbor\nDraft A revised"
        assert db.execute("SELECT count(*) FROM project_chat_branch").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM project_chat_turn").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM executor_attempt").fetchone()[0] == 8
    records = {r["candidate_id"]: (r["sha256"], r["markdown"], "candidate") for r in rows}
    records[draft["version_id"]] = draft["sha256"], draft["markdown"], "draft"
    catalog = server.instance.request("POST", artifact_catalog.LIST_ROUTE, project)
    items = {item["version_id"]: item for item in catalog["artifacts"]}
    assert set(items) == set(records)
    assert {items[r["candidate_id"]]["filename"] for r in rows} == {"brief-20261213-143025.md"}
    for row, marker in zip(rows, ("B", "A")):
        assert items[row["candidate_id"]]["thread_id"] == origins[marker]
    assert items[draft["version_id"]]["artifact_id"] == items[draft["parent_id"]]["artifact_id"]
    assert items[rows[0]["candidate_id"]]["artifact_id"] != items[draft["version_id"]]["artifact_id"]
    for version, (digest, text, status) in records.items():
        assert sha256(text.encode("utf-8")).hexdigest() == digest == items[version]["sha256"]
        assert items[version]["status"] == status
    assert items[draft["version_id"]]["thread_id"] == origins["A"]
    identities = {}
    for version, (digest, body, status) in records.items():
        marker = "B" if "\nDraft B\n" in body else "A"
        identities[version] = {"digest": digest, "status": status, "origin": origins[marker], "label": "Tide " + marker}
    assert observed["views"]["before_edit"] == {row["candidate_id"]: identities[row["candidate_id"]] for row in rows}
    assert observed["views"]["pending_other"] == {}
    for view in ("pending_close", "pending_reload", "after_edit", "second_thread", "branch", "reopened", "returned"):
        assert observed["views"][view] == identities, view
    assert observed["views"]["other_project"] == {}
    return {"versions": identities, "parent_id": draft["parent_id"], "draft_id": draft["version_id"],
            "publication_order": ["B", "A"], "native_name": "brief.md", "display_name": "brief-20261213-143025.md"}


def exercise(server, root, calls):
    instance = server.instance
    project, origins = seed(instance)
    ticket = instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    page = root / "pair.html"
    page.write_text(bootstrap_form(instance.url, ticket), encoding="utf-8", newline="\n")
    snapshots = []
    save = artifact_revisions.save

    def observed_save(store, body):
        receipt = save(store, body)
        snapshots.append(durable(server, project, calls))
        return receipt

    with patch.object(artifact_revisions, "save", observed_save):
        process = subprocess.run(
            ["node", str(Path(__file__).with_suffix(".cjs"))], input=json.dumps({
                "bootstrap": page.as_uri(), "drafts": {k: review(suffix="\nDraft " + k) for k in "AB"}}),
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=120,
        )
    if process.returncode:
        raise AssertionError((calls, process.stderr[-3000:]))
    assert server.browser_sessions.used(ticket)
    observed = json.loads(process.stdout)
    expected = ["brief-A", "brief-B", "chat-A", "chat-B", "design-A", "design-B", "review-A", "review-B"]
    assert sorted(calls) == expected, calls
    assert calls.index("brief-A") < calls.index("brief-B")
    assert len(snapshots) == 2
    final = durable(server, project, calls)
    assert snapshots[0] == snapshots[1] == final
    return {**verify(server, project, origins, observed), "browser": observed["browser"],
            "rejected_before_dispatch": observed["rejected"], "same_id_recovery": observed["interrupted"],
            "durable": {"after_commit": snapshots[0], "after_explicit_replay": snapshots[1], "after_reopen": final},
            "views": list(observed["views"]), "controlled_calls": calls, "network": observed["counts"]}


def main():
    run_id = uuid4().hex
    calls = []
    with TemporaryDirectory(dir=ROOT / "logs", prefix="artifact-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, run_id, private / "service.json")
        with WorkspaceServer(workspace, 0) as server, patch("workbench.opencode_fork.fork", controlled_fork), \
                patch("workbench.execution._now", return_value=STAMP):
            server.execution.gds = ChatFixtureRegistry()
            server.execution.adapters = {"opencode": adapter_for(calls)}
            server.execution.login.status = lambda: {"workspace_id": workspace.id, "status": "unknown"}
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                report = exercise(server, root, calls)
            finally:
                server.shutdown()
                worker.join(5)
                assert not worker.is_alive()
    evidence = {"run_id": run_id, "finished_utc": datetime.now(timezone.utc).isoformat(),
                "story": "E06.1", "real": "Edge, paired loopback service, Studio, SQLite",
                "controlled": "Synthetic chat, design, native fork, login status, publication second and lost response",
                "model_calls": 0, "launcher_tested": False, **report}
    output = ROOT / "logs" / "local01" / "verification" / f"e06-1-catalog-{run_id}.json"
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
