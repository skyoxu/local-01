"""AD-10. Open the exact uncertain mechanism receipt without dispatching a second extraction."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.native import NativeOutcome
from workbench.tests.studio_workflow_edge import (ROOT, DRAFT, TEXT, RUN_ROUTE, Workspace, create,
    harness, native_text, save_evidence, seed, service, until)


def run():
    counts = Counter()

    def respond(work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.mechanics:
            counts["attempts"] += 1
            raise NativeOutcome("paused", "outcome_unknown")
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
            for operation, workflow in (("brief", "gds-create-game-brief"), ("draft", "gds-gdd")):
                server.instance.request("POST", RUN_ROUTE, dict(scope, operation_id=operation, base_revision=0,
                                                                workflow_id=workflow, prompt="Synthetic"))
                until(lambda: not server.execution.running)

            def unknown():
                with server.project_index().project_observation(**scope) as (db, _, _, identity):
                    jobs = save_evidence.rows(db, (server.workspace.id, identity))
                    return next((j["task_id"] for j in jobs if j["kind"] == "mechanics" and
                                 j["diagnostic"] == "outcome_unknown"), None)

            until(unknown)
            task = unknown()
            result = harness(server, "mechanism", root / "profile", lambda *_: None,
                             script=Path(__file__).with_suffix(".cjs"), task=task)
            assert task and unknown() == task and counts["attempts"] == 1
            print(result)


if __name__ == "__main__":
    run()
