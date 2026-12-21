"""AD-6/8/9, ADR-0031/35/36. Paired Windows Edge and isolated synthetic model replies."""

from collections import Counter
from datetime import datetime, timezone
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Timer
from uuid import uuid4

from workbench import artifact_catalog, brief_progress, ux_progress
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.gds_registry import GDSRegistry
from workbench.gdd_focus import ROLE as FOCUS_ROLE
from workbench.tests.test_gdd_focus import reply as focus_reply
from workbench.gds_stage_sequence import native_steps
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service, snapshot
from workbench.tests.test_guide_brief import DATA, envelope, review
from workbench.tests.test_guided_design import DRAFT
from workbench.tests.pillar_fixtures import insufficient
from workbench.tests.test_gds_execution import native_text


PLOT = "盟友背叛改变核心体验中的承诺与代价取舍。"
NARRATIVE = "gds-create-narrative"
OUTCOME = "Turning the dial opens the door."
GAME = DRAFT.replace("Turn a dial.", "Turn a dial.\n" + OUTCOME)


def run_sample(server, counts, *, trigger_only):
    calls, roots, branches, briefs = [], [], {}, {}

    def respond(work, _):
        run = work.workflow
        role = run.workflow.id if run else work.task["role"]
        task = work.task["task_id"]
        calls.append(role)
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + task)
        work.before_send(running=True)
        if role == FOCUS_ROLE:
            assert ("Other dial." in work.model_prompt) != (PLOT in work.model_prompt)
            return focus_reply("Turn a dial.", 2 if "Other dial." in work.model_prompt else 1)
        if work.pillars:
            return {"text": json.dumps(insufficient())}
        if work.mechanics:
            ref = dict(source_id=work.mechanics.source_id, line=5, quote="Turn a dial.")
            fact = dict(id="turn", kind="trigger", status="explicit", detail=None, quantity_id=None,
                        depends_on=[], source_refs=[ref])
            outcome = dict(fact, id="open", kind="result", depends_on=["turn"],
                           source_refs=[dict(ref, line=6, quote=OUTCOME)])
            mechanism = dict(id="dial", title="Turn a dial", facts=[fact] if trigger_only else [fact, outcome])
            return {"text": json.dumps(dict(mechanisms=[mechanism], quantities=[]))}
        if work.design_flow:
            guide = work.design_flow.creator_context["guide"]
            target = guide["target"]
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                    workflow_id=target, mode="draft" if target == "gds-gdd" else "create",
                    source_id=guide.get("draft", {}).get("source_id", "")))}
        if role == brief_progress.ID:
            data = briefs.setdefault(task, dict(DATA, scope="One room" if not briefs else "Two rooms"))
            if work.prompt == "采纳简报":
                return {"text": envelope(brief_progress.REVIEW, data, "", state="completed", stage_output="")}
            return {"text": envelope(brief_progress.REVIEW, data)}
        if role == "gds-gdd":
            assert run.selected_brief == review(DATA)
            roots.append(task)
            body = (DRAFT if trigger_only else GAME) + ("\n## Narrative\n" + PLOT if len(roots) == 1 else "\nOther dial.")
            output = json.loads(native_text("completed", run.steps[0], artifacts=run.filenames)["text"])
            next(i for i in output["artifacts"] if i["name"] == "gdd.md")["markdown"] = body
            return {"text": json.dumps(output)}
        assert role in ("gds-ux", NARRATIVE)
        assert branches.setdefault(role, task) == task
        assert PLOT in run.documents[0].text and "Other dial." not in work.model_prompt
        step = run.steps[-1]
        finish = run.completion_step(work.prompt)
        if role == NARRATIVE:
            choices = ["Exit workflow"] if step == native_steps(role)[-1] else ["C"]
            data = json.loads((native_text("completed", step, artifacts=run.filenames) if finish else
                               native_text("awaiting_answer", step, question=f"Plot {run.attempt_no}?", choices=choices)
                               )["text"])
            data["stage_output"] = "" if finish or choices == ["Exit workflow"] else f"Dial story {run.attempt_no}."
            return {"text": json.dumps(data)}
        assert run.mode == ux_progress.MODE
        if finish:
            return native_text("completed", step, artifacts=run.filenames)
        # Supply native answer choices so this fixture tests the UX workflow itself.
        options = {"actions": ["Rotate dial", "Tap a mark"], "hierarchy": ["Show time first", "Show goal first"],
                   "states": ["Disable while rotating", "Allow cancellation"],
                   "feedback": ["Flash when locked", "Play a chime"]}
        data = json.loads(native_text("awaiting_answer", step, question=f"Check {step}?")["text"])
        data["answer_options"] = [dict(step=step, answers=options[step], recommended=1)]
        return {"text": json.dumps(data)}

    api = server.instance
    server.execution.adapters = {"opencode": respond}
    server.execution.gds = GDSRegistry()
    server.execution.login.status = lambda: {"workspace_id": server.workspace.id, "status": "unknown"}
    project = api.request("POST", PROJECTS_ROUTE, dict(name="Harbor", skip_research=True))["project"]
    scope = dict(name="Harbor", project_id=project["id"])
    ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    file = server.workspace.path / "pair.html"
    file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
    browser = dict(bootstrap=file.as_uri(), project=project["id"], plot=PLOT, labels=ux_progress.LABELS, triggerOnly=trigger_only)
    # Pause only the test driver at each boundary. No monitoring endpoint or production state changes.
    measurements = {}
    with subprocess.Popen(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as run:
        timer = Timer(170, run.kill)
        timer.start()
        try:
            print(json.dumps(browser), file=run.stdin, flush=True)
            for phase in (() if trigger_only else ("before", "after")):
                if run.stdout.readline().strip() != phase:
                    raise AssertionError(phase + " " + run.stderr.read()[-2800:] + str(calls))
                state = snapshot(server, [scope], counts)
                state["counts"]["adapter_requests"] = len(calls)
                measurements[phase] = state
                print(state["projects"]["Harbor"]["cursor"], file=run.stdin, flush=True)
            stdout, stderr = run.communicate()
            if run.returncode:
                raise AssertionError(stderr[-2800:] + " " + str(calls))
        finally:
            timer.cancel()
            timer.join()
    assert server.browser_sessions.used(ticket)
    view = json.loads(stdout)
    if trigger_only:
        assert calls.count("local01-extract-mechanics") == 1
        assert view["ready"] is False and view["issues"] == [{"code": "core_action_missing"}]
        return dict(browser=view, counts=dict(counts), controlled_requests=dict(Counter(calls)))
    before, after = measurements.values()
    assert set(before["counts"]) == {"dispatches", "publication_hooks", "result_writes", "adapter_requests"}
    delta = {key: after["counts"][key] - value for key, value in before["counts"].items()}
    assert before == after and not any(delta.values()) and view["restoreRequests"] == 0
    for phase, state in measurements.items():
        assert state["projects"]["Harbor"]["cursor"] == view[phase]["cursor"]
        assert view[phase]["task"] == branches["gds-ux"] and view[phase]["plot"]["task"] == branches[NARRATIVE]
    view["restoreDispatches"] = delta["dispatches"]
    items = api.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]
    assert len(items) == 11
    originals = {}
    for item in items:
        key = item["version_id"]
        original = api.request("POST", artifact_catalog.READ_ROUTE, dict(**scope, version_id=key))["artifact"]
        assert item["sha256"] == original["sha256"]
        lineage = original["lineage"]
        members = {m["native_name"] for m in lineage["members"]}
        sources = [s["version_id"] for s in lineage["sources"]]
        if item["task_id"] in roots:
            assert sources == [view["brief"]] and members == {"gdd.md", "epics.md", "decision-log.md"}
        elif item["task_id"] in branches.values():
            assert lineage["gdd_version_id"] == view["draft"] and view["draft"] in sources
            assert set(sources) == {i["version_id"] for i in items if i["task_id"] == roots[0]}
            assert members == ({"DESIGN.md", "EXPERIENCE.md"} if item["workflow_id"] == "gds-ux"
                               else {"narrative-design.md"})
        else:
            assert original["markdown"] == review(briefs[item["task_id"]])
        assert all(m["group_id"] == item["result_id"] for m in lineage["members"])
        originals[key] = dict(name=item["native_name"], sha256=item["sha256"], group=item["result_id"],
                              task=item["task_id"], sources=sources)
    assert originals[view["brief"]]["task"] == next(iter(briefs))
    assert originals[view["draft"]]["task"] == roots[0]
    for kind in ("brief", "draft"):
        for name in ("original", "alternate", "returned"):
            pin = view[name][kind]
            assert pin["sha256"] == originals[pin["version_id"]]["sha256"]
            assert (pin["version_id"] == view[kind]) == (name != "alternate")
    for key in ("dispatches", "publication_hooks", "result_writes"):
        assert counts[key] == len(calls), (key, counts, Counter(calls))
    assert calls.count("local01-extract-mechanics") == 2
    reviews = calls.count("local01-review-pillars")
    assert reviews == 2
    analyses = calls.count(FOCUS_ROLE)
    assert analyses == 2
    assert len(calls) - calls.count("local01-extract-mechanics") - reviews - analyses == 29
    return dict(browser=view, originals=originals, counts=dict(counts), controlled_requests=dict(Counter(calls)),
                prior_dispatches=len(calls) - reviews - analyses, pillar_dispatches=reviews, prototype_dispatches=analyses,
                reload={**measurements, "delta": delta})


def main(trigger_only=False):
    run = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="guided-design-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with service(Workspace(root, run, private / "service.json"), counts) as server:
            evidence = run_sample(server, counts, trigger_only=trigger_only)
    output = ROOT / "logs/local01/workflow-build/checks" / f"8.2-edge-{run}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, trigger_only=trigger_only, story="8.2", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, pairing, Studio, service, SQLite, installed GDS manifests",
                  controlled="Synthetic projects, isolated login status, synthetic adapter and replies",
                  live_login_tested=False, external_search_requests=0,
                  live_model_requests=0, launcher_tested=False, **evidence)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--trigger-only", action="store_true", help="Confirm that an action without an outcome still needs review.")
    main(parser.parse_args().trigger_only)
