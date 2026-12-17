"""ADR-0045. Join a published focus answer to its exact mechanics, never to another draft."""
import json

from . import execution_runs, gds_sources, save_evidence
from .paths import ProjectError


def _focus(db, scope, source, revision, task=None):
    from .gdd_focus import ROLE
    if not gds_sources._present(db, "prototype_focus"):
        return None
    return db.execute("""SELECT f.receipt_id,f.task_id,f.answers,t.status,t.worker_id,w.published,
        json_extract(c.payload,'$.source.sha256') AS sha
        FROM local_gdd_check c JOIN prototype_focus f
        ON c.workspace_id=f.workspace_id AND c.project_id=f.project_id
        AND json_extract(c.payload,'$.result_id')=f.receipt_id
        JOIN executor_task t ON t.workspace_id=f.workspace_id AND t.project_id=f.project_id
        AND t.task_id=f.task_id AND t.operation_id=f.operation_id
        LEFT JOIN executor_result_write w ON w.workspace_id=f.workspace_id AND w.project_id=f.project_id
        AND w.task_id=f.task_id AND w.operation_id=f.operation_id AND w.generation=0
        WHERE c.workspace_id=? AND c.project_id=? AND c.source_id=? AND c.source_revision=?
        AND t.role=? AND (? IS NULL OR f.task_id=?) ORDER BY c.sequence DESC,f.seq DESC LIMIT 1""",
        (*scope, source, revision, ROLE, task, task)).fetchone()


def bind(db, scope, snapshot, *, task=None, worker=None):
    source = snapshot["source"]
    row = _focus(db, scope, source["source_id"], source["revision"], task)
    if row and row["sha"] == source["sha256"]:
        if row["status"] in execution_runs.ACTIVE and worker and row["worker_id"] == worker:
            return False  # The focus publisher will see the committed mechanics, regardless of finish order.
        if row["status"] == "completed" and row["published"] and row["answers"]:
            snapshot["prototype_focus"] = dict(task_id=row["task_id"],receipt_id=row["receipt_id"],
                                                answers=json.loads(row["answers"]))
    return True


def after_focus(db, scope, pin, task, *, fallback=False):
    from . import pillar_feedback, handoff_evidence
    jobs = save_evidence.rows(db, scope, pin["source_id"])
    reviews = [j for j in jobs if j["kind"] == "pillars" and j["source_revision"] == pin["source_revision"]]
    initial = any(j["kind"] == "layers" and j["result_id"] == pin["receipt_id"] and
                  task["operation_id"] == "focus-" + pin["receipt_id"] for j in jobs)
    if fallback and not initial:
        return
    # When extraction won the race with the first browser check, keep its single automatic review.
    if initial and reviews:
        return
    latest = _focus(db, scope, pin["source_id"], pin["source_revision"])
    if not latest or latest["task_id"] != task["task_id"] or (fallback and latest["published"]):
        return
    if not fallback and not latest["published"]:
        return
    source = dict(id=pin["source_id"],revision=pin["source_revision"],sha256=latest["sha"])
    candidates = handoff_evidence._mechanics(db, scope, source)
    for result in reversed(list(candidates.values())):
        if result.get("origin_source",result["source"])["source_id"] != source["id"]:
            continue
        key = result["task_id"]
        executor = db.execute("""SELECT executor FROM executor_task
            WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, key)).fetchone()[0]
        return pillar_feedback.register(db, scope, dict(task_id=key,executor=executor), result["result_id"],
                                        source["id"], focus_task=None if fallback else task["task_id"])


def on_failure(work):
    """An unsuccessful first automatic focus must not prevent an initial mechanics-only review."""
    from . import operation_access
    if not work.task["operation_id"].startswith("focus-") or work.task["status"] == "completed":
        return
    store = work.store
    try:
        with operation_access.commit(), store.index.project_transaction(store.name, store.project_id) as (db, _):
            after_focus(db, store.scope, json.loads(work.prompt), work.task, fallback=True)
    except (ProjectError, ValueError):
        return
