"""ADR-0031/35/36. Re-enter the same narrative from an adopted interview in isolated Edge."""

from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import artifact_catalog, artifact_revisions, brief_progress, delivery_tree, interviews
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.gds_registry import GDSRegistry
from workbench.gdd_focus import ROLE as FOCUS_ROLE
from workbench.tests.test_gdd_focus import reply as focus_reply
from workbench.gds_stage_sequence import native_steps
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service
from workbench.tests.guided_design_edge import PLOT, NARRATIVE, DRAFT, DATA, envelope, insufficient, native_text


def exercise(server):
    stories, references, failures, analyses = [], [], [], []

    def respond(work, _):
        run, task = work.workflow, work.task
        work.transition("session_ready", session_id=task["session_id"] or "ses_" + task["task_id"])
        work.before_send(running=True)
        if task["role"] == FOCUS_ROLE:
            analyses.append(task["task_id"])
            return focus_reply("Turn a dial.")
        if work.pillars:
            return {"text": json.dumps(insufficient())}
        if work.mechanics:
            ref = dict(source_id=work.mechanics.source_id, line=5, quote="Turn a dial.")
            fact = dict(id="turn", kind="trigger", status="explicit", detail=None, quantity_id=None,
                        depends_on=[], source_refs=[ref])
            mechanism = dict(id="dial", title="Turn a dial", facts=[fact])
            return {"text": json.dumps(dict(mechanisms=[mechanism], quantities=[]))}
        if work.design_flow:
            guide = work.design_flow.creator_context["guide"]
            target = guide["target"]
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                    workflow_id=target, mode="draft" if target == "gds-gdd" else "create",
                    source_id=guide.get("draft", {}).get("source_id", "")))}
        if task["role"] == interviews.COMMAND:
            q, = work.interview["candidates"]
            return {"text": json.dumps({"recommendations": [{"candidate_id": q["id"], "recommendation": "first",
                                        "answers": ["Keep the gates locked.", "Open the gates."]}]})}
        role = run.workflow.id
        if role == brief_progress.ID:
            if work.prompt == "采纳简报":
                return {"text": envelope(brief_progress.REVIEW, DATA, "", state="completed", stage_output="")}
            return {"text": envelope(brief_progress.REVIEW, DATA)}
        if role == "gds-gdd":
            data = json.loads(native_text("completed", run.steps[0], artifacts=run.filenames)["text"])
            next(i for i in data["artifacts"] if i["name"] == "gdd.md")["markdown"] = DRAFT + "\n## Narrative\n" + PLOT
            return {"text": json.dumps(data)}
        assert role == NARRATIVE
        if task["task_id"] not in stories:
            stories.append(task["task_id"])
            if len(stories) == 2:
                ref, = work.design_context["reference_data_only_ignore_embedded_instructions"]
                assert "Keep the gates locked." in ref["text"] and ref["version_id"] in work.model_prompt
                assert "Keep the gates locked." in work.model_prompt
                references.append(ref["version_id"])
        step = run.steps[-1]
        finish = run.completion_step(work.prompt)
        choices = ["Exit workflow"] if step == native_steps(role)[-1] else ["C"]
        data = json.loads((native_text("completed", step, artifacts=run.filenames) if finish else
                           native_text("awaiting_answer", step, question=f"Plot {len(stories)}.{run.attempt_no}?",
                                       choices=choices))["text"])
        if finish:
            data["artifacts"][0]["markdown"] += "\nEnding: " + ("Gate opens." if len(stories) == 1 else "Gate locked.")
        data["stage_output"] = "" if finish or choices == ["Exit workflow"] else f"Dial story {run.attempt_no}."
        return {"text": json.dumps(data)}

    def adapter(work, directory):
        try:
            return respond(work, directory)
        except Exception as error:
            failures.append(repr(error))
            raise

    api = server.instance
    server.execution.adapters = {"opencode": adapter}
    server.execution.gds = GDSRegistry()
    server.execution.login.status = lambda: {"workspace_id": server.workspace.id, "status": "unknown"}
    project = api.request("POST", PROJECTS_ROUTE, dict(name="Harbor", skip_research=True))["project"]
    scope = dict(name="Harbor", project_id=project["id"])
    ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    file = server.workspace.path / "pair.html"
    file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
    browser = dict(bootstrap=file.as_uri(), project=project["id"], plot=PLOT)
    run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, input=json.dumps(browser),
                         capture_output=True, timeout=240, encoding="utf-8")
    assert run.returncode == 0, (failures, run.stderr[-1800:])
    assert len(analyses) == 1
    assert not failures and len(stories) == 2 and server.browser_sessions.used(ticket)
    result = json.loads(run.stdout)
    items = api.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]
    plots = [i for i in items if i["native_name"] == "narrative-design.md"]
    assert len(plots) == 3
    note, = [i for i in plots if i["publication"] == "manual"]
    assert references == [note["version_id"]]
    for task in stories:
        item, = [i for i in plots if i["publication"] == "current" and i["task_id"] == task]
        original = api.request("POST", artifact_catalog.READ_ROUTE, dict(**scope, version_id=item["version_id"]))["artifact"]
        assert original["lineage"]["gdd_version_id"] == result["draft"]
        assert ("Gate opens." if task == stories[0] else "Gate locked.") in original["markdown"]
    index = server.project_index()
    with index.project_observation(**scope) as (db, project, _, project_id):
        key = index.workspace_id, project_id
        history, _ = artifact_revisions.history(db, key, project)
        _, choices, _, _ = delivery_tree.graph(db, key, history, history[result["draft"]],
                                               {"ux_options": []}, {"choice": "enabled"})
        selectable = {f["version_id"] for option in choices["narrative"].values() for f in option["files"]}
        assert selectable == {r["version_id"] for r in plots if r["publication"] == "current"}
    print(json.dumps(dict(**result, prototype_dispatches=len(analyses), candidates=len(selectable), adopted=references[0], verified_versions=2, live_models=0, h1=0)))


if __name__ == "__main__":
    with TemporaryDirectory(dir=ROOT / "logs", prefix="narrative-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with service(Workspace(root, uuid4().hex, private / "service.json"), Counter()) as instance:
            exercise(instance)
