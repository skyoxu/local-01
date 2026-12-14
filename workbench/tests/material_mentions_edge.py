"""AD-6/8/9, ADR-0031/35. Public citation from an actual synthetic research publication into paired Edge."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog, material_fetch, project_chat
from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE, RUN_ROUTE
from workbench.execution_intent import _OWNER
from workbench.gds_research import RESEARCH_ID
from workbench.instance import Workspace
from workbench.material_intent import PublicCheck
from workbench.tests.artifact_catalog_edge import ROOT, until
from workbench.tests.resume_edge import service
from workbench.tests.studio_workflow_edge import create, harness
from workbench.tests.test_guide_sources import URL, research_result
from workbench.tests.test_material_delegation import fixture_response, proposal


def exercise(server, counts, root):
    scope = create(server, "Harbor")
    calls = []

    def post(route, **kw):
        return server.instance.request("POST", route, dict(scope, **kw))

    def respond(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.workflow:
            return research_result(work)
        assert isinstance(work.design_flow, PublicCheck)
        assert work.design_flow.urls == (URL,) and URL in work.model_prompt
        assert "control the locks" not in work.model_prompt and "domain-research.md" not in work.model_prompt
        calls.append(work.task["operation_id"])
        return proposal(work)

    server.execution.adapters = {"opencode": respond}
    initial = post(RUN_ROUTE, operation_id="report", workflow_id=RESEARCH_ID, base_revision=0, prompt="Tide clocks")
    for index in range(7):
        until(lambda: not server.execution.running)
        task = post(EVENTS_ROUTE, task_id=initial["task_id"], cursor=0)["task"]
        if index == 6:
            assert task["status"] == "completed"
            break
        assert task["status"] == "awaiting_answer"
        post(RESUME_ROUTE, **{key:task[key] for key in _OWNER}, operation_id="step-" + str(index),
             prompt="c", checkpoint_id=task["gds"]["checkpoint"]["id"])
    report, = post(artifact_catalog.LIST_ROUTE)["artifacts"]
    original = post(artifact_catalog.READ_ROUTE, version_id=report["version_id"])["artifact"]["markdown"]
    assert URL in original and "control the locks" in original
    baseline = counts["dispatches"]

    def verify(expect, send):
        expect("preserved")
        assert counts["dispatches"] == baseline and not calls and not transport.called
        send({})

    with patch.object(material_fetch, "fetch", side_effect=fixture_response) as transport:
        edge = harness(server, "material-mention", root / "profile", verify, script=Path(__file__).with_suffix(".cjs"),
                       harbor=scope["project_id"], source=URL, report=report["version_id"])
    until(lambda: not server.execution.running)
    assert counts["dispatches"] == baseline + 1
    assert transport.call_count == 1 and transport.call_args.args == (URL,) and transport.call_args.kwargs["read"]
    turn, = post(project_chat.HISTORY_ROUTE)["turns"]
    assert calls == [turn["operation_id"]]
    assert turn["mentions"][0]["version_id"] == edge["pin"]
    assert turn["material"] == dict(outcome="read", source=URL, excerpt="Tide turns every 12 hours.")
    assert not (server.project_index().workspace / "Harbor" / "downloads").exists()
    return dict(edge=edge, receipt=turn["material"], task=turn["task"]["task_id"], operation=calls[0],
                published_report=report["version_id"], private_content_forwarded=False, rejected_dispatches=0,
                public_check_dispatches=1, controlled_transfers=1)


def main():
    run = uuid4().hex
    with TemporaryDirectory(dir=ROOT / "logs", prefix="material-selection-") as tmp:
        root = Path(tmp).resolve()
        (root / "private").mkdir()
        counts = Counter()
        with service(Workspace(root, run, root / "private/service.json"), counts) as server:
            result = exercise(server, counts, root)
    path = ROOT / "logs/local01/workflow-build/checks" / f"10.3-public-mention-{run}.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    data = dict(run_id=run, finished_utc=datetime.now(timezone.utc).isoformat(), result=result,
                real="Edge, paired loopback, Studio, HTTP, SQLite, publication and mention binding",
                controlled="Synthetic research and design replies and public transport", external_requests=0)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
