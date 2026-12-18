"""Persist the dispatch boundary and exact attempt controls (AD-3, ADR-0011, ADR-0031)."""

from contextlib import ExitStack
import json

from . import interview_recovery
from .execution_intent import CHAT_ROLE, _check_request, _json, _operation
from .native import NativeOutcome
from .native_process import process_state
from .gds_research import RESEARCH_ID
from .opencode_research import CHAT_AUTH_BLOCKERS, RESEARCH_AUTH_BLOCKERS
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


def transition(store, task: dict, status: str, diagnostic: str | None = None, *, session_id=None) -> dict:
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        saved = read(connection, store.scope, row)
        if row["status"] in ("completed", "cancelled", "awaiting_answer", "retryable", "unavailable"):
            return store._card(connection, row)
        if blocked(saved):
            if status in ACTIVE:
                status, diagnostic = row["status"], row["diagnostic"]
            else:
                status, diagnostic = "paused", stop_diagnostic(saved)
        elif status == "running" and saved is not None and not saved["uncertain"]:
            update(connection, store.scope, row, {"uncertain": 1})
        values = {"status": status, "diagnostic": diagnostic}
        if session_id is not None:
            if row["session_id"] not in (None, session_id):
                raise ProjectError("session_mismatch", "The executor returned a different native session.")
            values["session_id"] = session_id
        store._update(connection, task["task_id"], **values)
        return store._record(connection, task["task_id"])

def reconcile(store, connection, task, saved):
    # Older builds misclassified a connection loss between search and prompt.
    if (saved is not None and saved["uncertain"] and task["executor"] == "opencode"
            and task["status"] == "unavailable" and task["diagnostic"] == "executor_connection_failed"):
        store._update(connection, task["task_id"], status="paused", diagnostic="outcome_unknown")
        return store._record(connection, task["task_id"])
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


def _require_research_choice(connection, scope, project, task):
    from . import execution_choice, gds_execution_state

    workflow = gds_execution_state.read(connection, scope, task["task_id"])
    if workflow is not None and workflow["workflow_id"] == RESEARCH_ID:
        execution_choice.require_current(connection, scope, project, task, RESEARCH_ID)


def stale_diagnostic(row):
    from . import chat_inputs
    return chat_inputs.CHANGED if row["role"] == CHAT_ROLE else BASE_CHANGED


def dispatch_boundary(store, task, *, running=False):
    from . import chat_inputs, delivery_preflight, delivery_receipts, delivery_repair, gdd_focus, session_replacement

    with ExitStack() as pins, store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (connection, project, path):
        row = store._owned_attempt(connection, task)
        saved = read(connection, store.scope, row)
        allow_publication(saved)
        if row["status"] not in ("starting", "session_ready", "running"):
            raise ProjectError("operation_conflict", "The execution attempt no longer permits a dispatch.")
        first_handoff = saved is not None and not saved["uncertain"]
        if row["role"] == interview_recovery.interviews.COMMAND:
            from . import delivery_grill, interview_rounds
            window = interview_rounds.load(connection, store.scope, row)
            session = interview_recovery.interviews.lookup(connection, store.scope, window["interview_id"])
            if session and session.get("offer", {}).get("moment") == "preflight":
                current = delivery_grill.current(connection, store.scope, project, path, session["offer"]["task_id"])
                if not current or session["offer"] != current["offer"] or not interview_rounds.current(
                        connection, project, store.scope, window):
                    raise NativeOutcome("paused", "interview_superseded")
        if row["role"] == delivery_preflight.ROLE:
            delivery_receipts.before_send(store, connection, project, path, row, saved, pins)
        if row["role"] == delivery_repair.ROLE:
            delivery_repair.validate(store, connection, project, path, row, saved)
        if row["role"] == gdd_focus.ROLE:
            gdd_focus.validate(store, connection, path, row, saved)
        # A search and the subsequent prompt are separate handoffs within one attempt.
        try:
            _require_research_choice(connection, store.scope, project, row)
        except ProjectError as error:
            raise NativeOutcome("paused", error.code if first_handoff else "outcome_unknown") from error
        if not first_handoff and row["role"] == "local01-extract-mechanics":
            from .evidence_runtime import before_send
            before_send(connection, store.scope, project, row)
        if first_handoff:
            from .evidence_runtime import before_send, retry_revision
            before_send(connection, store.scope, project, row)
            session_replacement.initial_memory(connection, store.scope, project, row)
            if saved["generation"] and not retry_revision(connection, store.scope, project, row, saved):
                raise NativeOutcome("paused", stale_diagnostic(row))
            try:
                chat_inputs.require(connection, store, project, row, saved["prompt"])
            except ProjectError as error:
                raise NativeOutcome("paused", chat_inputs.CHANGED) from error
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


