"""Read project task events and results with one consistent choice snapshot (AD-1, AD-3)."""

import json

from . import project_child_chat, execution_choice, gds_execution_state as gds_state, mechanics_state, pillars_decisions, project_options
from .execution_intent import _check_request, _operation
from .execution_schema import initialize
from .gds_sources import list_design_inputs
from .interviews import COMMAND as INTERVIEW_ROLE
from .mechanics import MECHANICS_ROLE
from .narrative_options import FIT_FIELD
from .paths import ProjectError
from .pillars import PILLAR_ROLE


_EVENT_LIMIT = 200
_SNAPSHOT_LIMIT = 50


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


def events(store, body):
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
        for task in connection.execute(
            """SELECT * FROM executor_task WHERE workspace_id=? AND project_id=? AND worker_id<>?
               AND status IN ('queued', 'starting', 'session_ready', 'running', 'stopping')""",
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
                data["discussion"] = project_child_chat.messages(store, connection, body["task_id"])
        else:
            data = _snapshot(store, connection, body.get("before"), mark)
        return {**response, **data, "project_revision": project["revision"],
                "design_inputs": list_design_inputs(connection, store.project_id, store.workspace_id),
                "option_state": state}


def parent(store, body):
    _check_request(body, {"name", "project_id", "task_id"}, {"source_id", "source_revision"})
    selection = mechanics_state.history_selection(body)
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        initialize(connection)
        task = store._task(connection, body["task_id"])
        state = store._reconcile(connection, task)["status"]
        rows = connection.execute(
            """SELECT payload FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?
               ORDER BY sequence DESC LIMIT 50""",
            (*store.scope, task["task_id"]),
        ).fetchall()
        history = [json.loads(row["payload"]) for row in reversed(rows)]
        if selection is not None and (task["role"] != MECHANICS_ROLE or not history):
            raise ProjectError("mechanics_history_mismatch", "No saved mechanics snapshot belongs to this task.")
        workflow = gds_state.read(connection, store.scope, task["task_id"])
        window = execution_choice.window(connection, store.scope, task, workflow["workflow_id"]) if workflow else None
        choices = project_options.choices(connection, project, store.scope)
        option_current = execution_choice.current(window, choices)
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
            elif window is not None:
                projection.update(current_revision=option_current, option_current=option_current)
            elif task["role"] == INTERVIEW_ROLE:
                projection["current_revision"] &= projection["base_revision"] == project["revision"]
            else:
                projection["current_revision"] = projection["base_revision"] == project["revision"]
        result = {"project_id": store.project_id, "task_id": task["task_id"], "status": state, "history": history}
        if workflow is not None:
            artifacts = gds_state.artifact_history(connection, store.scope, task["task_id"])
            for artifact in artifacts:
                published = artifact.pop("published_current")
                artifact["publication"] = {1: "current", 0: "late"}.get(published, "unverified")
                artifact["current_revision"] = published == 1 and artifact["base_revision"] == project["revision"]
            result["artifacts"] = artifacts
            if workflow["workflow_id"] == project_options.RESEARCH_ID:
                result["research_topic"] = workflow["initial_prompt"]
        if window is not None:
            result["option_current"] = option_current
            result["choice_window"] = window
            for artifact in result["artifacts"]:
                artifact["current_revision"] = artifact["current_revision"] and option_current
        return result
