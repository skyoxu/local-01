"""AD-6/8, ADR-0031/35. Real Studio, isolated projects and a captured synthetic adapter."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import artifact_catalog, brief_progress, original_gdd
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.gds_registry import GDSRegistry
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service
from workbench.tests.test_guide_brief import DATA, envelope, review


def run(server):
    calls = []
    evidence = "Keep the dial, postpone the gallery."
    notes = "One room only"

    def respond(work, _):
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.design_flow:
            calls.append("route")
            source = work.design_flow.creator_context["original_gdd_analysis"]
            assert source["analysis"] == evidence and source["filename"] == "harbor.TXT"
            assert source["operation_id"] == calls[0]
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                            workflow_id=brief_progress.ID, mode="create", source_id=""))}
        if work.workflow:
            assert work.workflow.workflow.id == brief_progress.ID
            assert evidence in work.model_prompt and "private child" not in work.model_prompt
            if work.prompt == "采纳简报":
                calls.append("adopt")
                return {"text": envelope(brief_progress.REVIEW, DATA, "", state="completed", stage_output="")}
            calls.append("brief")
            assert "experiment" in work.output_schema["properties"]["concept"]["anyOf"][1]["properties"]["directions"]["items"]["required"]
            return {"text": envelope(brief_progress.REVIEW, DATA)}
        calls.append(work.task["operation_id"])
        guidance, data = work.model_prompt.rsplit("\n", 1)
        assert "preserve parent/child" in guidance and "@test" not in work.model_prompt
        payload = json.loads(data)
        assert payload["creator_attachment"]["text"] == "Harbor\n  Turn a dial\n  @test private child"
        assert payload["creator_message"] == original_gdd.COMMAND + "\n" + notes
        return {"text": evidence}

    server.execution.adapters = {"opencode": respond}
    server.execution.gds = GDSRegistry()
    api = server.instance
    projects = {}
    for name in ("Harbor", "Other"):
        project = api.request("POST", PROJECTS_ROUTE, {"name": name, "skip_research": True})["project"]
        projects[name] = dict(name=name, project_id=project["id"])
    ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    file = server.workspace.path / "pair.html"
    file.write_text(bootstrap_form(api.url, ticket), encoding="utf-8", newline="\n")
    sample = dict(bootstrap=file.as_uri(), reply=evidence, notes=notes, projects=projects)
    result = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, input=json.dumps(sample),
                            capture_output=True, timeout=95, encoding="utf-8")
    if result.returncode:
        raise AssertionError((result.stderr[-1900:], calls))
    assert server.browser_sessions.used(ticket)
    assert len(calls) == 4 and calls[1:] == ["route", "brief", "adopt"]
    items = api.request("POST", artifact_catalog.LIST_ROUTE, projects["Harbor"])["artifacts"]
    item, = [i for i in items if i["native_name"] == "brief.md"]
    original = api.request("POST", artifact_catalog.READ_ROUTE, dict(**projects["Harbor"], version_id=item["version_id"]))
    assert original["artifact"]["markdown"] == review()
    assert not api.request("POST", artifact_catalog.LIST_ROUTE, projects["Other"])["artifacts"]
    return dict(browser=json.loads(result.stdout), calls=len(calls), exact_brief=True, session_scoped=True)


def main():
    run_id = uuid4().hex
    with TemporaryDirectory(dir=ROOT / "logs", prefix="original-gdd-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with service(Workspace(root, run_id, private / "service.json"), Counter()) as server:
            result = run(server)
    evidence = dict(run_id=run_id, finished_utc=datetime.now(timezone.utc).isoformat(),
                    real="Edge, ticket pairing, service, SQLite, GDS manifest and local draft skill",
                    controlled="Synthetic TXT, controlled adapter and replies", live_model_requests=0, **result)
    path = ROOT / "logs/local01/verification" / f"original-gdd-{run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