def research_auth_blocked(card):
    return (card["executor"] == "opencode" and card["status"] == "retryable"
            and card["diagnostic"] in RESEARCH_AUTH_BLOCKERS
            and card.get("gds", {}).get("workflow_id") == RESEARCH_ID
            and card.get("run", {}).get("dispatch_state") == "not_sent")


def can_retry_unsent(card):
    from . import chat_inputs

    from . import delivery_repair, gdd_focus, opencode_api
    from .delivery_preflight import ROLE
    if card.get("run", {}).get("dispatch_state") != "not_sent" or card["role"] in (ROLE, delivery_repair.ROLE, gdd_focus.ROLE, interview_recovery.interviews.COMMAND):
        return False
    status, diagnostic = card["status"], card["diagnostic"]
    if status == "paused" and diagnostic in (NOT_SENT, chat_inputs.CHANGED):
        return True
    if status == "paused" and diagnostic == "invalid_executor":
        from .mechanics import MECHANICS_ROLE
        from .pillars import PILLAR_ROLE
        return card["role"] in (MECHANICS_ROLE, PILLAR_ROLE)
    if card["executor"] != "opencode":
        return False
    if status == "paused":
        return diagnostic in opencode_api.BLOCKERS or diagnostic in CHAT_AUTH_BLOCKERS or (diagnostic == "outcome_unknown" and bool(card["session_id"]))
    return research_auth_blocked(card) or (card["role"] == CHAT_ROLE and status == "unavailable"
                                           and diagnostic == "executor_scope_unverified")


def control(store, body, *, inspect_only=False):
    from .operation_access import commit
    with commit():
        return _control(store, body, inspect_only)


