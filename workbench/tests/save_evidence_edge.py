"""Paired Edge, real loopback and SQLite, controlled adapter only (AD-6/8/10, ADR-0031/32/35)."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Timer
from uuid import uuid4

from workbench import artifact_catalog, artifact_revisions, save_evidence
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.execution import RUN_ROUTE
from workbench.gdd_focus import ROLE as FOCUS_ROLE
from workbench.tests.test_gdd_focus import reply as focus_reply
from workbench.mechanics_state import DISCARD_ROUTE
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.artifact_catalog_edge import ROOT, until
from workbench.tests.resume_edge import service
from workbench.tests.test_gds_execution import native_text
from workbench.tests.pillar_fixtures import insufficient
from workbench.tests.test_mechanics import GDD, native_result
from workbench.tests.test_rule_check_lineage import _TEXT


TEXT = GDD + "\n" + _TEXT


def sample(server, counts):
    sends = Counter()
    focus_sends = []
    # ADR-0045. Keep the linked review open until Edge acknowledges the in-progress UI.
    release = [Event(), Event(), Event()]

    def adapter(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.task["role"] == FOCUS_ROLE:
            focus_sends.append(work.task["task_id"])
            if len(focus_sends) == 3:
                assert release[2].wait(30)
            return focus_reply("背包最多放", len(focus_sends))
        if work.pillars:
            if len(focus_sends) in (1, 2):
                assert release[len(focus_sends) - 1].wait(30)
            return {"text": json.dumps(insufficient())}
        if work.mechanics:
            source = work.mechanics.source_id
            sends[source] += 1
            body = work.mechanics.document.text
            if "11 件" in body and sends[source] == 1:
                # Malformed JSON now starts automatic correction. A provider failure still offers manual retry.
                from workbench.native import NativeOutcome
                raise NativeOutcome("unavailable", "model_call_failed")
            limit = next(value for value in ("10", "11", "12", "13") if value + " 件" in body)
            value = json.dumps(native_result(source), ensure_ascii=False).replace("10 件", limit + " 件")
            return {"text":value}
        result = native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)
        if work.workflow.workflow.id == "gds-gdd":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "gdd.md")["markdown"] = TEXT
            result = {"text":json.dumps(data)}
        return result

    server.execution.adapters = {"opencode":adapter}
    api = server.instance
    project = api.request("POST", PROJECTS_ROUTE, dict(name="Harbor",skip_research=True))["project"]
    scope = dict(name="Harbor", project_id=project["id"])
    ticket = api.request("POST", TICKET_ROUTE, {"source":"launcher"})["ticket"]
    pair = server.workspace.path / "pair.html"
    pair.write_text(bootstrap_form(api.url, ticket), encoding="utf-8", newline="\n")
    browser = dict(bootstrap=pair.as_uri(), project=project["id"])

    def jobs():
        with server.project_index().project_observation(**scope) as (db, _, _, identity):
            return [{k:r[k] for k in ("event_id", "version_id", "source_id", "source_revision", "kind",
                "input_hash", "rule_hash", "state", "attempt", "dispatches", "result_id", "task_id")}
                    for r in save_evidence.rows(db, (server.workspace.id,identity))]

    def complete(n):
        until(lambda: len(items:=jobs()) == 3*n + (2 if n>1 else 0) and all(r["state"]=="completed" for r in items))
        return [r for r in jobs() if r["kind"] == "mechanics"][-1]

    def save(limit):
        items = api.request("POST",artifact_catalog.LIST_ROUTE,scope)["artifacts"]
        root, = [i for i in items if i["native_name"] == "gdd.md" and i["edition_head"] == i["version_id"]]
        body = dict(scope, **artifact_revisions._ref(root), operation_id="change-" + limit,
                    markdown=TEXT.replace("10 件",limit + " 件").replace("10 | 件",limit + " | 件"))
        return body

    def generate(op, workflow):
        body = dict(scope, operation_id=op, base_revision=0, workflow_id=workflow,prompt="Synthetic harbor")
        api.request("POST", RUN_ROUTE, body)
        until(lambda: not server.execution.running)
        return body

    history = {}
    def snapshot(phase):
        history[phase] = dict(jobs=jobs(), counts=dict(counts), native_sends=dict(sends))

    with subprocess.Popen(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as proc:
        timer = Timer(105, proc.kill)
        timer.start()
        try:
            def exchange(value, target):
                print(json.dumps(value), file=proc.stdin, flush=True)
                reply = proc.stdout.readline().strip()
                if reply != target:
                    raise AssertionError(target + " " + reply + proc.stderr.read()[-2400:] + str(counts))
            exchange(browser, "ready")
            generate("brief", "gds-create-game-brief")
            original = generate("design", "gds-gdd")
            initial = complete(1)
            snapshot("first")
            api.request("POST", RUN_ROUTE, original)
            snapshot("replay")
            assert history["first"] == history["replay"]
            exchange(initial, "review0")
            release[0].set()
            exchange({}, "review1")
            release[1].set()
            exchange({}, "auto-focus")
            release[2].set()
            exchange({}, "restore")
            from workbench import delivery_selection
            current = next(r for r in jobs() if r["kind"] == "mechanics" and r["version_id"] != initial["version_id"])
            api.request("POST", delivery_selection.CHANGE, dict(scope, generation=0, operation_id="restore-choice",
                        action="root", version_id=current["version_id"]))
            exchange({}, "edited")
            final = complete(2)
            snapshot("retry")
            exchange(final, "typing")
            api.request("POST",artifact_revisions.ROUTE,save("12"))
            exchange(complete(3), "closed")
            request = save("13")
            api.request("POST",artifact_revisions.ROUTE,request)
            last = complete(4)
            api.request("POST", DISCARD_ROUTE, dict(scope, task_id=last["task_id"], result_id=last["result_id"],
                        source_id=last["source_id"], fact_id="cap", operation_id="discard", reason="Synthetic edit"))
            until(lambda: len(items:=jobs()) == 15 and all(r["state"]=="completed" for r in items))
            snapshot("before")
            api.request("POST",artifact_revisions.ROUTE,request)
            print(json.dumps(last), file=proc.stdin, flush=True)
            output, error = proc.communicate()
            if proc.returncode:
                raise AssertionError(error[-2400:])
            view = json.loads(output)
        finally:
            for gate in release:
                gate.set()
            timer.cancel()
            timer.join()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    snapshot("after")
    assert history["before"] == history["after"]
    assert server.browser_sessions.used(ticket)
    rows = [j for j in history["after"]["jobs"] if j["kind"] != "pillars"]
    reviews = [j for j in history["after"]["jobs"] if j["kind"] == "pillars"]
    assert [j["dispatches"] for j in reviews] == [1] * 7
    assert len({j["input_hash"] for j in reviews}) == 7
    assert [j["version_id"] for j in reviews] == [initial["version_id"]] * 2 + [r["version_id"] for r in rows[1::2]] + [last["version_id"]]
    assert len({r["version_id"] for r in rows}) == 4 and len({r["event_id"] for r in rows}) == 8
    assert all(r["source_revision"] == 0 for r in rows)
    assert [r["dispatches"] for r in rows] == [1,1,1,2,1,1,1,1]
    assert len(set(focus_sends)) == len(focus_sends) == 3
    assert counts["dispatches"] == 7 + len(reviews) + len(focus_sends) and sum(sends.values()) == 5
    return dict(browser=view, measurements=history, reload_delta=0, replay_delta=0,
                prior_dispatches=counts["dispatches"] - len(reviews) - len(focus_sends),
                pillar_dispatches=len(reviews), prototype_dispatches=len(focus_sends))


def main():
    run = uuid4().hex
    with TemporaryDirectory(dir=ROOT / "logs", prefix="save-evidence-edge-") as tmp:
        root = Path(tmp).resolve()
        (root / "private").mkdir()
        counts = Counter()
        with service(Workspace(root,run,root/"private"/"service.json"),counts) as server:
            evidence = sample(server, counts)
    output = ROOT / "logs/local01/workflow-build/checks" / f"9.1-edge-{run}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, story="9.1", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, launcher ticket pairing, Studio, HTTP service, SQLite",
                  controlled="Synthetic GDD, isolated test service and native adapter",
                  live_login_tested=False, live_model_requests=0, launcher_tested=False, **evidence)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
