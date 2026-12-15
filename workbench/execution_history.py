"""Read project task events and results with one consistent choice snapshot (AD-1, AD-3, AD-6, ADR-0031)."""

import json

from . import project_child_chat, execution_choice, gds_execution_state as gds_state, mechanics_state, pillars_decisions, project_options
from .execution_intent import _ROLE, _check_request, _operation
from .execution_schema import initialize
from .gds_publications import verified_groups
from .gds_sources import list_design_inputs
from .interviews import COMMAND as INTERVIEW_ROLE
from .mechanics import MECHANICS_ROLE
from .narrative_options import FIT_FIELD
from .paths import ProjectError
from .pillars import PILLAR_ROLE


_EVENT_LIMIT = 200
_SNAPSHOT_LIMIT = 50


_CARDS = ("workspace_id", "project_id", "task_id", "role", "base_revision", "executor", "directory",
          "session_id", "status", "diagnostic", "operation_id", "updated_utc")


def task_card(connection, owner, row) -> dict:
    from . import execution_results, execution_runs, pillars_state, session_replacement

    task = {field: row[field] for field in _CARDS}
    run = execution_runs.read(connection, owner, row)
    task.update(session_replacement.public(connection, owner, row, run))
    if run is not None:
        task["run"] = execution_runs.public(run)
    if row["diagnostic"] == execution_results.REVIEW:
        task["write_review"] = execution_results.review_details(connection, owner, row, run)
    scope = gds_state.public(connection, owner, row["task_id"], row["status"])
    if scope is not None:
        task["gds"] = scope
        window = execution_choice.window(connection, owner, row, scope["workflow_id"])
        if window is not None:
            task["choice_window"] = window
    if row["role"] == MECHANICS_ROLE:
        task["mechanics"] = mechanics_state.public(connection, owner, row["task_id"])
    if row["role"] == PILLAR_ROLE:
        task["pillars"] = {**pillars_state.public(connection, owner, row["task_id"]),
                           "disposition_count": pillars_decisions.count(connection, owner, row["task_id"])}
    return task


def operation_receipt(store, connection, operation_id, task_id=None):
    if task_id is None:
        attempt = connection.execute(
            """SELECT task_id FROM executor_attempt WHERE workspace_id=? AND project_id=? AND operation_id=?""",
            (*store.scope, operation_id),
        ).fetchone()
        if attempt is None:
            raise ProjectError("unknown_execution_operation", "No such execution operation belongs to this project.")
        task_id = attempt["task_id"]
    task = store._task(connection, task_id)
    if task["operation_id"] == operation_id:
        return store._reconcile(connection, task)
    saved = connection.execute(
        """SELECT task FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(task, '$.operation_id')=? ORDER BY cursor DESC LIMIT 1""",
        (*store.scope, task_id, operation_id),
    ).fetchone()
    if saved is None:
        raise ProjectError("project_io", "The earlier execution receipt is unavailable.")
    return json.loads(saved["task"])


def _snapshot(store, connection, before, mark):
    cursor = connection.execute(
        "SELECT COALESCE(MAX(cursor), 0) FROM executor_event WHERE workspace_id=? AND project_id=?",
        store.scope,
    ).fetchone()[0]
    rows = connection.execute(
        """SELECT task_id, MIN(cursor) AS first_cursor, MAX(cursor) AS last_cursor
           FROM executor_event WHERE workspace_id=? AND project_id=? GROUP BY task_id
           HAVING (? IS NULL OR first_cursor<?) ORDER BY first_cursor DESC LIMIT ?""",
        (*store.scope, before, before, _SNAPSHOT_LIMIT + 1),
    ).fetchall()
    page = rows[:_SNAPSHOT_LIMIT]
    return {"cursor": cursor, "before": page[-1]["first_cursor"] if len(rows) > len(page) else None,
            "tasks": [{"cursor": row["last_cursor"], "task": mark(store._reconcile(connection, store._task(
                connection, row["task_id"],
            )))} for row in page]}


def _event_page(store, connection, cursor, task_id, mark):
    task = store._reconcile(connection, store._task(connection, task_id)) if task_id is not None else None
    rows = connection.execute(
        """SELECT cursor, task FROM executor_event WHERE workspace_id=? AND project_id=? AND cursor>?
           AND (? IS NULL OR task_id=?) ORDER BY cursor LIMIT ?""",
        (*store.scope, cursor, task_id, task_id, _EVENT_LIMIT + 1),
    ).fetchall()
    page = rows[:_EVENT_LIMIT]
    return {"cursor": page[-1]["cursor"] if page else cursor,
            "events": [{"cursor": row["cursor"], "task": mark(json.loads(row["task"]))} for row in page],
            "has_more": len(rows) > len(page),
            "task": mark(task) if task is not None else None}


