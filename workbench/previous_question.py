"""AD-8 / ADR-0035. Revise the preceding main-chat decision, never a historical event or file."""

import json
from hashlib import sha256

from .gds_sources import _present
from .paths import ProjectError


def _editable(workflow, point):
    if not point.get("question") or point.get("pending_reply") is not None:
        return False
    if workflow["mode"] in ("guided", "guided-ux", "interactive"):
        return True
    # Feedback on a staged draft stays at its original step. Public topic consent is not replayable.
    return bool(point.get("ready_draft") and workflow["workflow_id"] == "gds-create-narrative")


def remember(db, scope, task, workflow, point, operation, guard):
    if "mentions" in guard or not _editable(workflow, point):
        return
    db.execute("""CREATE TABLE IF NOT EXISTS project_step_return (
        workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
        operation_id TEXT NOT NULL, session_id TEXT, revision INTEGER, workflow TEXT, mode TEXT,
        checkpoint TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(workspace_id,project_id,task_id))""")
    payload = json.dumps(point, ensure_ascii=False, sort_keys=True)
    db.execute("""INSERT OR REPLACE INTO project_step_return VALUES(?,?,?,?,?,?,?,?,?,?)""",
               (*scope, task["task_id"], operation, task["session_id"], task["base_revision"],
                workflow["workflow_id"], workflow["mode"], payload, sha256(payload.encode()).hexdigest()))


def previous(db, scope, task, workflow, current):
    if (task["status"] != "awaiting_answer" or not task["session_id"] or current.get("pending_reply")
            or not _present(db, "project_step_return")):
        return None
    row = db.execute("""SELECT s.checkpoint,s.digest,r.prompt FROM project_step_return s
        JOIN executor_run r USING(workspace_id,project_id,task_id,operation_id)
        WHERE s.workspace_id=? AND s.project_id=? AND s.task_id=? AND s.operation_id=?
        AND s.session_id=? AND s.revision=? AND s.workflow=? AND s.mode=? AND r.uncertain=1""",
                     (*scope, task["task_id"], task["operation_id"], task["session_id"], task["base_revision"],
                      workflow["workflow_id"], workflow["mode"])).fetchone()
    if not row or sha256(row["checkpoint"].encode()).hexdigest() != row["digest"]:
        return None
    prior = json.loads(row["checkpoint"])
    if (not _editable(workflow, prior) or prior["id"] == current["id"] or
            any(prior.get(key) != current.get(key) for key in ("branch_input", "gdd_brief", "validation_sha256"))):
        return None
    return prior, row["prompt"]


def describe(db, scope, card):
    if card.get("option_current") is False:
        return
    result = previous(db, scope, card, card["gds"], card["gds"]["checkpoint"])
    if result:
        prior, answer = result
        card["previous_question"] = dict(id=prior["id"], question=prior["question"], answer=answer,
                                         choices=prior["choices"] if not prior.get("ready_draft") else [])


def choose(db, scope, task, workflow, current, guard):
    if not guard or "previous_question" not in guard:
        return current
    result = previous(db, scope, task, workflow, current)
    if (not result or guard.get("main_reply") is not True or guard["previous_question"] != result[0]["id"]
            or "mentions" in guard):
        raise ProjectError("gds_checkpoint_mismatch", "Reopen the current question before revising the previous answer.")
    return result[0]
