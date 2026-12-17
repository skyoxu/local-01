"""Run with python -B -X utf8 -m workbench.tests.artifact_lineage_edge (AD-6, ADR-0031, ADR-0035).

An ephemeral loopback service, real pairing and Studio. Synthetic adapter output only.
Both GDDs share the pinned input brief. The later reuse receipts remain separate.
Never look up the production service, installed logins or creator materials.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog as catalog
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import EVENTS_ROUTE
from workbench.gds_workflow import GDS_ADAPTER_ROUTE
from workbench.instance import OPEN_ROUTE, Workspace
from workbench.project_chat import SEND_ROUTE
from workbench.service import WorkspaceServer
from workbench.tests.artifact_catalog_edge import ROOT, STAMP, seed, until
from workbench.tests.gds_publication_fixture import DRAFT_BODY


TEXT = "# Clock GDD\r\nTurn the dial once.\r\n"
RAW = b"\xff\xfe" + TEXT.encode("utf-16-le")


def adapter_for(calls):
    def adapter(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.design_flow:
            calls.append("design")
            brief = work.prompt == "Brief"
            return {"text": json.dumps({
                "project_id": work.store.project_id, "base_revision": 0, "source_id": "",
                "workflow_id": "gds-create-game-brief" if brief else "gds-gdd", "mode": "create" if brief else "draft",
            })}
        if not work.workflow:
            operation = work.task["operation_id"]
            calls.append("focus" if operation.startswith("focus-") else "evidence" if operation.startswith("evidence-") else "chat")
            return {"text": "Answer " + work.prompt[-1], "messages": [
                {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}
        run = work.workflow
        calls.append(run.workflow.id + "/" + run.mode)
        result = {"state": "completed", "step": "SKILL.md", "question": "", "choices": [], "records": [],
                  "artifacts": [{"name": name, "markdown": f"# {name}\n{work.prompt}"} for name in run.filenames]}
        if run.workflow.id == "gds-gdd" and run.mode == "draft":
            assert run.selected_brief == "# brief.md\nBrief"
            next(i for i in result["artifacts"] if i["name"] == "gdd.md")["markdown"] += "\n" + DRAFT_BODY
        if run.mode == "validate":
            assert len(run.documents) == 1 and run.documents[0].original == RAW
            member, = run.evidence_sources(work.task, work.prompt)
            result.update(artifacts=[], validation={
                "synthesis": "Controlled validation of an unchanged import.",
                "findings": [{"id": "Q-1", "status": "warn", "severity": "low",
                              "location": {"source_id": member["source_id"], "line": 2, "quote": "Turn the dial once."},
                              "note": "One action is recorded in the original.", "suggested_fix": ""}],
            })
        return {"text": json.dumps(result)}
    return adapter


def prepare(instance):
    project, threads = seed(instance)
    names = {}
    for label, owner, prior, count in (("Brief", "A", "seed-A", 1), ("Design A", "A", "brief", 4),
                                       ("Design B", "B", "seed-B", 7)):
        fields = {"artifact_filename": "Harbor notes.md"} if label == "Brief" else {}
        instance.request("POST", SEND_ROUTE, {
            **project, "base_revision": 0, "thread_id": threads[owner], "operation_id": label.lower().replace(" ", "-"),
            "text": label, "kind": "design", "previous_operation": prior, **fields,
        })
        until(lambda: len(instance.request("POST", catalog.LIST_ROUTE, project)["artifacts"]) == count)
        name = "brief.md" if fields else "gdd.md"
        row, = [item for item in instance.request("POST", catalog.LIST_ROUTE, project)["artifacts"]
                if item["thread_id"] == threads[owner] and item["native_name"] == name]
        names[label] = row
    left, right = names["Design A"], names["Design B"]
    assert left["filename"] == right["filename"] and left["artifact_id"] != right["artifact_id"]
    instance.request("POST", GDS_ADAPTER_ROUTE, {
        **project, "base_revision": 0, "operation_id": "ux", "workflow_id": "gds-ux",
        "source_id": left["design_id"], "prompt": "UX A",
    })
    until(lambda: len(instance.request("POST", catalog.LIST_ROUTE, project)["artifacts"]) == 9)
    entries = instance.request("POST", catalog.LIST_ROUTE, project)["artifacts"]
    names["UX"] = next(item for item in entries if item["native_name"] == "DESIGN.md")
    return project, names


def verify(server, project, names, observed):
    instance = server.instance
    left, right, brief = (names[label] for label in ("Design A", "Design B", "Brief"))
    rows = instance.request("POST", catalog.LIST_ROUTE, project)["artifacts"]
    draft, = [item for item in rows if item["status"] == "draft"]
    assert len(rows) == 10 and draft["parent"]["version_id"] == brief["version_id"]
    assert draft["filename"] == "Revised notes.md" and draft["artifact_id"] == brief["artifact_id"]
    assert draft["sha256"] == sha256(b"# Revised\nTurn the dial twice.").hexdigest()
    assert observed["edit_during_refresh"] == {
        "source": brief["version_id"], "draft": draft["version_id"], "text_sha256": draft["sha256"],
    }
    assert [r["version_id"] for r in observed["before"]["A"]] == [brief["version_id"]]
    assert [r["version_id"] for r in observed["before"]["B"]] == [brief["version_id"]]
    assert observed["before"] == observed["after_edit"]
    for key, target, expected in (("A", left, [brief, draft]), ("B", right, [brief])):
        item = instance.request("POST", catalog.READ_ROUTE, {**project, "version_id": target["version_id"]})["artifact"]
        source, = item["lineage"]["sources"]
        assert all(source[key] == brief[key] for key in ("version_id", "artifact_id", "sha256", "filename"))
        links = item["lineage"]["reuses"]
        if key == "A":
            for event, posts, link in zip(("replayed", "refreshed"), (2, 1), links, strict=True):
                assert observed[event] == {"posts": posts, "operation_id": link["operation_id"],
                                           "relation_id": link["relation_id"], "source": link["source"]["version_id"],
                                           "target": left["version_id"]}
        else:
            link, = links
            assert observed["reloaded"] == {
                "posts": 1, "operation_id": link["operation_id"], "relation_id": link["relation_id"],
                "source": brief["version_id"], "target": right["version_id"],
            }
            assert observed["reloaded"]["operation_id"] != observed["replayed"]["operation_id"]
        assert [r["source"]["version_id"] for r in links] == [entry["version_id"] for entry in expected]
        assert [r["source"]["filename"] for r in links] == [entry["filename"] for entry in expected]
        assert all(r["target"]["version_id"] == target["version_id"] for r in links)
        assert observed["reopened"][key] == [
            {"relation_id": row["relation_id"], "version_id": row["source"]["version_id"], "filename": row["source"]["filename"]}
            for row in links]
    pair = instance.request("POST", catalog.READ_ROUTE, {**project, "version_id": names["UX"]["version_id"]})["artifact"]
    assert pair["lineage"]["gdd_version_id"] == left["version_id"]
    assert len(pair["lineage"]["members"]) == 2 and len(pair["lineage"]["sources"]) == 3
    assert right["version_id"] not in json.dumps(pair)
    with server.project_index().project_observation("Harbor", project["project_id"]) as (db, *_):
        assert db.execute("SELECT count(*) FROM artifact_reuse").fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM artifact_group").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM artifact_revision").fetchone()[0] == 1
        # Each published GDD now also starts one automatic evidence check.
        tasks = [row[0] for row in db.execute("SELECT operation_id FROM executor_task")]
        assert sum(op.startswith("evidence-") for op in tasks) == 2
        assert len(tasks) == 9 + 2
    old = instance.request("POST", OPEN_ROUTE, {"name": "Clock"})["project"]
    scope = {"name": old["name"], "project_id": old["id"]}
    with server.project_index().project_observation("Clock", old["id"]) as (db, *_):
        original, = db.execute("SELECT original FROM intake_source").fetchall()
        assert original[0] == RAW
        tasks = [row[0] for row in db.execute("SELECT operation_id FROM executor_task")]
        # ADR-0036. The imported GDD's first successful G1 also starts exactly one receipt-bound focus task.
        focus, = db.execute("SELECT operation_id, receipt_id FROM prototype_focus").fetchall()
        assert focus[0] == "focus-" + focus[1] and tasks.count(focus[0]) == 1, tasks
        assert sum(op.startswith("evidence-") for op in tasks) == 1 and len(tasks) == 3, tasks
    assert old["revision"] == 1
    items = instance.request("POST", catalog.LIST_ROUTE, scope)["artifacts"]
    assert len(items) == 2 and {i["native_name"] for i in items} == {"Clock.txt", "validation-report.md"}
    report, = [i for i in items if i["native_name"] == "validation-report.md"]
    read = instance.request("POST", catalog.READ_ROUTE, {**scope, "version_id": report["version_id"]})["artifact"]
    source, = read["lineage"]["sources"]
    assert source["filename"] == "Clock.txt" and source["version_id"] == observed["original"]["version_id"]
    assert source["sha256"] == observed["original"]["sha256"] == sha256(RAW).hexdigest()
    assert "Clock.txt, line 2" in read["markdown"]
    return {"source_count_delta": {"A": 1, "B": 0}, "cross_design_entries": 0, "design_versions": {
        "A": left["version_id"], "B": right["version_id"]}, "ux_source_versions": [
        member["version_id"] for member in pair["lineage"]["sources"]],
        "validation_report": report["version_id"], "unchanged_original": True}


def exercise(server, root):
    instance = server.instance
    project, names = prepare(instance)
    ticket = instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    page = root / "pair.html"
    page.write_text(bootstrap_form(instance.url, ticket), encoding="utf-8", newline="\n")
    data = {"bootstrap": page.as_uri(), "versions": {key: row["version_id"] for key, row in names.items()},
            "text": TEXT, "draft": DRAFT_BODY, "workspace": instance.workspace_id}
    result = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], input=json.dumps(data),
                            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=145)
    if result.returncode:
        raise AssertionError(result.stderr[-2400:])
    assert server.browser_sessions.used(ticket)
    observed = json.loads(result.stdout)
    return {**observed, **verify(server, project, names, observed)}


def main():
    run_id = uuid4().hex
    calls = []
    with TemporaryDirectory(dir=ROOT / "logs", prefix="lineage-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, run_id, private / "service.json")
        with WorkspaceServer(workspace, 0) as server, patch("workbench.execution._now", return_value=STAMP):
            server.execution.adapters = {"opencode": adapter_for(calls)}
            server.execution.login.status = lambda: {"workspace_id": workspace.id, "status": "unknown"}
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                result = exercise(server, root)
            finally:
                server.shutdown()
                worker.join(5)
                assert not worker.is_alive()
    assert sorted(calls) == sorted(["focus"] + ["chat"] * 2 + ["evidence"] * 3 + ["design"] * 3 + ["gds-create-game-brief/create",
                                   "gds-gdd/draft", "gds-gdd/draft", "gds-ux/create", "gds-gdd/validate"]), calls
    report = {"story": "E06.2", "run_id": run_id, "finished_utc": datetime.now(timezone.utc).isoformat(),
              "real": "Edge, paired loopback service, Studio, pinned GDS registry and SQLite",
              "controlled": "Synthetic chat and GDS outputs, login status, publication second, delayed and lost responses, "
                            "withdrawal of a selected input in a complete poll",
              "scope": "Post-save reuse, manual replay, directory refresh and full reload. Selected-brief generation is E08.2.",
              "model_calls": 0, "launcher_tested": False, "controlled_calls": calls, **result}
    output = ROOT / "logs" / "local01" / "verification" / f"e06-2-lineage-{run_id}.json"
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
