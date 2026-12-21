"""AD-10, ADR-0031/34/35. Explicit, separately authorized extraction after a verified incomplete turn."""
from . import artifact_catalog, evidence_runtime, execution_runs, gds_sources, operation_access, opencode_receipts
from .execution_intent import _check_request
from .mechanics import MECHANICS_ROLE
from .paths import ProjectError


def incomplete(messages, previous, ack, session):
    """Only one acknowledged and unfinished user turn, with no completion, tool or other prompt."""
    if not isinstance(ack, opencode_receipts.Acknowledged):
        return False
    fresh = [m for m in messages if m["id"] not in previous]
    if (not fresh or len({m["id"] for m in messages}) != len(messages)
            or messages[:len(fresh)] != fresh or {m["id"] for m in messages[len(fresh):]} != previous
            or any(not m["id"] or m.get("sessionID", session) != session for m in fresh)):
        return False
    if fresh[-1].get("type") == "system":
        fresh = ack.without_date_notice(fresh)
    if not fresh or fresh[-1].get("type") != "user" or fresh[-1]["id"] != ack.identify(fresh):
        return False
    return all(m.get("type") == "assistant" and not m.get("finish") and not m.get("error")
               and m.get("parentID", ack.prompt_id) == ack.prompt_id for m in fresh[:-1])


def retired(db, scope, task_id):
    return gds_sources._present(db, "mechanics_replacement") and db.execute(
        "SELECT 1 FROM mechanics_replacement WHERE workspace_id=? AND project_id=? AND prior_task=?",
        (*scope, task_id)).fetchone() is not None


def _eligible(db, store, task):
    job = evidence_runtime.bound(db, store.scope, task)
    row = store._owned_attempt(db, task)
    run = execution_runs.read(db, store.scope, row)
    if (job is None or job["kind"] != "mechanics" or job["result_id"] or job["executor"] != "opencode"
            or row["role"] != MECHANICS_ROLE or row["status"] != "paused" or row["diagnostic"] != "outcome_unknown"
            or not run or not run["uncertain"] or execution_runs.blocked(run)
            or execution_runs.observe_process(run) in ("active", "unknown")
            or run["generation"] != task["run"]["generation"]
            or evidence_runtime.native_state(db, store.scope, job, store.worker_id)["state"] != "unknown"):
        return
    for table in ("executor_result_write", "executor_parent_result"):
        if gds_sources._present(db, table) and db.execute(
                f"SELECT 1 FROM {table} WHERE workspace_id=? AND project_id=? AND task_id=?",
                (*store.scope, row["task_id"])).fetchone():
            return
    return job


def offer(store, task):
    with store.index.project_observation(store.name, store.project_id) as (db, project, *_):
        job = _eligible(db, store, task)
        if not job:
            return task
        evidence_runtime.check_input(db, store.scope, project, job)
        return {**task, "new_extraction": {key:job[key] for key in ("event_id", "attempt", "source_id", "version_id")}}


