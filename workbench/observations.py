"""Positive projections only. Never enter a writer, migrate a table or replay work (ADR-0035)."""

from . import delivery_frozen, delivery_selection, artifact_catalog, execution_history, navigation, project_chat, project_chat_context, project_options
from .execution import EVENTS_ROUTE
from .gds_sources import _present
from .instance import OPEN_ROUTE
from .intake import _check_filename
from .paths import ProjectError


ROUTES = artifact_catalog.ROUTES | {delivery_selection.READ, OPEN_ROUTE, EVENTS_ROUTE, project_chat.HISTORY_ROUTE}


def query(handler):
    route = handler.path
    body = handler._json_object(16384)
    fields = {"name"}
    optional = set()
    if handler.browser_token is not None or route != OPEN_ROUTE:
        fields.add("project_id")
    if route == OPEN_ROUTE and handler.browser_token is not None:
        fields.add("root_id")
    if route == artifact_catalog.READ_ROUTE:
        fields.add("version_id")
    if route == delivery_selection.READ:
        optional = {"thread_id"}
    if route == delivery_selection.READ and "seen" in body:
        fields.update(("seen", "version_id", "sha256"))
    if route == project_chat.HISTORY_ROUTE:
        optional = {"thread_id", "before"}
    if not fields <= body.keys() <= fields | optional:
        raise ProjectError("invalid_request", "Select one project and a supported read operation.")
    name, identity = body["name"], body.get("project_id")
    if not isinstance(name, str) or (identity is not None or route != OPEN_ROUTE) and not isinstance(identity, str):
        raise ProjectError("invalid_request", "Select the visible project.")
    index = handler.server.project_index()
    if "root_id" in fields:
        handler._check_root_binding(index, body["root_id"])
    with index.project_observation(name, identity) as (db, row, path, project_id):
        artifact_catalog.require_visible(index, path)
        scope = index.workspace_id, project_id
        result = {"workspace_id": index.workspace_id, "project_id": project_id}
        if route == delivery_selection.READ:
            from . import edition_scope
            from contextlib import nullcontext
            explicit = "thread_id" in body
            thread = body.pop("thread_id", navigation.read(db, scope).get("main_thread_id"))
            with edition_scope.bind(thread) if explicit or edition_scope.versioned(db, scope) else nullcontext():
                if "seen" in body:
                    return delivery_selection.evidence(db, scope, row, path, handler.server.execution.worker_id, body)
                return delivery_selection.observed(db, scope, row, path, handler.server.execution.worker_id)
        if route == OPEN_ROUTE:
            return {"status": "opened", "project": {
                "name": path.name, "id": project_id, "status": "ready", "revision": row["revision"],
                "choices": project_options.choices(db, row, scope)["choices"],
            }}
        if route == project_chat.HISTORY_ROUTE:
            return {**result, **conversation(db, scope, body)}
        if route == EVENTS_ROUTE:
            return {**result, "tasks": execution_history.progress(db, scope, _discussion)}
        # Published originals only. Exclude the editor's version drafts and raw bytes.
        items, _ = artifact_catalog.originals(db, scope, row, body.get("version_id"))
        delivery_frozen.mark_signed(db, scope, items)
        visible = ("version_id", "artifact_id", "filename", "saved_utc", "status", "workflow_id", "sha256")

        def metadata(item):
            return {key: item[key] for key in visible}

        if route == artifact_catalog.READ_ROUTE:
            item = artifact_catalog.exact(items, body["version_id"])
            return {**result, "artifact": {**metadata(item), "markdown": item["markdown"]}}
        return {**result, "artifacts": [metadata(item) for item in items.values()]}


