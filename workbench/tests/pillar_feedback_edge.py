"""AD-8/10, ADR-0031/32/35. Paired Windows Edge with a synthetic, isolated service."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Timer
from uuid import uuid4

from workbench import artifact_catalog, handoff_review, mechanics_state, save_evidence
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.intake import INTAKE_ROUTE, IntakeContent, IntakeSubmission
from workbench.tests import pillar_fixtures
from workbench.tests.resume_edge import ROOT, service, until
from workbench.tests.test_handoff_combination import DIRECTION, RULES, extraction
from workbench.tests.test_pillar_feedback import response


def exercise(server, counts):
    sent = []
    def adapter(work, directory):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.mechanics:
            return {"text":json.dumps(extraction(work.mechanics.source_id))}
        assert work.pillars and work.pillars.event
        sent.append(work.pillars.binding)
        return {"text":json.dumps(response() if len(sent) > 1 else {})}

    server.execution.adapters = {"opencode": adapter}
    api = server.instance
    project = api.request("POST", PROJECTS_ROUTE, dict(name="Harbor", skip_research=True))["project"]
    scope = dict(name="Harbor", project_id=project["id"])

    def post(route, **fields):
        return api.request("POST", route, dict(scope, **fields))

    def jobs():
        with server.project_index().project_observation(**scope) as (db, _, _, identity):
            return [{k:r[k] for k in ("kind","source_id","source_revision","version_id","event_id","input_hash",
                     "rule_hash","state","diagnostic","dispatches","task_id","result_id","attempt")}
                    for r in save_evidence.rows(db, (server.workspace.id, identity))]

    text = pillar_fixtures.GDD + RULES.split("\n", 1)[1] + DIRECTION
    save = IntakeSubmission("save", 0, IntakeContent.txt("Harbor.txt", text.encode())).payload(**scope)
    original = api.request("POST", INTAKE_ROUTE, save)
    until(lambda: len(rows:=jobs()) == 3 and rows[-1]["state"] == "failed")
    failed = jobs()
    _, mechanics, review = failed
    assert review["diagnostic"] == "invalid_pillar_result"
    scope_for_review = dict(source_id=mechanics["source_id"], source_revision=mechanics["source_revision"],
                            mechanics_result_id=mechanics["result_id"], mechanic_ids=["flip"])
    def check(**fields):
        return post(handoff_review.ROUTE, **scope_for_review, **fields)["combination"]
    assert [b["code"] for b in check()["blockers"]] == ["pillar_review_required"]
    ticket = api.request("POST", TICKET_ROUTE, {"source":"launcher"})["ticket"]
    file = server.workspace.path / "pair.html"
    file.write_text(bootstrap_form(api.url, ticket), encoding="utf-8", newline="\n")
    history = {}

    def snapshot(phase):
        history[phase] = dict(jobs=jobs(), counts=dict(counts), reviews=list(sent))

    def advice(phase, expected):
        result = check(pillar_result_id=jobs()[-1]["result_id"])
        assert result["ready_for_review"] and not result["blockers"], result["blockers"]
        receipts = result["pillars"]["dispositions"]
        assert [d["choice"] for d in receipts] == expected
        history[phase].update(mandatory_blockers=len(result["blockers"]), choices=expected)

    snapshot("failed")
    with subprocess.Popen(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as proc:
        timer = Timer(110, proc.kill)
        timer.start()
        try:
            def exchange(value, expected):
                print(json.dumps(value), file=proc.stdin, flush=True)
                actual = proc.stdout.readline().strip()
                if actual != expected:
                    raise AssertionError(expected + " " + actual + " " + proc.stderr.read()[-2500:] + str(counts))

            exchange(dict(bootstrap=file.as_uri(), review=review), "refreshed")
            assert api.request("POST", INTAKE_ROUTE, save) == original
            snapshot("replay")
            assert history["failed"] == history["replay"]
            exchange({}, "retried")
            snapshot("retried")
            assert len(sent) == 2 and sent[0] == sent[1]
            assert jobs()[:2] == failed[:2]
            advice("retried", [])
            exchange({}, "decided")
            snapshot("decided")
            advice("decided", ["retain_tension","adopt","reject"])
            assert jobs() == history["retried"]["jobs"] and len(sent) == 2
            discard = dict(task_id=mechanics["task_id"], operation_id="discard", result_id=mechanics["result_id"],
                           source_id=mechanics["source_id"], fact_id="route", reason="Remove this clue requirement.")
            decision = post(mechanics_state.DISCARD_ROUTE, **discard)
            assert decision == post(mechanics_state.DISCARD_ROUTE, **discard)
            until(lambda: len(rows:=jobs()) == 4 and rows[-1]["state"] == "completed")
            assert len(sent) == 3 and sent[2]["input_hash"] != sent[1]["input_hash"]
            snapshot("revised")
            output, errors = proc.communicate(json.dumps(jobs()[-1]) + "\n")
            if proc.returncode:
                raise AssertionError(errors[-2500:])
            view = json.loads(output)
        finally:
            timer.cancel()
            timer.join()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    snapshot("reopened")
    assert history["revised"] == history["reopened"]
    assert server.browser_sessions.used(ticket)
    items = post(artifact_catalog.LIST_ROUTE)["artifacts"]
    assert len(items) == 1 and items[0]["version_id"] == mechanics["version_id"]
    assert post(artifact_catalog.READ_ROUTE,version_id=mechanics["version_id"])["artifact"]["markdown"] == text
    assert [j["dispatches"] for j in jobs()] == [1,1,2,1] and counts["dispatches"] == 4
    return dict(browser=view, measurements=history, unchanged_original=True, original_count=1,
                replay_delta=0, reopen_delta=0, decision_dispatch_delta=0, mandatory_advice_blockers=0)


def main():
    run = uuid4().hex
    with TemporaryDirectory(dir=ROOT / "logs", prefix="pillar-feedback-edge-") as tmp:
        root = Path(tmp).resolve()
        (root / "private").mkdir()
        counts = Counter()
        with service(Workspace(root,run,root/"private"/"service.json"),counts) as server:
            evidence = exercise(server, counts)
    output = ROOT / "logs/local01/workflow-build/checks" / f"9.2-edge-{run}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, story="9.2", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, launcher ticket pairing, Studio, HTTP service, SQLite",
                  controlled="Synthetic GDD, isolated service, failing then successful native adapter",
                  live_login_tested=False, live_model_requests=0, launcher_tested=False, **evidence)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
