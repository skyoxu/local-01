"""Paired Edge, real task and file boundaries. No remote model or transport. AD-7/8/9, ADR-0031/35."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from workbench import material_fetch, project_chat
from workbench.instance import Workspace
from workbench.material_intent import PublicCheck
from workbench.tests.artifact_catalog_edge import ROOT, until
from workbench.tests.resume_edge import service
from workbench.tests.studio_workflow_edge import create, harness
from workbench.tests.test_material_delegation import ARTICLE, SOURCE, fixture_response, proposal


def exercise(server, counts, root):
    scope = create(server, "Harbor")
    create(server, "Clock")
    projects = server.project_index().workspace
    original = {item.relative_to(projects) for item in projects.rglob("*") if item.is_file()}
    transfers, dispatches = [], []

    def respond(work, _):
        assert isinstance(work.design_flow, PublicCheck)
        assert work.reply_delta is None and work.store.project_id == scope["project_id"]
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        dispatches.append((work.task["task_id"], work.task["operation_id"]))
        return proposal(work)

    def transfer(url, *, read, before_request):
        before_request()
        transfers.append((url, read))
        return fixture_response(url, read=read, before_request=before_request)

    def files():
        return {item.relative_to(projects) for item in projects.rglob("*") if item.is_file()} - original

    expected = Path("Harbor/downloads/harbor.txt")
    missing = SOURCE.replace("harbor.txt", "missing.txt")

    def sync(expect, send):
        for phase, observed, requests in (("manual", 0, 0), ("read", 1, 1), ("save", 2, 2),
                                          ("refused", 3, 2), ("failed", 4, 3), ("reopen", 4, 3)):
            expect(phase)
            until(lambda: not server.execution.running)
            assert counts["dispatches"] == len(dispatches) == observed, counts
            assert len(transfers) == requests, transfers
            assert files() == ({expected} if observed >= 2 else set()), files()
            if observed >= 2:
                assert (projects / expected).read_bytes() == ARTICLE
            send({})

    server.execution.adapters = {"opencode":respond}
    with patch.object(material_fetch, "fetch", side_effect=transfer):
        edge = harness(server, "materials", root / "profile", sync, script=Path(__file__).with_suffix(".cjs"),
                       harbor=scope["project_id"], source=SOURCE, missing=missing)
    assert transfers == [(SOURCE, True), (SOURCE, False), (missing, True)], transfers
    turns = server.instance.request("POST", project_chat.HISTORY_ROUTE, scope)["turns"]
    assert [(turn["task"]["task_id"], turn["operation_id"]) for turn in turns] == dispatches
    receipts = [turn["material"] for turn in turns]
    assert [item["outcome"] for item in receipts] == ["read","saved","refused","failed"]
    assert receipts[1]["sha256"] == sha256((projects / expected).read_bytes()).hexdigest()
    assert receipts[2]["reason"] == "material_url" and receipts[3]["reason"] == "material_fetch"
    return dict(edge=edge, dispatches=dispatches, transfers=transfers, receipts=receipts,
                new_project_files=[item.as_posix() for item in files()], unauthorized_files=0,
                forbidden_transfers=0, manual_transfers=0, transfers_on_reopen=0, new_dispatches_on_reopen=0)


def main():
    run = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="materials-edge-") as tmp:
        root = Path(tmp).resolve()
        (root / "private").mkdir()
        with service(Workspace(root, run, root / "private/service.json"), counts) as server:
            result = exercise(server, counts, root)
    path = ROOT / "logs/local01/workflow-build/checks" / f"10.3-materials-{run}.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    report = dict(story="10.3", run_id=run, finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Edge, paired loopback, Studio, HTTP, SQLite, exclusive project file and byte check",
                  controlled="Synthetic design proposals, public text and transport failure", launcher_tested=False,
                  model_calls=0, external_requests=0, result=result)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
