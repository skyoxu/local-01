"""Keep verified native history gaps and explicit replacements bound to their original project (AD-3, AD-4)."""

from pathlib import Path
from hashlib import sha256
import json

from . import execution_choice, execution_runs, gds_execution_state, project_options, session_memory
from .design_flow import DESIGN_FLOW_ROLE
from .execution_intent import CHAT_ROLE, ExecutionIntent, _check_request, _json, _operation, _ROLE
from .gds_research import RESEARCH_ID
from .gds_sources import current_design_inputs
from .gds_workflow import WorkflowRequest
from .native import NativeOutcome
from .paths import ProjectError


REPLACE_ROUTE = "/api/projects/execution/replace-session"
MISSING = {"opencode": "opencode_history_missing", "codex": "codex_history_missing"}
CONTEXT_CHANGED = "replacement_context_changed"
_REOPENABLE = {"no_model_available", CONTEXT_CHANGED, execution_runs.NOT_SENT, execution_runs.BASE_CHANGED}


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_history_gap (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, proof TEXT NOT NULL, replacement_id TEXT, replacement_task_id TEXT,
           memory TEXT, PRIMARY KEY (workspace_id, project_id, task_id, operation_id),
           UNIQUE (workspace_id, project_id, replacement_id),
           UNIQUE (workspace_id, project_id, replacement_task_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_replacement_attempt (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           replacement_id TEXT NOT NULL, replacement_task_id TEXT NOT NULL, memory TEXT NOT NULL,
           previous_id TEXT, previous_generation INTEGER,
           PRIMARY KEY (workspace_id, project_id, replacement_id),
           UNIQUE (workspace_id, project_id, replacement_task_id))"""
    )


def _gap(connection, scope, task):
    return connection.execute(
        """SELECT * FROM executor_history_gap WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=?""",
        (*scope, task["task_id"], task["operation_id"]),
    ).fetchone()


def has_gap(connection, scope, task):
    return _gap(connection, scope, task) is not None


def _saved_replacement(connection, scope, key, identity):
    fields = "attempt.replacement_id, attempt.replacement_task_id, attempt.memory, attempt.previous_id, attempt.previous_generation"
    saved = connection.execute(
        f"""SELECT attempt.task_id, attempt.operation_id, gap.proof, gap.replacement_id AS current_replacement_id, {fields}
            FROM executor_replacement_attempt AS attempt
            JOIN executor_history_gap AS gap USING (workspace_id, project_id, task_id, operation_id)
            WHERE attempt.workspace_id=? AND attempt.project_id=? AND attempt.{key}=?""",
        (*scope, identity),
    ).fetchone()
    if saved is not None:
        return saved
    return connection.execute(
        f"""SELECT task_id, operation_id, proof, replacement_id, replacement_task_id, memory,
                  NULL AS previous_id, NULL AS previous_generation, replacement_id AS current_replacement_id
            FROM executor_history_gap WHERE workspace_id=? AND project_id=? AND {key}=?""",
        (*scope, identity),
    ).fetchone()


def _replacement(connection, scope, task_id):
    return _saved_replacement(connection, scope, "replacement_task_id", task_id)


def _link(connection, scope, gap, replacement, child, memory, previous=None, generation=None):
    connection.execute(
        """INSERT INTO executor_replacement_attempt
           (workspace_id,project_id,task_id,operation_id,replacement_id,replacement_task_id,memory,
            previous_id,previous_generation) VALUES (?,?,?,?,?,?,?,?,?)
           ON CONFLICT(workspace_id,project_id,replacement_id) DO NOTHING""",
        (*scope, gap["task_id"], gap["operation_id"], replacement, child, memory, previous, generation),
    )


def public(connection, scope, task, run):
    own = _gap(connection, scope, task)
    previously = _replacement(connection, scope, task["task_id"])
    detail = {}
    if own:
        detail["history_gap"] = json.loads(own["proof"])
        if own["replacement_task_id"]:
            detail["history_gap"]["replacement_task_id"] = own["replacement_task_id"]
    if previously:
        proof = json.loads(previously["proof"])
        memory = json.loads(previously["memory"])
        detail["replacement"] = {**proof, "memory_revision": memory["revision"],
                                 "reopenable": (previously["current_replacement_id"] == task["operation_id"]
                                                and _can_reopen(task, run)),
                                 "sources": [{key: value for key, value in item.items() if key != "text"}
                                             for item in memory["design_sources"]]}
        if previously["replacement_id"] == task["operation_id"] and task["diagnostic"] == execution_runs.NOT_SENT:
            detail["replacement"]["initial_retry"] = detail["replacement"]["reopenable"]
        if previously["replacement_id"] == task["operation_id"] and task["diagnostic"] == "chat_context_changed":
            detail["replacement"]["initial_retry"] = previously["current_replacement_id"] == task["operation_id"]
    return detail


def _current_workflow_source(connection, scope, task, source_id):
    return any((item["id"], item["revision"]) == (source_id, task["base_revision"])
               for item in current_design_inputs(connection, scope[1], scope[0]))


def initial_memory(connection, scope, project, task):
    entry = _replacement(connection, scope, task["task_id"])
    if entry is None or entry["replacement_id"] != task["operation_id"]:
        return None
    memory = json.loads(entry["memory"])
    workflow = gds_execution_state.read(connection, scope, task["task_id"])
    current = _memory(connection, project, scope, task["role"], json.loads(entry["proof"]))
    if (memory["project_id"] != scope[1] or memory["revision"] != project["revision"]
            or memory != current
            or (workflow is not None and workflow["source_id"] is not None
                and not _current_workflow_source(connection, scope, task, workflow["source_id"]))):
        raise NativeOutcome("paused", CONTEXT_CHANGED)
    return memory


def memory(store, task):
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        row = store._owned_attempt(connection, task)
        return initial_memory(connection, store.scope, project, row)


def require_retry_owner(store, connection, project, task, run):
    """AD-8: only the current, proven unsent first operation may retry before publication."""
    entry = _replacement(connection, store.scope, task["task_id"])
    if entry is None or entry["replacement_id"] != task["operation_id"]:
        return require_initial_receipt(connection, store.scope, task)
    original = store._task(connection, entry["task_id"])
    gap = _gap(connection, store.scope, original)
    proof = json.loads(entry["proof"])
    prior = execution_runs.read(connection, store.scope, original)
    if (gap is None or gap["replacement_task_id"] != task["task_id"]
            or gap["replacement_id"] != task["operation_id"] or run["uncertain"]
            or prior is None or prior["uncertain"] or prior["prompt"] != run["prompt"]
            or original["status"] != "missing_session" or original["role"] != task["role"]
            or original["executor"] != task["executor"] or original["session_id"] != proof["original_session_id"]
            or original["operation_id"] != proof["operation_id"] or original["task_id"] != proof["original_task_id"]
            or Path(original["directory"]) != store.private_root / "tasks" / original["task_id"]
            or Path(task["directory"]) != store.private_root / "tasks" / task["task_id"]):
        raise ProjectError("session_reopen_required", "Check the current replacement and its original session.")
    try:
        initial_memory(connection, store.scope, project, task)
    except NativeOutcome as error:
        raise ProjectError(CONTEXT_CHANGED, "The verified replacement context has changed.") from error


def require_initial_receipt(connection, scope, task):
    entry = _replacement(connection, scope, task["task_id"])
    if entry is None:
        return
    published = connection.execute(
        """SELECT 1 FROM executor_result_write WHERE workspace_id=? AND project_id=?
           AND task_id=? AND operation_id=? AND published=1 LIMIT 1""",
        (*scope, task["task_id"], entry["replacement_id"]),
    ).fetchone()
    if published is None:
        raise ProjectError("session_reopen_required", "Confirm the initial replacement outcome and explicitly reopen it if unsent.")


def _memory(connection, project, scope, role, proof):
    if role == CHAT_ROLE:
        from . import project_chat_recovery

        return project_chat_recovery.memory(connection, project, scope, proof)
    return session_memory.collect(connection, project, scope, proof["last_checkpoint"])


def _prior_receipt(connection, scope, row, identity):
    from .chat_inputs import CANCELLED

    skipped = set()
    events = connection.execute(
        """SELECT cursor, task FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(task, '$.session_id')=? AND json_extract(task, '$.operation_id')<>?
           ORDER BY cursor DESC""", (*scope, row["task_id"], identity, row["operation_id"]),
    )
    for prior in events:
        event = json.loads(prior["task"])
        if event["operation_id"] in skipped:
            continue
        if (row["role"] == event.get("role") == CHAT_ROLE and event["status"] == "cancelled"
                and event.get("diagnostic") == CANCELLED and event.get("run", {}).get("dispatch_state") == "not_sent"):
            skipped.add(event["operation_id"])
            continue
        return prior


def record_gap(store, task, reason):
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        run = execution_runs.read(connection, store.scope, row)
        execution_runs.allow_publication(run)
        identity = row["session_id"]
        prior = _prior_receipt(connection, store.scope, row, identity)
        if (row["role"] not in (_ROLE, DESIGN_FLOW_ROLE, CHAT_ROLE) or identity is None or task["session_id"] != identity
                or reason != MISSING.get(row["executor"]) or run is None or run["uncertain"] or prior is None):
            return None
        original = json.loads(prior["task"])
        fields = ("role", "executor", "directory")
        if row["role"] != CHAT_ROLE:
            fields += ("base_revision",)
        elif original["status"] != "completed":
            return None
        if tuple(original.get(key) for key in fields) != tuple(row[key] for key in fields):
            return None
        gds = original.get("gds", {}).get("checkpoint")
        checkpoint = {"cursor": prior["cursor"], "status": original["status"]}
        if gds:
            checkpoint["gds"] = {key: gds.get(key) for key in ("id", "step", "question", "choices", "completed_steps")}
        verified = connection.execute(
            """SELECT result_id FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?
               ORDER BY sequence DESC LIMIT 1""", (*store.scope, row["task_id"]),
        ).fetchone()
        if verified:
            checkpoint["result_id"] = verified["result_id"]
        proof = {"original_task_id": row["task_id"], "operation_id": row["operation_id"],
                 "original_operation_id": original["operation_id"], "original_session_id": identity,
                 "executor": row["executor"], "base_revision": row["base_revision"],
                 "reason": reason, "last_checkpoint": checkpoint}
        connection.execute(
            """INSERT INTO executor_history_gap (workspace_id,project_id,task_id,operation_id,proof)
               VALUES (?,?,?,?,?)""", (*store.scope, row["task_id"], row["operation_id"], _json(proof)),
        )
        store._update(connection, row["task_id"], status="missing_session", diagnostic=reason)
        return store._record(connection, row["task_id"])


def _workflow(connection, scope, project, original):
    saved = gds_execution_state.read(connection, scope, original["task_id"])
    if saved is None:
        return None, None
    workflow = saved["workflow_id"]
    if workflow == RESEARCH_ID:
        raise ProjectError("session_replacement_denied", "A project-memory replacement cannot continue a public research turn.")
    if workflow in project_options.WORKFLOW_OPTIONS:
        execution_choice.require_current(connection, scope, project, original, workflow)
        project_options.require_workflow(project, workflow)
    source = saved["source_id"]
    if source is None and original["base_revision"] != project["revision"]:
        raise ProjectError("session_replacement_denied", "Reconcile the workflow's saved checkpoint with the current draft.")
    if source is not None and not _current_workflow_source(connection, scope, original, source):
        raise ProjectError("session_replacement_denied", "The workflow's saved source is no longer current.")
    return WorkflowRequest.parse(workflow, saved["mode"], source), saved


def _copy_checkpoint(connection, scope, original, replacement_task_id, replacement_id):
    checkpoint = json.loads(original["checkpoint"])
    checkpoint["id"] = sha256(f'{replacement_task_id}/{replacement_id}/{checkpoint["step"]}'.encode("ascii")).hexdigest()
    connection.execute(
        """UPDATE executor_gds SET checkpoint=?, initial_prompt=?, attempt_no=?
           WHERE workspace_id=? AND project_id=? AND task_id=?""",
        (_json(checkpoint), original["initial_prompt"], original["attempt_no"], *scope, replacement_task_id),
    )


def _can_reopen(task, run):
    if run is None or run["uncertain"] or task["status"] not in ("paused", "unavailable"):
        return False
    startup_failed = (task["executor"] == "opencode" and task["session_id"] is None and run["pid"] is not None
                      and task["status"] == "unavailable" and task["diagnostic"] == "executor_start_failed")
    return ((task["diagnostic"] in _REOPENABLE or startup_failed)
            and execution_runs.observe_process(run) not in ("active", "unknown"))


def _reopen_generation(connection, store, gap, previous, generation):
    if previous is None and gap["replacement_id"] is None:
        return
    if previous is None or previous != gap["replacement_id"]:
        raise ProjectError("operation_conflict", "The observed replacement operation is no longer current.")
    prior = store._task(connection, gap["replacement_task_id"])
    observed = store._reconcile(connection, prior)
    run = execution_runs.read(connection, store.scope, prior)
    if (prior["operation_id"] != previous or run is None or run["generation"] != generation):
        raise ProjectError("operation_conflict", "The observed replacement attempt has changed.")
    if not observed.get("replacement", {}).get("reopenable"):
        raise ProjectError("session_replacement_denied", "The prior replacement is active, settled, or not confirmed unsent.")
    old = _replacement(connection, store.scope, prior["task_id"])
    _link(connection, store.scope, gap, previous, prior["task_id"], old["memory"],
          old["previous_id"], old["previous_generation"])
    return prior["task_id"]


def replace_session(store, body):
    from .execution_history import operation_receipt
    from .execution_schema import initialize as initialize_execution

    _check_request(body, {"name", "project_id", "task_id", "operation_id", "session_id", "replacement_id"},
                   {"previous_replacement_id", "generation"})
    original_operation = _operation(body)
    replacement = _operation({"operation_id": body["replacement_id"]})
    previous = body.get("previous_replacement_id")
    generation = body.get("generation")
    if "previous_replacement_id" in body or "generation" in body:
        previous = _operation({"operation_id": previous})
        if type(generation) is not int or not 0 <= generation < 2**63:
            raise ProjectError("invalid_request", "Use the observed generation of the prior replacement.")
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        initialize_execution(connection)
        original = store._task(connection, body["task_id"])
        gap = _gap(connection, store.scope, original)
        if original["operation_id"] != original_operation or original["session_id"] != body["session_id"]:
            raise ProjectError("session_mismatch", "The original execution session does not match this request.")
        if gap is None or original["status"] != "missing_session":
            raise ProjectError("session_replacement_denied", "The native executor has not confirmed that this exact history is missing.")
        proof = json.loads(gap["proof"])
        if (proof["original_session_id"] != original["session_id"] or proof["reason"] != MISSING.get(original["executor"])
                or Path(original["directory"]) != store.private_root / "tasks" / original["task_id"]):
            raise ProjectError("session_mismatch", "The original execution session belongs to a different scope.")
        replay = _saved_replacement(connection, store.scope, "replacement_id", replacement)
        if replay is not None:
            if (replay["task_id"], replay["operation_id"], replay["previous_id"], replay["previous_generation"]) != (
                    original["task_id"], original_operation, previous, generation):
                raise ProjectError("operation_conflict", "This replacement ID belongs to another request.")
            return operation_receipt(store, connection, replacement, replay["replacement_task_id"]), None
        old_replacement = _reopen_generation(connection, store, gap, previous, generation)
        existing = connection.execute(
            "SELECT 1 FROM executor_attempt WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*store.scope, replacement),
        ).fetchone()
        if existing is not None:
            raise ProjectError("operation_conflict", "The replacement operation ID is already in use.")
        run = execution_runs.read(connection, store.scope, original)
        if run is None or run["uncertain"]:
            raise ProjectError("session_replacement_denied", "The original dispatch must be reconciled first.")
        workflow, saved = _workflow(connection, store.scope, project, original)
        snapshot = _memory(connection, project, store.scope, original["role"], proof)
        base = original["base_revision"] if workflow is not None and workflow.source_id is not None else project["revision"]
        point = json.loads(saved["checkpoint"]) if saved else {}
        if workflow and workflow.id == "gds-gdd" and workflow.mode != "validate":
            gds_execution_state.verify_dispatch(connection, store.scope, saved, point)
            if not point.get("gdd_brief"):
                raise ProjectError("gdd_brief_required", "Start a new GDD from a selected brief.")
        intent = ExecutionIntent(replacement, run["prompt"], base, None, workflow, role=original["role"],
                                 brief_version=point.get("gdd_brief", {}).get("version_id"))
        child_id = store._insert_task(connection, intent, original["executor"], project)
        store._insert_attempt(connection, child_id, intent)
        if saved is not None:
            from .mention_bindings import retry_answer

            retry_answer(connection, store.scope, original, workflow.id, replacement)
            _copy_checkpoint(connection, store.scope, saved, child_id, replacement)
        frozen = _json(snapshot)
        _link(connection, store.scope, gap, replacement, child_id, frozen, previous, generation)
        if original["role"] == CHAT_ROLE:
            from . import chat_inputs, project_chat_recovery

            chat_inputs.freeze_replacement(connection, store, project, original, run["prompt"], child_id, replacement)
            project_chat_recovery.link(connection, store.scope, proof, child_id, old_replacement)
        connection.execute(
            """UPDATE executor_history_gap SET replacement_id=?, replacement_task_id=?, memory=?
               WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=?""",
            (replacement, child_id, frozen, *store.scope, original["task_id"], original_operation),
        )
        store._update(connection, original["task_id"])
        store._record(connection, original["task_id"])
        if old_replacement is not None:
            store._record(connection, old_replacement)
        return store._record(connection, child_id), intent.prompt
