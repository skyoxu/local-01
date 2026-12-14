"""10.2 paired, isolated Studio, actual Edge downloads. AD-6/8/9 and ADR-0031/35."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog as catalog, project_chat
from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE, RUN_ROUTE
from workbench.execution_intent import _OWNER
from workbench.gds_research import RESEARCH_ID
from workbench.instance import Workspace
from workbench.tests.artifact_catalog_edge import ROOT, STAMP, until
from workbench.tests.resume_edge import service
from workbench.tests.studio_workflow_edge import create, harness
from workbench.tests.test_guide_brief import DATA, envelope
from workbench.tests.test_guide_sources import research_result


def adapter(prompts):
    def respond(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.workflow and work.workflow.workflow.id == RESEARCH_ID:
            response = research_result(work)
            marker = work.workflow.initial_prompt[-1]
            response["text"] = response["text"].replace("Tide clocks control", "Report-" + marker + " clocks control")
            return response
        if work.workflow and work.workflow.mode == "create":
            return {"text": json.dumps(dict(state="completed", step="SKILL.md", question="", choices=[], records=[],
                artifacts=[dict(name="brief.md", markdown="# Harbor\nBrief-" + work.prompt[-1])]))}
        if work.design_flow:
            prompts["route"] = work.model_prompt
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                            workflow_id="gds-create-game-brief", mode="create", source_id=""))}
        if work.workflow:
            first = work.workflow.attempt_no == 1
            prompts["child_start" if first else "child_answer"] = work.model_prompt
            if first:
                return {"text": envelope("players", dict(DATA, players=""), "Who will play?")}
            return {"text": envelope("brief-review", DATA)}
        prompts["chat"] = work.model_prompt
        return {"text": "Stored answer"}
    return respond


def exercise(server, counts, root):
    prompts = {}
    server.execution.adapters = {"opencode": adapter(prompts)}
    scope = create(server, "Harbor")
    other = create(server, "Clock")
    post = lambda route, **kw: server.instance.request("POST", route, dict(scope, **kw))
    with patch("workbench.execution._now", return_value=STAMP):
        for letter in "AB":
            marker = "Harbor " + letter
            first = post(RUN_ROUTE, operation_id="report-" + letter, workflow_id=RESEARCH_ID,
                         base_revision=0, prompt=marker)
            for index in range(7):
                until(lambda: not server.execution.running)
                task = post(EVENTS_ROUTE, cursor=0, task_id=first["task_id"])["task"]
                if index == 6:
                    assert task["status"] == "completed", (index, task["status"], task["diagnostic"])
                    break
                assert task["status"] == "awaiting_answer", (index, task["status"], task["diagnostic"])
                post(RESUME_ROUTE, **{k:task[k] for k in _OWNER}, operation_id=f"step-{letter}-{index}",
                     prompt="c", checkpoint_id=task["gds"]["checkpoint"]["id"])
            post(RUN_ROUTE, operation_id="brief-" + letter, workflow_id="gds-create-game-brief",
                 base_revision=0, prompt=marker)
            until(lambda: not server.execution.running)
    anchor = post(project_chat.SEND_ROUTE, operation_id="seed", text="Anchor", main=True,
                  thread_id=None, base_revision=0)["turn"]["thread_id"]
    until(lambda: not server.execution.running)
    prompts.clear()
    items = post(catalog.LIST_ROUTE)["artifacts"]
    assert len(items) == 4 and len({i["filename"] for i in items}) == 2 and len({i["sha256"] for i in items}) == 4
    samples = {}
    for item in items:
        body = post(catalog.READ_ROUTE, version_id=item["version_id"])["artifact"]["markdown"]
        samples[next(k for k in ("Brief-A", "Brief-B", "Report-A", "Report-B") if k in body)] = {
            k:item[k] for k in ("filename", "version_id", "sha256")}
    assert len(samples) == 4
    baseline = dict(counts)

    def sync(expect, send):
        expect("reopened")
        assert baseline == counts and prompts == {}
        send({})
        expect("damage")
        until(lambda: not server.execution.running)
        assert set(prompts) == {"route", "child_start"}
        assert all("Brief-A" in v and "Brief-B" not in v for v in prompts.values())
        with server.project_index().project_transaction(**scope) as (db, _):
            assert db.execute("UPDATE executor_gds_candidate SET markdown=? WHERE candidate_id=?",
                              ("Damaged", samples["Report-B"]["version_id"])).rowcount == 1
        before = dict(counts)
        send({})
        expect("refused")
        assert counts == before
        send({})

    output = harness(server, "mentions", root / "profile", sync, script=Path(__file__).with_suffix(".cjs"),
                     samples=samples, downloads=str(root / "downloads"), other=other["project_id"],
                     harbor=scope["project_id"], anchor=anchor)
    until(lambda: not server.execution.running)
    assert set(prompts) == {"route", "child_start", "child_answer", "chat"}, list(prompts)
    assert "Brief-B" in prompts["child_answer"] and "Brief-A" not in prompts["child_answer"]
    assert "Report-A" in prompts["chat"] and "Report-B" not in prompts["chat"]
    assert counts["dispatches"] == baseline["dispatches"] + 4
    with server.project_index().project_observation(**scope) as (db, *_):
        for table in ("artifact_reuse", "handoff_confirmation", "artifact_publication"):
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (table,)).fetchone():
                assert not db.execute("SELECT 1 FROM " + table).fetchone()
    return dict(output, prompt_checks={"chat":"Report-A", "route":"Brief-A", "child_start":"Brief-A",
                "child_answer":"Brief-B"}, reopen_dispatches=0, stale_dispatches=0, dispatches=4,
                new_reuse_or_adoption_or_H1=0)


def main():
    run = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="mentions-edge-") as tmp:
        root = Path(tmp).resolve()
        (root / "private").mkdir()
        (root / "downloads").mkdir()
        with service(Workspace(root, run, root / "private/service.json"), counts) as server:
            results = exercise(server, counts, root)
    path = ROOT / "logs/local01/workflow-build/checks" / f"10.2-mentions-{run}.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    report = dict(story="10.2", run_id=run, finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Edge, paired loopback, Studio, HTTP, SQLite, file downloads", launcher_tested=False,
                  controlled="Synthetic same-second releases, damaged test report, native replies", model_calls=0,
                  result=results)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