def events(store, body, previews=None):
    from .project_chat_activity import answers
    if "answers_before" in body:
        from .gds_sources import _present
        _check_request(body, {"name", "project_id", "task_id", "answers_before"})
        task = body["task_id"]
        before = _operation({"operation_id": body["answers_before"]})
        with store.index.project_observation(store.name, store.project_id) as (connection, *_):
            if (not _present(connection, "executor_gds") or store._task(connection, task)["role"] != _ROLE
                    or not gds_state.read(connection, store.scope, task)):
                raise ProjectError("unknown_task", "Select a saved workflow in this project.")
            return {"workspace_id": store.workspace_id, "project_id": store.project_id, "task_id": task,
                    "answers_before": before, **answers(connection, store.scope, task, before)}
    _check_request(body, {"name", "project_id"}, {"cursor", "task_id", "before", "operation_id"})
    fields = body.keys() - {"name", "project_id"}
    if fields != {"operation_id"} and "operation_id" in fields or "before" in fields and fields != {"before"}:
        raise ProjectError("invalid_request", "Select either operation lookup, task snapshots or event replay.")
    if "task_id" in fields and "cursor" not in fields:
        raise ProjectError("invalid_request", "Use an event cursor when reading a task's audit.")
    for field in fields & {"before", "cursor"}:
        value = body[field]
        if type(value) is not int or not int(field == "before") <= value < 2**63:
            raise ProjectError("invalid_cursor", "Use a valid event cursor.")
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        initialize(connection)
        # Reconcile every event-producing transition before capturing either cursor.
        for task in connection.execute(
            """SELECT task.* FROM executor_task AS task LEFT JOIN executor_run AS run
               USING (workspace_id, project_id, task_id, operation_id)
               WHERE workspace_id=? AND project_id=? AND (
                   (worker_id<>? AND status IN ('queued', 'starting', 'session_ready', 'running', 'stopping'))
                   OR (executor='opencode' AND status='unavailable' AND diagnostic='executor_connection_failed'
                       AND run.uncertain=1))""",
            (*store.scope, store.worker_id),
        ).fetchall():
            store._reconcile(connection, task)
        state = project_options.view(connection, project, store.scope)

        def mark(card):
            return execution_choice.mark_card(connection, store.scope, card, state)

        response = {"project_id": store.project_id, "workspace_id": store.workspace_id}
        if "operation_id" in fields:
            receipt = operation_receipt(store, connection, _operation(body))
            return {**response, "task": mark(receipt)}
        if "cursor" in fields:
            data = _event_page(store, connection, body["cursor"], body.get("task_id"), mark)
            if data.get("task") and data["task"].get("gds"):
                data["task"].update(answers(connection, store.scope, body["task_id"]))
                # AD-8. Detached workflow tabs receive the same bounded previews as attached children.
                if previews is not None and data["task"]["status"] == "running":
                    data["task"]["question_preview"] = previews.current(store.scope, data["task"])
                data["discussion"] = project_child_chat.messages(store, connection, body["task_id"], previews)
        else:
            data = _snapshot(store, connection, body.get("before"), mark)
        return {**response, **data, "project_revision": project["revision"],
                "design_inputs": list_design_inputs(connection, store.project_id, store.workspace_id),
                "design_inputs_complete": True,
                "option_state": state}


def _publication_states(connection, scope, task_id):
    """A task receipt or raw candidate alone never certifies its own publication."""
    receipts, members = {}, {}
    for owner, result, rows, _ in verified_groups(connection, scope):
        if owner["task_id"] != task_id or not result:
            continue
        state = "late" if not result["current_revision"] else (
            "current" if result.get("source_contract") == 1 else "unverified"
        )
        receipts[result["result_id"]] = state
        members.update((row["candidate_id"], state) for row in rows)
    return receipts, members


def _saved_result(row):
    try:
        entry = json.loads(row["payload"])
    except (ValueError, TypeError, RecursionError):
        return None
    return entry if isinstance(entry, dict) else None


def _gds_history(connection, store, task, saved, artifacts, revision, option_current, window):
    receipts, members = _publication_states(connection, store.scope, task["task_id"]) if saved else ({}, {})
    history = []
    for row, entry in saved:
        if entry is None:
            entry = {"result_id": row["result_id"]}
        status = receipts.get(row["result_id"], "unverified")
        entry.update(publication=status, current_revision=(
            status == "current" and (option_current if window else entry.get("base_revision") == revision)
        ))
        if window is not None:
            entry["option_current"] = option_current
        history.append(entry)
    for item in artifacts:
        status = members.get(item["id"], "unverified")
        item.update(publication=status, current_revision=(
            status == "current" and (option_current if window else item["base_revision"] == revision)
        ))
    return history


def parent(store, body):
    _check_request(body, {"name", "project_id", "task_id"}, {"source_id", "source_revision"})
    selection = mechanics_state.history_selection(body)
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        initialize(connection)
        return parent_projection(store, connection, project, body["task_id"], selection)


