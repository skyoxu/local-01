"""10.1, AD-6/8/10 and ADR-0031/35. Real paired Edge and loopback service with synthetic native replies."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Timer
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog, artifact_revisions, project_chat, save_evidence
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import RUN_ROUTE
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.projects import DATABASE
from workbench.tests.artifact_catalog_edge import ROOT, controlled_fork, until
from workbench.tests.resume_edge import service, snapshot
from workbench.tests.save_evidence_edge import TEXT, insufficient, native_result, native_text
from workbench.tests.test_guided_design import DRAFT


def harness(server, suite, profile, exercise, *, script=None, **data):
    ticket = server.instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    pair = server.workspace.path / "pair.html"
    pair.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
    with subprocess.Popen(["node", str(script or Path(__file__).with_suffix(".cjs"))], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as proc:
        timer = Timer(116, proc.kill)
        timer.start()
        try:
            def send(payload):
                print(json.dumps(payload), file=proc.stdin, flush=True)

            # ADR-0035/53. A long Edge exercise may outlive its single-use launch ticket.
            pairing_checked = False

            def expect(stage, *, check_pairing=False):
                nonlocal pairing_checked
                phase = proc.stdout.readline().strip()
                if phase != stage:
                    proc.wait(timeout=12)
                    raise AssertionError(f"{suite}/{stage} got {phase}: {proc.stderr.read()[-2400:]}")

                if check_pairing:
                    assert server.browser_sessions.used(ticket)
                    pairing_checked = True

            send(dict(stage=suite, bootstrap=pair.as_uri(), profile=str(profile), **data))
            exercise(expect, send)
            stdout, stderr = proc.communicate(timeout=50)
            if proc.returncode:
                raise AssertionError(stderr[-2400:])
            if not pairing_checked:
                assert server.browser_sessions.used(ticket)
            return json.loads(stdout)
        finally:
            timer.cancel()
            timer.join()
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def create(server, name):
    project = server.instance.request("POST", PROJECTS_ROUTE, dict(name=name, start_research=True))["project"]
    return dict(name=name, project_id=project["id"])


def seed(server, scope):
    def send(op, text, **fields):
        body = dict(scope, operation_id=op, text=text, thread_id=fields.pop("thread", None), base_revision=0, **fields)
        row = server.instance.request("POST", project_chat.SEND_ROUTE, body)["turn"]
        until(lambda: not server.execution.running)
        return row["thread_id"]

    main = send("seed-A", "Anchor", main=True)
    send("topic", "Public scope", thread=main, previous_operation="seed-A", main=True, kind="research")
    send("after", "Later text", thread=main, previous_operation="topic", main=True)
    return main


def navigation(server, counts, profile):
    def prepare(expect, send):
        expect("removed")
        root = server.project_index().workspace
        assert (root / "Sample" / DATABASE).is_file()
        assert not server.project_index().scan(visible_only=True)
        first = create(server, "Harbor")
        main = seed(server, first)
        second = create(server, "Clock")
        server.instance.request("POST", project_chat.SEND_ROUTE,
                                dict(second, thread_id=None, operation_id="other", text="Recent", base_revision=0, main=True))
        until(lambda: not server.execution.running)
        send(dict(main=main))
        expect("forked")
        with server.project_index().project_observation(**first) as (db, *_):
            branch, = db.execute("SELECT thread_id, title, anchor_operation FROM project_chat_branch").fetchall()
        assert branch["title"] == "分支-Original" and branch["anchor_operation"] == "seed-A"
        saved = server.instance.request("POST", project_chat.HISTORY_ROUTE, dict(first, thread_id=branch["thread_id"]))
        assert [r["operation_id"] for r in saved["turns"]] == ["seed-A"] and not saved["skills"]
        assert not saved["native_task"] and saved["turns"][0]["inherited"]
        send({})
    with patch("workbench.opencode_fork.fork", controlled_fork):
        return harness(server, "navigation", profile, prepare)


def evidence(server, counts, profile):
    scope = create(server, "Harbor")
    seed(server, scope)
    gate = Event()

    def respond(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        counts["native_sends"] += 1
        if work.pillars:
            return {"text": json.dumps(insufficient())}
        if work.mechanics:
            assert gate.wait(30)
            return {"text": json.dumps(native_result(work.mechanics.source_id))}
        result = native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)
        if work.workflow.workflow.id == "gds-gdd":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "gdd.md")["markdown"] = TEXT + "\n" + DRAFT
            result = {"text": json.dumps(data)}
        return result

    server.execution.adapters = {"opencode": respond}
    post = lambda route, body: server.instance.request("POST", route, body)

    def rows():
        with server.project_index().project_observation(**scope) as (db, _, _, identity):
            return [dict(r) for r in save_evidence.rows(db, (server.workspace.id, identity))]

    def prepare(expect, send):
        expect("idle")
        for op, workflow in (("brief","gds-create-game-brief"), ("gdd","gds-gdd")):
            post(RUN_ROUTE, dict(scope, operation_id=op, base_revision=0, workflow_id=workflow, prompt="Synthetic"))
            if op == "brief":
                until(lambda: not server.execution.running)
        until(lambda: any(r["kind"] == "mechanics" and r["state"] == "running" for r in rows()))
        root, = [r for r in post(artifact_catalog.LIST_ROUTE,scope)["artifacts"] if r["native_name"] == "gdd.md"]
        send(dict(version=root["version_id"]))
        expect("active")
        # Existing CLI selections still resume in Studio, even while prerequisites need attention.
        from workbench import delivery_selection
        post(delivery_selection.CHANGE, dict(scope, operation_id="original-choice", generation=0,
                                              action="root", version_id=root["version_id"]))
        gate.set()
        until(lambda: len(rows()) == 3 and all(r["state"] == "completed" for r in rows()))
        send({})
        for i, phase in enumerate(("typing","closed"), 2):
            expect(phase)
            body = dict(scope, **artifact_revisions._ref(root), operation_id=phase, markdown=TEXT + "\n" + DRAFT + "\n" + phase)
            saved = post(artifact_revisions.ROUTE,body)["artifact"]
            until(lambda: len(rows()) == 3*i and all(r["state"] == "completed" for r in rows()))
            send(dict(version=saved["version_id"]))
        assert len({r["source_id"] for r in rows()}) == 3
        assert {r["source_revision"] for r in rows()} == {0}
    try:
        return harness(server, "evidence", profile, prepare)
    finally:
        gate.set()


def streams(server, counts, profile):
    scope = create(server, "Harbor")
    main = seed(server, scope)
    other = create(server, "Clock")
    release, second = Event(), Event()
    sends = Counter()

    def respond(work, _):
        kind = next(key for key in ("Before", "Child", "Main") if key + " sample" in work.prompt)
        counts["adapter_requests"] += 1
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        if kind == "Before" and not work.task["run"]["generation"]:
            assert work.stop.wait(30)
            work.check_stop()
        work.before_send(running=True)
        sends[kind] += 1
        counts["native_sends"] += 1
        if kind != "Before":
            work.reply_delta(kind + " part one")
            assert second.wait(35)
            work.reply_delta(" and two")
            assert release.wait(30) if kind == "Main" else work.stop.wait(30)
        return {"text": kind + " final"}

    server.execution.adapters = {"opencode":respond}
    receipts = {}
    before = {}

    def read(phase):
        history = server.instance.request("POST", project_chat.HISTORY_ROUTE, scope)
        child = next(r for r in history["turns"] if r["operation_id"] == "topic")["discussion"][-1]
        root = history["turns"][-1]
        pair = {}
        for key, row in (("main",root),("child",child)):
            card = row["task"]
            pair[key] = dict(task=card["task_id"], operation=card["operation_id"], status=card["status"],
                             generation=card["run"]["generation"], diagnostic=card.get("diagnostic"),
                             checkpoint=(card["run"].get("stop_checkpoint") or {}).get("cursor"))
        assert root["task"]["session_id"] != child["task"]["session_id"]
        assert pair["main"]["task"] != pair["child"]["task"]
        receipts[phase] = pair
        return pair

    def prepare(expect, send):
        expect("first")
        pair = read("first")
        assert all(item["status"] == "running" for item in pair.values())
        second.set()
        send(pair)
        expect("stopped")
        paused = read("stopped")
        assert paused["main"] == pair["main"] and paused["child"]["diagnostic"] == "stopped_outcome_unknown"
        assert paused["child"]["checkpoint"] and paused["child"]["operation"] == pair["child"]["operation"]
        send({})
        expect("recovered")
        recovered = read("recovered")
        assert recovered["main"] == pair["main"] and recovered["child"]["status"] == "completed"
        release.set()
        send({})
        expect("unsent")
        unsent = read("unsent")
        assert unsent["main"]["status"] == "completed" and unsent["child"]["diagnostic"] == "dispatch_not_sent"
        assert sends == {"Main":1,"Child":1}
        send(unsent)
        expect("restore")
        until(lambda: not server.execution.running)
        final = read("final")
        assert final["main"] == unsent["main"]
        assert final["child"]["status"] == "completed" and final["child"]["generation"] == 1
        assert final["child"]["operation"] == unsent["child"]["operation"]
        assert sends == {"Main":1,"Child":1,"Before":1}
        before.update(snapshot(server,[scope],counts))
        send({})

    try:
        view = harness(server, "streams", profile, prepare, main=main, other=other["project_id"])
    finally:
        release.set()
        second.set()
    assert snapshot(server,[scope],counts) == before
    return dict(view=view, receipts=receipts, sends=dict(sends), baseline=before, project=scope, main=main)


def run(name):
    run_id = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs",prefix="studio-workflow-") as temp:
        root = Path(temp).resolve()
        (root / "private").mkdir()
        profile = root / "private" / "edge"
        workspace = Workspace(root,run_id,root / "private" / "service.json")
        with service(workspace,counts) as server:
            instance, port = server.instance.instance_id, server.server_port
            result = {"navigation":navigation,"evidence":evidence,"streams":streams}[name](server,counts,profile)
        if name == "streams":
            with service(workspace,counts,port) as server:
                assert instance != server.instance.instance_id
                result["restart"] = harness(server,"restart",profile,lambda *_:None,main=result["main"])
                assert snapshot(server,[result["project"]],counts) == result["baseline"]
                result["recovery_delta"] = {field:0 for field in counts}
    path = ROOT / "logs/local01/workflow-build/checks" / f"10.1-{name}-{run_id}.json"
    path.parent.mkdir(exist_ok=True,parents=True)
    report = dict(run_id=run_id, story="10.1", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, ticket pairing, Studio, HTTP, SQLite", controlled="Synthetic inputs, native adapter and fork",
                  live_model_requests=0, launcher_tested=False, counts=dict(counts), result=result)
    path.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(path.relative_to(ROOT), flush=True)


if __name__ == "__main__":
    for suite in sys.argv[1:] or ("navigation","evidence","streams"):
        run(suite)