def _control(store, body, inspect_only):
    from .execution_schema import initialize as initialize_execution

    _check_request(body, {"name", "project_id", "task_id", "operation_id", "action", "generation"})
    operation = _operation(body)
    action = body["action"]
    generation = body.get("generation")
    if type(generation) is not int or not -1 <= generation < 2**63:
        raise ProjectError("invalid_request", "Use the observed generation of the selected attempt.")
    if action not in ("stop", "recover", "reconcile", "retry_unsent", "cancel_unsent", "repeat_search"):
        raise ProjectError("invalid_request", "Choose a supported control for the exact execution operation.")
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        initialize_execution(connection)
        row = store._task(connection, body["task_id"])
        if row["role"] == "local01-extract-mechanics":
            from .mechanism_repeat import retired
            if retired(connection, store.scope, row["task_id"]):
                raise ProjectError("operation_conflict", "This original task is retained as history only.")
        if row["operation_id"] != operation:
            raise ProjectError("operation_conflict", "The original operation no longer owns the selected task.")
        saved = read(connection, store.scope, row)
        actual_generation = saved["generation"] if saved is not None else -1
        if actual_generation != generation:
            raise ProjectError("operation_conflict", "The selected execution attempt has changed.")
        card = store._reconcile(connection, row)
        row = store._task(connection, body["task_id"])
        from . import chat_inputs, session_replacement
        if action == "cancel_unsent":
            if (row["status"], row["diagnostic"]) == ("cancelled", chat_inputs.CANCELLED):
                return card, None
            if (row["role"] != CHAT_ROLE or row["status"] != "paused"
                    or row["diagnostic"] not in (chat_inputs.CHANGED, NOT_SENT)
                    or saved is None or saved["uncertain"] or observe_process(saved) in ("active", "unknown")):
                raise ProjectError("operation_conflict", "Only a verified unsent chat message can be cancelled.")
            session_replacement.require_initial_receipt(connection, store.scope, row)
            store._update(connection, row["task_id"], status="cancelled", diagnostic=chat_inputs.CANCELLED)
            return store._record(connection, row["task_id"]), None
        if action == "stop":
            if saved is None or blocked(saved) or row["status"] not in ACTIVE:
                return card, None
            if row["worker_id"] != store.worker_id:
                raise ProjectError("task_pending", "The original native process is still active or cannot be verified.")
            return _save_stop(store, connection, row, saved), None
        rechecking = (inspect_only and action == "reconcile" and row["role"] == "local01-extract-mechanics"
                      and row["status"] == "invalid_result" and row["diagnostic"] == "invalid_mechanics_result")
        if row["worker_id"] != store.worker_id and (row["status"] == "paused" or can_retry_unsent(card) or rechecking):
            observed = observe_process(saved)
            if observed in ("active", "unknown"):
                card["run"]["process_state"] = observed
                return card, None
            store._update(connection, row["task_id"], worker_id=store.worker_id)
            card = store._card(connection, store._task(connection, row["task_id"]))
        if inspect_only or action == "reconcile":
            return card, None
        if row["role"] == interview_recovery.interviews.COMMAND:
            raise ProjectError("interview_resume_denied", "Use the dedicated interview recovery controls.")
        if action == "repeat_search":
            from . import research_repeat
            if not research_repeat.allowed(store, connection, project, row):
                raise ProjectError("operation_conflict", "Cannot verify a paused search before model dispatch.")
        elif not can_retry_unsent(card) or observe_process(saved) in ("active", "unknown"):
            return card, None
        # Legacy recover may have been a check of this generation's write review.
        # Only a fresh, explicit retry can dispatch after that review has cleared.
        from . import execution_results
        if action == "recover" and execution_results.review_details(connection, store.scope, row, saved):
            return card, None
        _require_research_choice(connection, store.scope, project, row)
        try:
            session_replacement.require_retry_owner(store, connection, project, row, saved)
        except ProjectError as error:
            if error.code != session_replacement.CONTEXT_CHANGED:
                raise
            # The exact first attempt is still unsent. Reopening requires the original gap and a new choice.
            store._update(connection, row["task_id"], status="paused", diagnostic=error.code)
            return store._record(connection, row["task_id"]), None
        try:
            from .evidence_runtime import retry_revision
            if row["base_revision"] != project["revision"] and (
                    action != "retry_unsent" or not retry_revision(connection, store.scope, project, row, saved)):
                raise ProjectError("invalid_revision", "The original operation's base revision has changed.")
            chat_inputs.require(connection, store, project, row, saved["prompt"])
        except ProjectError as error:
            # A first-turn login or scope blocker has no cancel action. Expose the
            # verified unsent exit if the original chat can no longer be proved.
            replacement = session_replacement._replacement(connection, store.scope, row["task_id"])
            if (error.code not in (chat_inputs.CHANGED, "invalid_revision") or row["role"] != CHAT_ROLE
                    or replacement is not None and replacement["replacement_id"] == operation
                    or row["diagnostic"] in (NOT_SENT, chat_inputs.CHANGED)):
                raise
            store._update(connection, row["task_id"], status="paused", diagnostic=chat_inputs.CHANGED)
            return store._record(connection, row["task_id"]), None
        from .evidence_runtime import bound, check_input, require_grant
        job = bound(connection, store.scope, row)
        if row["diagnostic"] == "invalid_executor" and not (
                job and job["state"] == "unsent" and job["executor"] == row["executor"]
                and job["last_generation"] == generation and not job["last_sent"]):
            raise ProjectError("operation_conflict", "Verify the original unsent assessment before retrying.")
        if job:
            require_grant(store.scope, job)
            check_input(connection, store.scope, project, job)
        update(connection, store.scope, row, {"generation": saved["generation"] + 1, "uncertain": 0,
                                            "pid": None, "created": None, "stop_checkpoint": None})
        store._update(connection, row["task_id"], status="queued", diagnostic=None, worker_id=store.worker_id)
        return store._record(connection, row["task_id"]), saved["prompt"]
