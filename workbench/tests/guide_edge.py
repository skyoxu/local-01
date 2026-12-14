"""AD-6/8/9, ADR-0031/35. Paired Windows Edge and isolated synthetic model replies."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import sleep
from uuid import uuid4

from workbench import artifact_catalog, brief_progress, opencode_research, project_chat
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.gds_registry import GDSRegistry
from workbench.gds_research import RESEARCH_ID
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.opencode_native import NativeHTTPError
from workbench.tests.resume_edge import ROOT, service
from workbench.tests.test_guide_brief import DATA, envelope, review
from workbench.tests.test_guide_sources import TOPIC, REPORT, URL, research_result


def run_sample(server, counts):
    seen, leads = set(), []
    calls, queries = [], []

    class SearchTransport:
        def request(self, method, path, body=None, **kwargs):
            if method == "GET":
                assert path == "/api/websearch/provider" and body is None
                return [{"id": opencode_research.PROVIDER}]
            assert (method, path) == ("POST", "/api/websearch")
            assert set(body) == {"providerID", "query"} and body["providerID"] == opencode_research.PROVIDER
            assert TOPIC in body["query"] and "PRIVATE" not in body["query"] and "Explore unrelated" not in body["query"]
            queries.append(body)
            return {"providerID": body["providerID"], "results": [{"url": URL, "title": TOPIC, "content": REPORT}]}

    def respond(work, _):
        role = work.workflow.workflow.id if work.workflow else work.task["role"]
        calls.append((work.store.name, role, work.task["task_id"]))
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        if role == RESEARCH_ID and work.workflow.research_search:
            sources = opencode_research.collect_public_sources(
                SearchTransport(), work.workflow, work.stop, NativeHTTPError, before_search=work.before_send)
            assert [entry["url"] for entry in sources] == [URL]
        else:
            work.before_send(running=True)
        if work.design_flow:
            assert work.design_flow.creator_context["guide"]["target"] == brief_progress.ID
            assert "Explore unrelated" not in work.model_prompt
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                            workflow_id=brief_progress.ID, mode="create", source_id=""))}
        if not work.workflow:
            return {"text": "Talk only " + work.prompt, "messages": [
                {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}
        if role == RESEARCH_ID:
            assert work.workflow.initial_prompt == TOPIC and work.design_context is None
            assert "PRIVATE" not in work.model_prompt and "Explore unrelated" not in work.model_prompt
            seen.add(work.task["session_id"])
            return research_result(work)
        assert role == brief_progress.ID and work.workflow.mode == "guided"
        assert "Explore unrelated" not in work.model_prompt
        assert "One idea only" not in work.model_prompt
        if work.store.name == "Harbor":
            assert "Tide clocks control the locks" in work.model_prompt
        else:
            assert "Tide clocks control the locks" not in work.model_prompt
        step = work.workflow.attempt_no
        if step == 1:
            if work.store.name == "Harbor":
                work.reply_delta('{"question":"Who plays')
                sleep(1.6)
                work.reply_delta(' this game?')
                sleep(1.4)
            return {"text": envelope("players", dict(DATA, players="", loop=""), "Who plays this game? Example: puzzle fans.")}
        if step == 2 or work.prompt == "Puzzle fans":
            assert work.workflow.saved_checkpoint["step"] == "players"
            return {"text": envelope("loop", dict(DATA, players=work.prompt, loop=""), "What repeats? Example: rotate and test.")}
        revised = dict(DATA, scope="Two rooms")
        if work.prompt == "采纳简报":
            leads.append(work.task["task_id"])
            return {"text": envelope(brief_progress.REVIEW, revised, "", state="completed", stage_output="")}
        return {"text": envelope(brief_progress.REVIEW, revised if work.prompt == "Two rooms" else DATA)}

    api = server.instance
    server.execution.adapters = {"opencode": respond}
    server.execution.gds = GDSRegistry()
    server.execution.login.status = lambda: {"workspace_id": server.workspace.id, "status": "unknown"}
    projects = {}
    for name, option in (("Clock", "skip_research"), ("Harbor", "start_research")):
        project = api.request("POST", PROJECTS_ROUTE, {"name": name, option: True})["project"]
        projects[name] = dict(name=name, project_id=project["id"])
    api.request("POST", project_chat.SEND_ROUTE, dict(**projects["Clock"], thread_id=None, main=True, base_revision=0,
                operation_id="foreign", text=TOPIC + " PRIVATE sibling project"))
    ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    file = server.workspace.path / "pair.html"
    file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
    browser = dict(bootstrap=file.as_uri(), report=REPORT, topic=TOPIC, projects=projects)
    run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, input=json.dumps(browser),
                         capture_output=True, timeout=135, encoding="utf-8")
    if run.returncode:
        raise AssertionError(run.stderr[-2800:] + " " + str([(name, role) for name, role, _ in calls]))
    assert server.browser_sessions.used(ticket)
    assert len(seen) == 1 and len(set(leads)) == 2
    assert sum(role == RESEARCH_ID for _, role, _ in calls) == 7
    assert len(queries) == len({entry["query"] for entry in queries}) == 5
    evidence = {}
    for name, scope in projects.items():
        items = api.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]
        assert len(items) == (2 if name == "Harbor" else 1)
        item, = [i for i in items if i["native_name"] == "brief.md"]
        original = api.request("POST", artifact_catalog.READ_ROUTE, dict(**scope, version_id=item["version_id"]))["artifact"]
        assert original["markdown"] == review(dict(DATA, scope="Two rooms"))
        assert original["task_id"] in leads and original["thread_id"]
        sources = original["lineage"]["sources"]
        if name == "Harbor":
            source, = sources
            report, = [i for i in items if i["native_name"] == "domain-research.md"]
            assert all(report[k] == source[k] for k in ("version_id", "sha256", "filename"))
        else:
            assert not sources
        evidence[name] = dict(thread=original["thread_id"], version=item["version_id"],
                              sha256=original["sha256"], sources=[s["version_id"] for s in sources])
    return dict(browser=json.loads(run.stdout), originals=evidence, counts=dict(counts),
                controlled_requests=len(calls), research_native_sessions=len(seen), public_requests=queries)


def main():
    run = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="guide-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with service(Workspace(root, run, private / "service.json"), counts) as server:
            evidence = run_sample(server, counts)
    output = ROOT / "logs/local01/workflow-build/checks" / f"8.1-edge-{run}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, story="8.1", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, pairing, Studio, service, SQLite, installed GDS manifests, OpenCode query builder",
                  controlled="Synthetic projects, isolated login status, synthetic adapter, search transport and results",
                  live_login_tested=False, external_search_requests=0,
                  live_model_requests=0, launcher_tested=False, **evidence)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
