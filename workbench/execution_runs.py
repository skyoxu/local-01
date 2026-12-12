"""Persist the dispatch boundary and exact attempt controls (AD-3, ADR-0011, ADR-0031)."""

import json

from . import interview_recovery
from .execution_intent import CHAT_ROLE, _check_request, _json, _operation
from .native import NativeOutcome
from .native_process import process_state
from .opencode_research import CHAT_AUTH_BLOCKERS
from .paths import ProjectError


CONTROL_ROUTE = "/api/projects/execution/control"
ACTIVE = ("queued", "starting", "session_ready", "running", "stopping")
NOT_SENT = "dispatch_not_sent"
BASE_CHANGED = "recovery_base_changed"


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_run (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, prompt TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
           uncertain INTEGER NOT NULL DEFAULT 0, pid INTEGER, created INTEGER, stop_checkpoint TEXT,
           PRIMARY KEY (workspace_id, project_id, task_id, operation_id))"""
    )


def register(connection, scope, task_id, intent):
    connection.execute(
        """INSERT INTO executor_run (workspace_id, project_id, task_id, operation_id, prompt)
           VALUES (?, ?, ?, ?, ?)""",
        (*scope, task_id, intent.operation_id, intent.prompt),
    )


def read(connection, scope, task):
    return connection.execute(
        """SELECT * FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=?""",
        (*scope, task["task_id"], task["operation_id"]),
    ).fetchone()


def update(connection, scope, task, values):
    connection.execute(
        f"""UPDATE executor_run SET {', '.join(f'{field}=?' for field in values)}
            WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=?""",
        (*values.values(), *scope, task["task_id"], task["operation_id"]),
    )


def public(saved):
    if saved is None:
        return None
    result = {"generation": saved["generation"], "dispatch_state": "uncertain" if saved["uncertain"] else "not_sent"}
    if saved["pid"] is not None:
        result["native_pid"] = saved["pid"]
    if saved["stop_checkpoint"]:
        result["stop_checkpoint"] = json.loads(saved["stop_checkpoint"])
    return result


def same_generation(task, saved):
    observed = task.get("run")
    return (observed["generation"] if observed else None) == (saved["generation"] if saved else None)


def blocked(saved):
    return saved is not None and saved["stop_checkpoint"] is not None


def interrupt(task, saved):
    local = interview_recovery.interrupted_diagnostic(task)
    if saved is not None and not saved["uncertain"]:
        return interview_recovery.NOT_DISPATCHED if task["role"] == interview_recovery.interviews.COMMAND else NOT_SENT
    if saved is not None and saved["uncertain"]:
        return interview_recovery.OUTCOME_UNKNOWN
    return local


def stop_diagnostic(saved):
    return "stopped_outcome_unknown" if saved["uncertain"] else NOT_SENT


def allow_publication(saved):
    if blocked(saved):
        raise NativeOutcome("paused", stop_diagnostic(saved))


def observe_process(saved):
    if saved is None or saved["pid"] is None:
        return "untracked"
    return process_state(saved["pid"], saved["created"])


def reconcile(store, connection, task, saved):
    if task["worker_id"] == store.worker_id or task["status"] not in ACTIVE:
        return store._card(connection, task)
    observed = observe_process(saved)
    if observed in ("active", "unknown"):
        card = store._card(connection, task)
        card["run"]["process_state"] = observed
        return card
    diagnostic = stop_diagnostic(saved) if blocked(saved) else interrupt(task, saved)
    store._update(connection, task["task_id"], status="paused", diagnostic=diagnostic, worker_id=store.worker_id)
    return store._record(connection, task["task_id"])


def dispatch_boundary(store, task, *, running=False):
    from . import session_replacement

    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        row = store._owned_attempt(connection, task)
        saved = read(connection, store.scope, row)
        allow_publication(saved)
        if row["status"] not in ("starting", "session_ready", "running"):
            raise ProjectError("operation_conflict", "The execution attempt no longer permits a dispatch.")
        first_handoff = saved is not None and not saved["uncertain"]
        if first_handoff:
            session_replacement.initial_memory(connection, store.scope, project, row)
            if saved["generation"] and row["base_revision"] != project["revision"]:
                raise NativeOutcome("paused", BASE_CHANGED)
            update(connection, store.scope, row, {"uncertain": 1})
        if running:
            store._update(connection, row["task_id"], status="running", diagnostic=None)
        return store._record(connection, row["task_id"]), first_handoff


def withdraw_before_handoff(store, task):
    """The owner observed cancellation before entering the native call."""
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        run = read(connection, store.scope, row)
        if run is None or not run["uncertain"]:
            raise ProjectError("operation_conflict", "No dispatch boundary belongs to the selected attempt.")
        update(connection, store.scope, row, {"uncertain": 0})
        diagnostic = interrupt(row, {**dict(run), "uncertain": 0})
        store._update(connection, row["task_id"], status="paused", diagnostic=diagnostic)
        return store._record(connection, row["task_id"])


def track_process(store, task, pid, created):
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        if read(connection, store.scope, row) is not None:
            update(connection, store.scope, row, {"pid": pid, "created": created})
        return store._record(connection, row["task_id"])


def _save_stop(store, connection, row, saved):
    cursor = connection.execute(
        """SELECT MAX(cursor) FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?""",
        (*store.scope, row["task_id"]),
    ).fetchone()[0]
    card = store._card(connection, row)
    checkpoint = {"cursor": cursor, "status": row["status"], "session_id": row["session_id"]}
    if card.get("gds", {}).get("checkpoint") is not None:
        checkpoint["gds"] = card["gds"]["checkpoint"]
    update(connection, store.scope, row, {"stop_checkpoint": _json(checkpoint)})
    status = "stopping" if row["status"] != "queued" else "paused"
    diagnostic = "stop_requested" if status == "stopping" else stop_diagnostic(saved)
    store._update(connection, row["task_id"], status=status, diagnostic=diagnostic)
    return store._record(connection, row["task_id"])


def control(store, body, *, inspect_only=False):
    from .execution_schema import initialize as initialize_execution

    _check_request(body, {"name", "project_id", "task_id", "operation_id", "action", "generation"})
    operation = _operation(body)
    action = body["action"]
    generation = body.get("generation")
    if type(generation) is not int or not -1 <= generation < 2**63:
        raise ProjectError("invalid_request", "Use the observed generation of the selected attempt.")
    if action not in ("stop", "recover"):
        raise ProjectError("invalid_request", "Choose whether to stop or recover the exact execution operation.")
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        initialize_execution(connection)
        row = store._task(connection, body["task_id"])
        if row["operation_id"] != operation:
            raise ProjectError("operation_conflict", "The original operation no longer owns the selected task.")
        saved = read(connection, store.scope, row)
        actual_generation = saved["generation"] if saved is not None else -1
        if actual_generation != generation:
            raise ProjectError("operation_conflict", "The selected execution attempt has changed.")
        card = store._reconcile(connection, row)
        row = store._task(connection, body["task_id"])
        if action == "stop":
            if saved is None or blocked(saved) or row["status"] not in ACTIVE:
                return card, None
            if row["worker_id"] != store.worker_id:
                raise ProjectError("task_pending", "The original native process is still active or cannot be verified.")
            return _save_stop(store, connection, row, saved), None
        if row["worker_id"] != store.worker_id and row["status"] == "paused":
            observed = observe_process(saved)
            if observed in ("active", "unknown"):
                card["run"]["process_state"] = observed
                return card, None
            store._update(connection, row["task_id"], worker_id=store.worker_id)
            card = store._record(connection, row["task_id"])
        if inspect_only:
            return card, None
        if row["role"] == interview_recovery.interviews.COMMAND:
            raise ProjectError("interview_resume_denied", "Use the dedicated interview recovery controls.")
        opencode_chat = row["role"] == CHAT_ROLE and row["executor"] == "opencode"
        status, diagnostic = row["status"], row["diagnostic"]
        paused_unsent = status == "paused" and (diagnostic == NOT_SENT or
                                                (row["executor"] == "opencode" and diagnostic in CHAT_AUTH_BLOCKERS))
        scope_blocked = opencode_chat and (status, diagnostic) == ("unavailable", "executor_scope_unverified")
        if (saved is None or saved["uncertain"] or not (paused_unsent or scope_blocked)
                or observe_process(saved) in ("active", "unknown")):
            return card, None
        from . import session_replacement

        session_replacement.require_initial_receipt(connection, store.scope, row)
        if row["base_revision"] != project["revision"]:
            raise ProjectError("invalid_revision", "The original operation's base revision has changed.")
        update(connection, store.scope, row, {"generation": saved["generation"] + 1,
                                            "pid": None, "created": None, "stop_checkpoint": None})
        store._update(connection, row["task_id"], status="queued", diagnostic=None, worker_id=store.worker_id)
        return store._record(connection, row["task_id"]), saved["prompt"]
