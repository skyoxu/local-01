"""AD-10. Open the exact uncertain mechanism receipt without dispatching a second extraction."""
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from unittest.mock import patch
from workbench import opencode_readback
from workbench.tests.test_mechanism_repeat import timeout
from workbench.tests.save_evidence_edge import insufficient, native_result
from workbench.tests.studio_workflow_edge import (ROOT, DRAFT, TEXT, RUN_ROUTE, Workspace, create,
    harness, native_text, save_evidence, seed, service, until)


def run(mode="unknown"):
    counts = Counter()

    def respond(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        if work.mechanics:
            counts["attempts"] += 1
            if counts["attempts"] == 1 and mode == "unknown":
                timeout(work)
        work.before_send(running=True)
        if work.mechanics and counts["attempts"] == 1 and mode == "failed":
            from workbench.native import NativeOutcome
            raise NativeOutcome("unavailable", "model_call_failed")
        if work.pillars:
            counts["reviews"] += 1
            return {"text": json.dumps(insufficient())}
        if work.mechanics:
            return {"text": json.dumps(native_result(work.mechanics.source_id))}
        result = native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)
        if work.workflow.workflow.id == "gds-gdd":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "gdd.md")["markdown"] = TEXT + "\n" + DRAFT
            result = {"text": json.dumps(data)}
        return result

    with TemporaryDirectory(dir=ROOT / "logs", prefix="mechanism-step-") as directory:
        root = Path(directory).resolve()
        (root / "private").mkdir()
        with service(Workspace(root, uuid4().hex, root / "private/service.json"), counts) as server:
            scope = create(server, "Harbor")
            seed(server, scope)
            server.execution.adapters = {"opencode": respond}
            with (patch.object(save_evidence, "register") if mode == "missing" else nullcontext()):
                for operation, workflow in (("brief", "gds-create-game-brief"), ("draft", "gds-gdd")):
                    server.instance.request("POST", RUN_ROUTE, dict(scope, operation_id=operation, base_revision=0,
                                                                    workflow_id=workflow, prompt="Synthetic"))
                    until(lambda: not server.execution.running)

            if mode != "unknown":
                if mode == "failed":
                    until(lambda: counts["attempts"] == 1 and not server.execution.running)
                attempts = counts["attempts"]
                assert attempts == int(mode == "failed")
                result = harness(server, mode, root / "profile", lambda *_: None,
                                 script=Path(__file__).with_suffix(".cjs"))
                until(lambda: not server.execution.running)
                assert counts["attempts"] == attempts + 1
                print(result)
                return

            def unknown():
                with server.project_index().project_observation(**scope) as (db, _, _, identity):
                    jobs = save_evidence.rows(db, (server.workspace.id, identity))
                    return next((j["task_id"] for j in jobs if j["kind"] == "mechanics" and
                                 j["diagnostic"] == "outcome_unknown"), None)

            until(unknown)
            task = unknown()
            with patch.object(opencode_readback, "_read", return_value=opencode_readback._INCOMPLETE):
                result = harness(server, "mechanism", root / "profile", lambda *_: None,
                                 script=Path(__file__).with_suffix(".cjs"), task=task)
            until(lambda: counts["reviews"] == 1 and not server.execution.running)
            assert task and not unknown() and counts["attempts"] == 2
            with server.project_index().project_observation(**scope) as (db, *_):
                assert db.execute("SELECT status FROM executor_task WHERE task_id=?", (task,)).fetchone()[0] == "paused"
            print(result)


if __name__ == "__main__":
    for scenario in ("failed", "missing", "unknown"):
        run(scenario)