def start(runtime, store, body):
    identity = {"name", "project_id", "task_id", "operation_id", "generation"}
    selected = {"event_id", "version_id", "source_id", "attempt"}
    _check_request(body, identity | selected | {"confirm_new_extraction"})
    if (body["confirm_new_extraction"] is not True or type(body["attempt"]) is not int or
            type(body["generation"]) is not int or not all(isinstance(body[k], str) for k in selected - {"attempt"})):
        raise ProjectError("invalid_request", "Explicitly confirm a new extraction for this exact version.")
    request = {key:body[key] for key in identity}
    request["action"] = "reconcile"
    conflict = ProjectError("operation_conflict", "Recheck the original extraction for the current GDD.")
    with runtime.recovery_lock:
        # Only an active writer may start a new task. No old automatic dispatch grant is reused.
        access = operation_access.participation()
        if not access or access.rounds.workspace_id != store.workspace_id:
            raise ProjectError("access_expired", "An active operator is required.")
        access.check(write=True)
        with store.index.project_observation(store.name, store.project_id) as (db, project, *_):
            original = evidence_runtime._find(db, store, body["event_id"])
            if (original["kind"] != "mechanics" or original["state"] not in ("unknown", "running")
                    or any(original[k] != body[k] for k in selected | {"task_id", "operation_id"})):
                raise conflict
            evidence_runtime.check_input(db, store.scope, project, original)
        # Re-read before charging. A late verified completion wins, and never triggers another prompt.
        checked = runtime._recover(store, request)
        if checked["status"] == "completed":
            return dict(project_id=store.project_id, event_id=body["event_id"], task=checked, recovered=True)
        if checked.get("new_extraction") != {k:body[k] for k in selected}:
            raise conflict
        with operation_access.commit():
            with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
                artifact_catalog.require_visible(store.index, path)
                job = _eligible(db, store, checked)
                if runtime.stop.is_set() or not job or any(job[k] != body[k] for k in selected):
                    raise conflict
                evidence_runtime.check_input(db, store.scope, project, job)
                db.execute("""CREATE TABLE IF NOT EXISTS mechanics_replacement (
                    workspace_id TEXT, project_id TEXT, prior_task TEXT, prior_operation TEXT, generation INTEGER,
                    event_id TEXT, attempt INTEGER, epoch TEXT, subject TEXT, successor_task TEXT,
                    PRIMARY KEY(workspace_id,project_id,prior_task))""")
                task = evidence_runtime.register_native(db, store, project, job, job["attempt"] + 1)
                db.execute("INSERT INTO mechanics_replacement VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (*store.scope, job["task_id"], job["operation_id"], body["generation"],
                            job["event_id"], job["attempt"], job["epoch"], job["subject"], task["task_id"]))
                db.execute("""UPDATE save_evidence SET epoch=?, subject=? WHERE workspace_id=? AND project_id=?
                              AND event_id=? AND task_id=?""",
                           (access.epoch, access.subject, *store.scope, job["event_id"], task["task_id"]))
            runtime._schedule(store, task, "")
            return dict(project_id=store.project_id, event_id=job["event_id"], task=task, recovered=False)


def refresh(runtime, store, body):
    """Refresh a completed report once under a new operator grant. Keep its original publication."""
    from . import evidence_report, rule_checks

    keys = {"event_id", "version_id", "source_id", "attempt", "task_id", "result_id"}
    _check_request(body, keys | {"name", "project_id", "confirm_refresh"})
    if (body["confirm_refresh"] is not True or type(body["attempt"]) is not int or
            not all(isinstance(body[k], str) and body[k] for k in keys - {"attempt"})):
        raise ProjectError("invalid_request", "Confirm the existing mechanics receipt first.")
    access = operation_access.participation()
    if not access or access.rounds.workspace_id != store.workspace_id:
        raise ProjectError("access_expired", "An active operator is required.")
    with runtime.recovery_lock, operation_access.commit():
        access.check(write=True)
        with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
            artifact_catalog.require_visible(store.index, path)
            job = evidence_runtime._find(db, store, body["event_id"])
            if (runtime.stop.is_set() or job["kind"] != "mechanics" or job["state"] != "completed"
                    or any(job[key] != body[key] for key in keys)
                    or not rule_checks._current(db, store.scope, dict(id=job["source_id"], revision=job["source_revision"]))):
                raise ProjectError("operation_conflict", "Check the latest GDD and extraction.")
            docs = evidence_runtime.check_input(db, store.scope, project, job)
            evidence_report._extract(db, store.scope, job, docs[0])
            db.execute("""CREATE TABLE IF NOT EXISTS mechanics_refresh (
                workspace_id TEXT, project_id TEXT, task_id TEXT, operation_id TEXT, result_id TEXT,
                version_id TEXT, event_id TEXT, attempt INTEGER,
                PRIMARY KEY(workspace_id, project_id, task_id))""")
            db.execute("INSERT INTO mechanics_refresh VALUES(?,?,?,?,?,?,?,?)",
                       (*store.scope, job["task_id"], job["operation_id"], job["result_id"],
                        job["version_id"], job["event_id"], job["attempt"]))
            task = evidence_runtime.register_native(db, store, project, job, job["attempt"] + 1)
            db.execute("""UPDATE save_evidence SET epoch=?, subject=?, result_id=NULL
                          WHERE workspace_id=? AND project_id=? AND event_id=? AND task_id=?""",
                       (access.epoch, access.subject, *store.scope, job["event_id"], task["task_id"]))
        runtime._schedule(store, task, "")
    return dict(project_id=store.project_id, event_id=job["event_id"], task_id=task["task_id"])