def parent_projection(store, connection, project, task_id, selection=None):
    task = store._task(connection, task_id)
    state = store._reconcile(connection, task)["status"]
    rows = connection.execute(
        """SELECT result_id, payload FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?
           ORDER BY sequence DESC LIMIT 50""",
        (*store.scope, task["task_id"]),
    ).fetchall()
    if selection is not None and (task["role"] != MECHANICS_ROLE or not rows):
        raise ProjectError("mechanics_history_mismatch", "No saved mechanics snapshot belongs to this task.")
    workflow = gds_state.read(connection, store.scope, task["task_id"])
    window = execution_choice.window(connection, store.scope, task, workflow["workflow_id"]) if workflow else None
    choices = project_options.choices(connection, project, store.scope)
    option_current = execution_choice.current(window, choices)
    artifacts = gds_state.artifact_history(connection, store.scope, task["task_id"]) if task["role"] == _ROLE else []
    result = {"project_id": store.project_id, "task_id": task["task_id"], "status": state}
    saved = [(row, _saved_result(row)) for row in reversed(rows)]
    # A missing workflow and missing originals cannot turn a GDS receipt into an ordinary result.
    gds_fields = {"workflow_step", "candidate_refs", "lineage_version", "source_contract"}
    if workflow is not None or artifacts or (
        task["role"] == _ROLE and any(gds_fields.intersection(entry or {}) for _, entry in saved)
    ):
        history = _gds_history(connection, store, task, saved, artifacts, project["revision"], option_current, window)
        if workflow is not None and workflow["workflow_id"] == project_options.RESEARCH_ID:
            point = json.loads(workflow["checkpoint"])
            result["research_topic"] = point.get("confirmed_topic") or point.get("topic_proposal") or workflow["initial_prompt"]
        if window is not None:
            result.update(option_current=option_current, choice_window=window)
        from . import project_chat_result
        result.update(history=history, artifacts=artifacts)
        frozen = project_chat_result.snapshot(store, task, result)
        if frozen:
            result["result_digest"] = project_chat_result.digest(frozen)
        return result
    history = [entry for _, entry in saved]
    if None in history:
        raise ProjectError("project_io", "The saved execution history is unavailable.")
    narrative = None
    if task["role"] == PILLAR_ROLE and any(FIT_FIELD in item for item in history):
        narrative = project_options.current_narrative(connection, project, store.scope, choices)
    for n, projection in enumerate(history):
        if task["role"] == MECHANICS_ROLE:
            history[n] = mechanics_state.history(connection, store.scope, projection, selection)
        elif task["role"] == PILLAR_ROLE:
            history[n] = pillars_decisions.history(connection, store.scope, task["task_id"], projection)
            if FIT_FIELD in projection:
                history[n]["narrative_option_current"] = bool(
                    narrative and narrative["review_result_id"] == projection["result_id"],
                )
        elif task["role"] == INTERVIEW_ROLE:
            projection["current_revision"] &= projection["base_revision"] == project["revision"]
        else:
            projection["current_revision"] = projection["base_revision"] == project["revision"]
    return {**result, "history": history}


def progress(db, scope, discussion):
    """Observer snapshots do not reconcile abandoned work or inspect native processes. ADR-0035."""
    from .gds_sources import _present

    if not _present(db, "executor_task"):
        return []
    from .project_chat_context import child_task_ids

    attached = child_task_ids(db, scope)
    tasks = []
    for row in db.execute(
        """SELECT task_id, role, status, base_revision, updated_utc FROM executor_task
           WHERE workspace_id=? AND project_id=? ORDER BY updated_utc DESC""", scope,
    ):
        item = dict(row)
        task = item.pop("task_id")
        # Attached children follow the visibility of their original conversation.
        if item["role"] == _ROLE and task not in attached:
            workflow = activity(db, scope, task)
            if workflow is not None:
                item.update(activity=workflow, discussion=discussion(db, scope, task))
        tasks.append(item)
    return tasks


def activity(db, scope, task):
    from .gds_sources import _present

    if not _present(db, "executor_gds"):
        return None
    row = db.execute(
        """SELECT g.workflow_id, t.status, json_extract(g.checkpoint,'$.question') AS question
           FROM executor_task t JOIN executor_gds g USING(workspace_id,project_id,task_id)
           WHERE t.workspace_id=? AND t.project_id=? AND t.task_id=?""", (*scope, task),
    ).fetchone()
    if not row:
        return None
    replies = []
    if _present(db, "executor_run"):
        replies = [item[0] for item in db.execute(
            """SELECT prompt FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=?
               AND uncertain=1 AND rowid > (SELECT min(rowid) FROM executor_run
               WHERE workspace_id=? AND project_id=? AND task_id=?) ORDER BY rowid""",
            (*scope, task, *scope, task),
        )]
    return {**dict(row), "replies": replies}
