"""ADR-0049. Native follow-up, reload and transition in isolated Edge."""

from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import ux_progress
from workbench.gds_registry import GDSRegistry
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
            turn = tasks[work.task["task_id"]]
            if turn == 3:
                assert flow.saved_checkpoint["creative_context"][-1]["reply"] == "Rotate dial"
                assert flow.saved_checkpoint["ux_history"]["actions"] == [
                    {"question": ux_progress.LABELS["actions"] + " How to play?", "answer": "Rotate dial"}]
                assert "Rotate dial" in work.model_prompt
            step, question, choices = [
                ("actions", "How to play?", ["Rotate dial", "Slide tile"]),
                ("actions", "Release outside the dial?", ["Cancel rotation", "Snap to nearest mark"]),
                ("hierarchy", "可以起草：What should stay visible?", ["Dial", "Clock"]),
            ][turn-1]
            output = json.loads(native_text("awaiting_answer", step, question=question)["text"])
            output["answer_options"] = [dict(step=step, answers=choices, recommended=1)]
            return {"text": json.dumps(output)}
        result = native_text("completed", "SKILL.md", artifacts=flow.filenames)
        if flow.workflow.id == "gds-gdd":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "gdd.md")["markdown"] = GDD + "\n" + DRAFT
            result = {"text": json.dumps(data)}
        return result

    with TemporaryDirectory(dir=ROOT / "logs", prefix="native-guidance-") as directory:
        root = Path(directory).resolve()
        (root / "private").mkdir()
        with service(Workspace(root, uuid4().hex, root / "private/service.json"), counts) as server:
            scope = create(server, "Harbor")
            seed(server, scope)
            server.execution.gds = GDSRegistry()
            server.execution.adapters = {"opencode": respond}
            for operation, workflow in (("brief", "gds-create-game-brief"), ("draft", "gds-gdd")):
                server.instance.request("POST", RUN_ROUTE, dict(scope, operation_id=operation, base_revision=0,
                                                                workflow_id=workflow, prompt="Synthetic"))
                until(lambda: not server.execution.running)
            result = harness(server, "ux", root / "profile", lambda *_: None,
                             script=Path(__file__).with_suffix(".cjs"), labels=ux_progress.LABELS)
            assert list(tasks.values()) == [3], tasks
            print(dict(**result, live_models=0, turns=3))


if __name__ == "__main__":
    run()
