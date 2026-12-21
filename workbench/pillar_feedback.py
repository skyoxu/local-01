"""Bind one review to each committed mechanics revision (AD-8/10, ADR-0031/32/35)."""

import json

from . import artifact_lineage, gds_sources, mechanics_state, save_evidence as ledger
from .design_projection import _result_id
from .execution_intent import _json
from .mechanics import MECHANICS_ROLE
from .paths import ProjectError


def require_publication(db, scope, task_id, payload, original):
    """Registered extractions require the published write for this operation and generation."""
    from .evidence_report import _extract

    jobs = [j for j in ledger.rows(db, scope, payload["source"]["source_id"])
            if j["kind"] == "mechanics" and j["task_id"] == task_id]
    if not jobs and "version_id" in payload and gds_sources._present(db, "mechanics_refresh"):
        archived = db.execute("""SELECT task_id,operation_id,result_id,version_id FROM mechanics_refresh
            WHERE workspace_id=? AND project_id=? AND task_id=? AND result_id=?""",
            (*scope, task_id, payload["result_id"])).fetchone()
        if archived:
            jobs = [dict(archived, state="completed")]
    if not jobs and "version_id" not in payload:
        return  # Direct extractions and targeted rechecks do not own a save event.
    if (len(jobs) != 1 or jobs[0]["state"] != "completed"
            or jobs[0]["version_id"] != payload.get("version_id")
            or not gds_sources._present(db, "executor_result_write")
            or not gds_sources._present(db, "executor_run")
            or _extract(db, scope, jobs[0], original.document) != payload):
        raise ProjectError("evidence_changed", "Verify the original published extraction receipt.")


def _snapshot(db, scope, task_id, result_id, source_id):
    row = db.execute("""SELECT t.*, p.payload FROM executor_task t
        JOIN executor_parent_result p USING(workspace_id,project_id,task_id)
        JOIN executor_attempt a USING(workspace_id,project_id,task_id,operation_id)
        JOIN executor_run r USING(workspace_id,project_id,task_id,operation_id)
        WHERE workspace_id=? AND project_id=? AND task_id=? AND result_id=? AND t.role=?
        AND t.status='completed' AND length(t.session_id)>0 AND r.stop_checkpoint IS NULL""",
        (*scope, task_id, result_id, MECHANICS_ROLE)).fetchone()
    if not row or _result_id(row) != result_id:
        raise ProjectError("evidence_changed", "The saved extraction receipt is unavailable.")
    payload = json.loads(row["payload"])
    original = mechanics_state.load(db, scope, task_id)
    if (payload["source"] != original.metadata or payload["result_id"] != result_id
            or payload["base_revision"] != row["base_revision"]):
        raise ProjectError("evidence_changed", "The extraction no longer matches its source.")
    require_publication(db, scope, task_id, payload, original)
    report = mechanics_state.history(db, scope, payload)
    source = report["source"]
    if not report["current_revision"] or source["source_id"] != source_id:
        raise ProjectError("evidence_changed", "The original mechanics revision is no longer current.")
    docs = gds_sources.select_design_input(db, scope[1], source["revision"], source_id, scope[0])
    if docs[0].sha256 != source["sha256"]:
        raise ProjectError("evidence_changed", "The mechanics original has changed.")
    return (dict(task_id=task_id, result_id=result_id, source=source, rule_hash=payload["rule_hash"],
                 mechanisms=report["mechanisms"], quantities=report["quantities"],
                 input_scope=report.get("input_scope"), focused_rule=report.get("focused_rule"),
                 pending_spans=report.get("pending_spans", [])), docs)


