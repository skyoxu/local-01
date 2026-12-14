"""Reconcile the original interview attempt without widening general execution recovery (AD-3, AD-4)."""

from datetime import datetime, timezone
from hashlib import sha256
import json

from . import interviews
from .execution_intent import ExecutionIntent, _check_request, _operation, _revision
from .interview_rounds import load, current
from .interview_evidence import collect
from .native import NativeOutcome
from .paths import ProjectError


NOT_DISPATCHED = "interview_not_dispatched"
OUTCOME_UNKNOWN = "outcome_unknown"
SUPERSEDED = "interview_superseded"
_IN_PROGRESS = {"queued", "starting", "session_ready", "running", "stopping"}
EVIDENCE_FAILED = "interview_evidence_failed"


def interrupted_diagnostic(task):
    return NOT_DISPATCHED if task["role"] == interviews.COMMAND and task["status"] == "queued" else OUTCOME_UNKNOWN


def task_state(connection, scope, task_id, worker_id=None):
    row = connection.execute(
        """SELECT task_id, role, operation_id, executor, status, diagnostic, worker_id, session_id, directory
           FROM executor_task WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, task_id),
    ).fetchone()
    if row is None or row["role"] != interviews.COMMAND:
        return {"task_id": task_id, "status": "paused", "diagnostic": OUTCOME_UNKNOWN, "owned": False,
                "generation": -1, "retry_allowed": False}
    from . import execution_runs

    run_table = connection.execute("SELECT 1 FROM sqlite_master WHERE name='executor_run'").fetchone()
    saved = execution_runs.read(connection, scope, row) if run_table else None
    return _observed_task(connection, scope, row, saved, worker_id)[0]


def _observed_task(connection, scope, row, saved, worker_id):
    from . import execution_runs

    task = {key: row[key] for key in ("task_id", "role", "operation_id", "executor", "status", "diagnostic", "session_id")}
    process = None
    task["generation"] = saved["generation"] if saved is not None else -1
    if worker_id is not None and row["worker_id"] != worker_id and task["status"] in _IN_PROGRESS:
        process = execution_runs.observe_process(saved)
        if process not in ("active", "unknown"):
            diagnostic = execution_runs.stop_diagnostic(saved) if execution_runs.blocked(saved) else execution_runs.interrupt(task, saved)
            task.update(status="paused", diagnostic=diagnostic)
    if task["diagnostic"] == execution_runs.NOT_SENT and saved is not None and not saved["uncertain"]:
        task["diagnostic"] = NOT_DISPATCHED
    if task["status"] == "paused" and process is None:
        process = execution_runs.observe_process(saved)
    task["owned"] = row["role"] == interviews.COMMAND
    task["retry_allowed"] = (
        task["owned"] and task["status"] == "paused" and task["diagnostic"] == NOT_DISPATCHED
        and process not in ("active", "unknown") and (saved is None or not saved["uncertain"])
        and _confirmed_session(connection, scope, row, saved)
    )
    return task, process


def _verify(connection, project, scope, path, window):
    if not current(connection, project, scope, window):
        return False
    session = interviews.lookup(connection, scope, window["interview_id"])
    candidates, _ = collect(connection, scope, path, session, freeze=False)
    available = {item["id"]: item for item in candidates}
    return all(item == available.get(item["id"]) for item in window["candidates"])


def before_dispatch(store, task):
    with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
        row = store._owned_attempt(db, task)
        window = load(db, store.scope, row)
        try:
            valid = _verify(db, project, store.scope, path, window)
        except ProjectError as error:
            raise NativeOutcome("paused", EVIDENCE_FAILED) from error
        if not valid:
            raise NativeOutcome("paused", SUPERSEDED)
        return window


def _operation_receipt(connection, scope, operation, fingerprint):
    if not interviews._exists(connection):
        return None
    row = connection.execute(
        "SELECT input, receipt FROM interview_operation WHERE workspace_id=? AND project_id=? AND id=?",
        (*scope, operation),
    ).fetchone()
    if row is None:
        return None
    if row["input"] != fingerprint:
        raise ProjectError("operation_conflict", "This operation ID already belongs to another interview request.")
    return json.loads(row["receipt"])


def _validate(body):
    required = {"name", "project_id", "action", "operation_id", "base_revision", "interview_id", "version", "task_id"}
    action = body.get("action")
    if action == "close_attempt":
        required.add("reason")
    elif action != "retry_dispatch":
        raise ProjectError("invalid_request", "Choose how to handle the original interview attempt.")
    _check_request(body, required, {"generation"})
    if "generation" in body and (type(body["generation"]) is not int or not -1 <= body["generation"] < 2**63):
        raise ProjectError("invalid_request", "Use the observed generation of the interview attempt.")
    if not isinstance(body["interview_id"], str) or type(body["version"]) is not int or not 0 <= body["version"] < 2**63:
        raise ProjectError("invalid_request", "Use the observed interview identity and version.")
    if action == "close_attempt" and (not isinstance(body["reason"], str) or not 1 <= len(body["reason"].strip()) <= 1000):
        raise ProjectError("invalid_request", "Record the reason for closing the prior attempt in up to 1000 characters.")
    return _operation(body), _revision(body)


def _restore_legacy_dispatch(connection, scope, row, window):
    from . import execution_runs

    intent = ExecutionIntent(row["operation_id"], "", row["base_revision"], None, role=interviews.COMMAND,
                             interview_window=(window["interview_id"], window["version"] - 1))
    attempt = connection.execute(
        """SELECT fingerprint FROM executor_attempt WHERE workspace_id=? AND project_id=?
           AND task_id=? AND operation_id=?""", (*scope, row["task_id"], row["operation_id"]),
    ).fetchone()
    active = connection.execute(
        """SELECT 1 FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(task, '$.operation_id')=? AND json_extract(task, '$.status')
           IN ('starting','session_ready','running','stopping') LIMIT 1""",
        (*scope, row["task_id"], row["operation_id"]),
    ).fetchone()
    if attempt is None or attempt["fingerprint"] != intent.fingerprint or active is not None:
        raise ProjectError("interview_outcome_unknown", "The original legacy dispatch cannot be verified as unsent.")
    execution_runs.register(connection, scope, row["task_id"], intent)
    return execution_runs.read(connection, scope, row)


def _confirmed_session(connection, scope, row, run):
    if row["session_id"] is None:
        return True
    if row["executor"] != "opencode" or run is None or run["uncertain"]:
        return False
    verified = connection.execute(
        """SELECT 1 FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(task, '$.operation_id')=? AND json_extract(task, '$.session_id')=?
           AND json_extract(task, '$.directory')=? AND json_extract(task, '$.status')='session_ready' LIMIT 1""",
        (*scope, row["task_id"], row["operation_id"], row["session_id"], row["directory"]),
    ).fetchone()
    return verified is not None


def recover(store, body):
    from . import execution_runs
    from .execution_schema import initialize

    operation, revision = _validate(body)
    fingerprint = sha256(("interview recovery/" + interviews.pack(body)).encode("utf-8")).hexdigest()
    with store.index.project_transaction(store.name, store.project_id, include_path=True) as (connection, project, path):
        initialize(connection)
        receipt = _operation_receipt(connection, store.scope, operation, fingerprint)
        if receipt is not None:
            return receipt, None
        session = interviews.lookup(connection, store.scope, body["interview_id"])
        if (session is None or session["status"] not in interviews.OPEN or session["id"] != body["interview_id"]
                or session["version"] != body["version"] or project["revision"] != revision
                or (session["in_flight"] or {}).get("task_id") != body["task_id"]):
            raise ProjectError("interview_changed", "Open the current interview and inspect its original attempt.")
        if "offer" in session and ("generation" not in body or not interviews._current(connection, store.scope, session)):
            raise ProjectError("interview_changed", "Review the original stage, source and attempt generation.")
        row = store._task(connection, body["task_id"])
        saved = execution_runs.read(connection, store.scope, row)
        observed, process = _observed_task(connection, store.scope, row, saved, store.worker_id)
        if body.get("generation", observed["generation"]) != observed["generation"]:
            raise ProjectError("operation_conflict", "The selected interview attempt has changed.")
        if observed["status"] != "paused" or process in ("active", "unknown"):
            raise ProjectError("task_pending", "Wait for the known original interview task or inspect its outcome.")
        task = None
        if body["action"] == "retry_dispatch":
            if not observed["retry_allowed"]:
                raise ProjectError("interview_outcome_unknown", "The prior dispatch cannot be confirmed as unsent.")
            window = load(connection, store.scope, row)
            if not _verify(connection, project, store.scope, path, window):
                raise ProjectError("interview_source_changed", "The original question window or evidence has changed.")
            if saved is None:
                saved = _restore_legacy_dispatch(connection, store.scope, row, window)
            if saved["uncertain"]:
                raise ProjectError("interview_outcome_unknown", "The prior dispatch cannot be confirmed as unsent.")
            execution_runs.update(connection, store.scope, row, {"generation": saved["generation"] + 1,
                                                                 "pid": None, "created": None, "stop_checkpoint": None})
            version = session["version"] + 1
            session.pop("flight_version", None)
            interviews.save(connection, store.scope, {**session, "version": version,
                            "updated_utc": datetime.now(timezone.utc).isoformat()})
            connection.execute(
                "UPDATE interview_dispatch SET data=? WHERE workspace_id=? AND project_id=? AND task_id=?",
                (interviews.pack({**window, "version": version}), *store.scope, row["task_id"]),
            )
            store._update(connection, row["task_id"], status="queued", diagnostic=None, worker_id=store.worker_id)
            task = store._record(connection, row["task_id"])
            status = "queued"
        else:
            closed = {"task": observed, "reason": body["reason"].strip(), "operation_id": operation,
                      "closed_utc": datetime.now(timezone.utc).isoformat()}
            session.pop("flight_version", None)
            updated = {**session, "version": session["version"] + 1, "updated_utc": closed["closed_utc"],
                       "in_flight": None, "closed_attempts": [*session.get("closed_attempts", ()), closed]}
            interviews.save(connection, store.scope, updated)
            status = "attempt_closed"
        receipt = {"project_id": store.project_id, "interview_id": session["id"], "operation_id": operation,
                   "task_id": body["task_id"], "status": status,
                   "generation": task["run"]["generation"] if task is not None else observed["generation"]}
        connection.execute("INSERT INTO interview_operation VALUES (?, ?, ?, ?, ?)",
                           (*store.scope, operation, fingerprint, interviews.pack(receipt)))
        return receipt, task