def conversation(db, scope, body):
    nav = navigation.read(db, scope)
    thread = project_chat._thread_parameter(body.get("thread_id")) or nav.get("main_thread_id")
    before = project_chat._cursor(body, "before")
    result = dict(thread_id=thread, threads=nav["threads"], turns=[], before=None)
    if thread is None:
        return result
    if not any(item["thread_id"] == thread for item in nav["threads"]):
        raise ProjectError("unknown_chat_thread", "Choose a visible conversation.")
    turns = _messages(db, scope, thread, before)
    if len(turns) > project_chat.PAGE_SIZE:
        result["before"] = turns[project_chat.PAGE_SIZE - 1]["sequence"]
    for turn in reversed(turns[:project_chat.PAGE_SIZE]):
        task_id = turn.pop("task_id")
        if turn["kind"] in ("design", "research"):
            child = task_id
            if turn["kind"] == "design" and _present(db, "project_chat_design_context"):
                child = _verified_child(db, scope, task_id, turn["sequence"]) or task_id
            turn["activity"] = execution_history.activity(db, scope, child)
            discussion = _discussion(db, scope, task_id)
            if child != task_id:
                # An off-page workflow can receive discussion directly under its GDS task.
                discussion.extend(_discussion(db, scope, child))
                discussion.sort(key=lambda message: message["sequence"])
            turn["discussion"] = discussion
        result["turns"].append(turn)
    return result


def _verified_child(db, scope, task_id, sequence):
    choice = db.execute(
        """SELECT t.task_id, t.operation_id, t.kind, s.base_revision, d.child_task_id
           FROM project_chat_turn t JOIN project_chat_design_context d
             ON d.workspace_id=t.workspace_id AND d.project_id=t.project_id AND d.main_task_id=t.task_id
           JOIN intake_source s ON s.id=t.source_id AND s.operation_id=t.operation_id AND s.disposition='conversation'
           WHERE t.workspace_id=? AND t.project_id=? AND t.task_id=? AND t.sequence=?""",
        (*scope, task_id, sequence),
    ).fetchone()
    child = choice and choice["child_task_id"]
    if not child or child == task_id:
        return None
    try:
        if project_chat_context._owned_workflow(db, scope, choice, child):
            return child
    except (ValueError, TypeError, KeyError, RecursionError):
        pass  # A damaged delegation never grants access to another discussion.
    return None


def _discussion(db, scope, task_id):
    if not project_chat._exists(db):
        return []
    messages = _messages(db, scope, "child:" + task_id, None, child=True)
    return [{key: item[key] for key in ("text", "reply", "sequence", "attachment") if key in item}
            for item in reversed(messages)]


def _messages(db, scope, thread, before, *, child=False):
    kind = "turn.kind" if project_chat_context.has_turn_kind(db) else "'chat'"
    where = "turn.thread_id=?"
    args = [*scope, thread]
    if not child and _present(db, "project_chat_inherited"):
        where += """ OR turn.sequence IN (SELECT turn_sequence FROM project_chat_inherited
                    WHERE workspace_id=? AND project_id=? AND thread_id=?)"""
        args.extend([*scope, thread])
    # A sent turn owns its receipt even when viewed from an inherited branch.
    visible = navigation.visible_turn("turn") if _present(db, "executor_event") else "1"
    join, receipt = "", "NULL AS filename, NULL AS byte_count"
    if _present(db, "project_chat_attachment"):
        join = """LEFT JOIN project_chat_attachment a ON a.workspace_id=turn.workspace_id
                  AND a.project_id=turn.project_id AND a.operation_id=turn.operation_id"""
        receipt = "a.filename, length(a.original) AS byte_count"
    rows = db.execute(
        f"""SELECT turn.sequence, turn.task_id, {kind} AS kind, source.text, source.created_utc, turn.reply, {receipt}
            FROM project_chat_turn turn JOIN intake_source source ON source.id=turn.source_id {join}
            WHERE turn.workspace_id=? AND turn.project_id=? AND ({where}) AND {visible}
            AND (? IS NULL OR turn.sequence<?) ORDER BY turn.sequence DESC LIMIT ?""",
        (*args, before, before, -1 if child else project_chat.PAGE_SIZE + 1),
    )
    result = []
    for row in rows:
        message = dict(row)
        filename, size = message.pop("filename"), message.pop("byte_count")
        if filename is not None:
            _check_filename(filename)
            message["attachment"] = {"filename": filename, "byte_count": size}
        result.append(message)
    return result