def register(db, scope, task, result_id, source_id, *, focus_task=None):
    snapshot, docs = _snapshot(db, scope, task["task_id"], result_id, source_id)
    from . import pillar_refresh
    if not pillar_refresh.bind(db, scope, snapshot, task=focus_task, worker=dict(task).get("worker_id")):
        return
    if focus_task and "prototype_focus" not in snapshot:
        raise ProjectError("evidence_changed", "The prototype answers could not be verified.")
    revision = snapshot["source"]["revision"]
    saved = next((j for j in ledger.rows(db, scope, source_id) if j["kind"] == "mechanics"), None)
    if saved:
        if saved["source_revision"] != revision or saved["input_hash"] != ledger.inputs(docs):
            raise ProjectError("evidence_changed", "The registered design input has changed.")
        version = saved["version_id"]
    else:
        # Exact legacy inputs may predate the GDD save ledger. Do not infer a parent by filename.
        version = artifact_lineage.fixed_member(source_id, docs[0])["version_id"]
        for item, identity, _ in gds_sources._candidate_inputs(db, scope[1], scope[0]):
            if identity == source_id:
                version = item["version_id"] if "version_id" in item.keys() else db.execute(
                    """SELECT candidate_id FROM executor_gds_candidate
                       WHERE workspace_id=? AND project_id=? AND task_id=? AND artifact_name='gdd.md'""",
                    (*scope, item["task_id"])).fetchone()[0]
                break
    db.execute("""CREATE TABLE IF NOT EXISTS pillar_revision (
        workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, event_id TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(workspace_id,project_id,event_id))""")
    event = ledger.enqueue(db, scope, version, source_id, revision, "pillars",
                           ledger.digest(snapshot), executor=task["executor"])
    db.execute("""INSERT INTO pillar_revision VALUES(?,?,?,?)
        ON CONFLICT(workspace_id,project_id,event_id) DO NOTHING""", (*scope, event, _json(snapshot)))
    if read(db, scope, event) != snapshot:
        raise ProjectError("evidence_changed", "The pinned mechanics snapshot is inconsistent.")
    return event


def read(db, scope, event):
    if gds_sources._present(db, "pillar_revision") and gds_sources._present(db, "save_evidence"):
        row = db.execute("""SELECT payload, input_hash FROM pillar_revision
            JOIN save_evidence USING(workspace_id,project_id,event_id)
            WHERE workspace_id=? AND project_id=? AND event_id=? AND kind='pillars'""", (*scope, event)).fetchone()
        if row:
            try:
                snapshot = json.loads(row[0])
                if isinstance(snapshot, dict) and ledger.digest(snapshot) == row[1]:
                    return snapshot
            except (TypeError, ValueError, RecursionError) as error:
                raise ProjectError("evidence_changed", "The pinned mechanics snapshot is invalid.") from error
    raise ProjectError("evidence_changed", "The pinned mechanics snapshot is unavailable.")


def verify(db, scope, job):
    try:
        snapshot = read(db, scope, job["event_id"])
        current, docs = _snapshot(db, scope, snapshot["task_id"], snapshot["result_id"], job["source_id"])
        if "prototype_focus" in snapshot:
            from . import pillar_refresh
            pillar_refresh.bind(db, scope, current, task=snapshot["prototype_focus"]["task_id"])
        if (snapshot != current or current["source"]["revision"] != job["source_revision"]
                or ledger.digest(current) != job["input_hash"] or job["kind"] != "pillars" or not ledger.readable_rules(job)
                or job["event_id"] != ledger.digest([*scope, job["version_id"], "pillars",
                                                     job["input_hash"], job["rule_hash"]])):
            raise ValueError
        return current, docs
    except (KeyError, TypeError, ValueError, IndexError, ProjectError) as error:
        raise ProjectError("evidence_changed", "Reopen the current mechanics revision and its rules.") from error


def confirmed(db, scope, job, result):
    """A review is consumable only with the matching final, unstopped result receipt."""
    from .pillars import PILLAR_ROLE

    if job["state"] != "completed" or result.get("result_id") != job["result_id"]:
        return False
    row = db.execute("""SELECT t.*, e.result_hash FROM executor_pillars e
        JOIN executor_task t USING(workspace_id,project_id,task_id)
        JOIN executor_run r USING(workspace_id,project_id,task_id,operation_id)
        JOIN executor_result_write w USING(workspace_id,project_id,task_id,operation_id,generation)
        JOIN executor_attempt a USING(workspace_id,project_id,task_id,operation_id)
        WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=? AND e.event_id=?
        AND t.role=? AND t.executor=? AND length(t.session_id)>0 AND t.status='completed'
        AND r.stop_checkpoint IS NULL AND w.published=1""",
        (*scope,job["task_id"],job["operation_id"],job["event_id"],PILLAR_ROLE,job["executor"])).fetchone()
    return bool(row and _result_id(row) == job["result_id"] and row["result_hash"] == ledger.digest(result))
