"""AD-8/10, ADR-0031/35. Paired Edge with a completed UX pair and a preserved second round."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import artifact_catalog, ux_progress
from workbench.tests.test_mechanics import GDD
from workbench.tests.studio_workflow_edge import (ROOT, DRAFT, RUN_ROUTE, Workspace, create,
    harness, native_text, seed, service, until, insufficient, native_result)


def run():
    counts = Counter()
    tasks = Counter()

    def respond(work, _):
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.pillars:
            return {"text": json.dumps(insufficient())}
        if work.mechanics:
            return {"text": json.dumps(native_result(work.mechanics.source_id))}
        if work.design_flow:
            guide = work.design_flow.creator_context["guide"]
            assert guide["target"] == "gds-ux"
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                    workflow_id="gds-ux", mode="create", source_id=guide["draft"]["source_id"]))}
        flow = work.workflow
        if flow.workflow.id == "gds-ux":
            assert flow.mode == ux_progress.MODE
            tasks[work.task["task_id"]] += 1
            step = flow.steps[-1]
            if flow.completion_step(work.prompt):
                # The synthetic publication must carry the same metadata fields checked by the portfolio.
                result = native_text("completed", step, artifacts=flow.filenames)
                result["native_invocation"] = {"proof": "opencode_native_message", "skill_sha256": "a" * 64}
                return result
            return native_text("awaiting_answer", step, question=f"Check {step}?")
        result = native_text("completed", "SKILL.md", artifacts=flow.filenames)
        if flow.workflow.id == "gds-gdd":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "gdd.md")["markdown"] = GDD + "\n" + DRAFT
            result = {"text": json.dumps(data)}
        return result

    with TemporaryDirectory(dir=ROOT / "logs", prefix="ux-completion-") as directory:
        root = Path(directory).resolve()
        (root / "private").mkdir()
        with service(Workspace(root, uuid4().hex, root / "private/service.json"), counts) as server:
            scope = create(server, "Harbor")
            seed(server, scope)
            server.execution.adapters = {"opencode": respond}
            for operation, workflow in (("brief", "gds-create-game-brief"), ("draft", "gds-gdd")):
                server.instance.request("POST", RUN_ROUTE, dict(scope, operation_id=operation, base_revision=0,
                                                                workflow_id=workflow, prompt="Synthetic"))
                until(lambda: not server.execution.running)
            result = harness(server, "ux", root / "profile", lambda *_: None,
                             script=Path(__file__).with_suffix(".cjs"), labels=ux_progress.LABELS)
            items = server.instance.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]
            draft, = [item for item in items if item["native_name"] == "gdd.md" and item["publication"] == "manual"]
            assert any(item["version_id"] == draft["parent"]["version_id"] for item in items)
            ux = [f for f in items if f["workflow_id"] == "gds-ux"]
            assert len(ux) == 2 and len({f["result_id"] for f in ux}) == 1
            assert {f["native_name"] for f in ux} == {"DESIGN.md", "EXPERIENCE.md"}
            assert list(tasks.values()) == [5, 1], tasks
            proof = dict(**result, live_models=0, synthetic=True, rounds=list(tasks.values()), paired_files=len(ux))
    path = ROOT / "logs/local01/verification" / f"ux-completion-{uuid4().hex}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(path.relative_to(ROOT), proof)


if __name__ == "__main__":
    run()
