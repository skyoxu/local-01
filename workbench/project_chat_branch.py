"""Project-local branch membership, idempotent creation and isolated continuation (AD-1, AD-3)."""

from uuid import uuid4

from . import opencode_fork, project_chat_attachment
from .execution_intent import CHAT_ROLE, _check_request, _operation
from .paths import ProjectError


ROUTE = "/api/projects/chat/fork"


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_branch (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, thread_id TEXT NOT NULL,
           parent_thread_id TEXT NOT NULL, anchor_operation TEXT NOT NULL, operation_id TEXT NOT NULL,
           session_id TEXT NOT NULL, title TEXT NOT NULL,
           PRIMARY KEY(workspace_id,project_id,thread_id), UNIQUE(workspace_id,project_id,operation_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_inherited (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, thread_id TEXT NOT NULL,
           turn_sequence INTEGER NOT NULL, PRIMARY KEY(workspace_id,project_id,thread_id,turn_sequence))"""
    )


def branch(connection, scope, thread):
    return connection.execute(
        """SELECT * FROM project_chat_branch WHERE workspace_id=? AND project_id=? AND thread_id=?""",
        (*scope, thread),
    ).fetchone()


def allowed(connection, scope, thread):
    from .project_chat import _main_thread
    return thread == _main_thread(connection, scope) or bool(thread and branch(connection, scope, thread))


def _receipt(store, saved):
    return {"workspace_id": store.workspace_id, "project_id": store.project_id,
            **{k: saved[k] for k in ("thread_id", "parent_thread_id", "anchor_operation", "operation_id")}}


def _existing(store, connection, operation, parent, anchor):
    row = connection.execute(
        "SELECT * FROM project_chat_branch WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*store.scope, operation),
    ).fetchone()
    if row and (row["parent_thread_id"] != parent or row["anchor_operation"] != anchor):
        raise ProjectError("operation_conflict", "This branch request already belongs to another reply.")
    return _receipt(store, row) if row else None


def _source(store, connection, parent, anchor):
    from .project_chat import _read_thread, _turn, _receipt, _ACTIVE
    _read_thread(connection, store.scope, parent)
    turn = _turn(connection, store.scope, anchor)
    if (not turn or turn["kind"] != "chat" or not turn["reply"] or
            (turn["thread_id"] != parent and not connection.execute(
                """SELECT 1 FROM project_chat_inherited WHERE workspace_id=? AND project_id=? AND thread_id=?
                   AND turn_sequence=?""", (*store.scope, parent, turn["sequence"]),
            ).fetchone())):
        raise ProjectError("chat_fork_scope", "Choose a completed reply in this conversation.")
    task = _receipt(store, connection, turn)["task"]
    if task["executor"] != "opencode" or task["role"] != CHAT_ROLE or task["status"] != "completed":
        raise ProjectError("chat_fork_scope", "Choose a completed OpenCode chat reply.")
    live = store._task(connection, task["task_id"])
    if live["status"] in _ACTIVE:
        raise ProjectError("task_pending", "Wait for the running conversation before branching.")
    if live["session_id"] != task["session_id"]:
        raise opencode_fork.mismatch()
    return turn, task


def create(store, body, stop):
    from .project_chat import _initialize, _thread_parameter
    _check_request(body, {"name", "project_id", "thread_id", "anchor_operation", "operation_id"})
    parent = _thread_parameter(body["thread_id"])
    operation = _operation(body)
    anchor = _operation({"operation_id": body["anchor_operation"]})
    thread = uuid4().hex
    try:
        with store.index.project_transaction(store.name, store.project_id) as (connection, _):
            _initialize(connection)
            existing = _existing(store, connection, operation, parent, anchor)
            if existing:
                return existing
            turn, task = _source(store, connection, parent, anchor)
            marker = opencode_fork.boundary(store, connection, task, turn["reply"])
        session = opencode_fork.fork(store, task, marker, thread, stop)
        with store.index.project_transaction(store.name, store.project_id) as (connection, _):
            existing = _existing(store, connection, operation, parent, anchor)
            if existing:
                return existing
            current, owner = _source(store, connection, parent, anchor)
            if (stop.is_set() or current["sequence"] != turn["sequence"] or owner["task_id"] != task["task_id"]
                    or opencode_fork.boundary(store, connection, owner, current["reply"]) != marker):
                raise opencode_fork.mismatch()
            title = " ".join((turn["text"] or turn["reply"]).split())[:48]
            connection.execute(
                "INSERT INTO project_chat_thread (workspace_id, project_id, thread_id) VALUES (?, ?, ?)",
                (*store.scope, thread),
            )
            connection.execute("INSERT INTO project_chat_branch VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                               (*store.scope, thread, parent, anchor, operation, session, title))
            connection.execute(
                """INSERT INTO project_chat_inherited
                   SELECT t.workspace_id, t.project_id, ?, t.sequence FROM project_chat_turn t
                   WHERE t.workspace_id=? AND t.project_id=? AND t.kind='chat' AND t.reply IS NOT NULL
                   AND t.sequence<=? AND (t.thread_id=? OR t.sequence IN (
                       SELECT turn_sequence FROM project_chat_inherited
                       WHERE workspace_id=? AND project_id=? AND thread_id=?))""",
                (thread, *store.scope, turn["sequence"], parent, *store.scope, parent),
            )
            return _receipt(store, branch(connection, store.scope, thread))
    except opencode_fork.NATIVE_ERRORS as error:
        raise opencode_fork.mismatch() from error


def inherited_turn(store, connection, thread, row):
    from . import execution_history, project_chat_recovery

    original = execution_history.operation_receipt(store, connection, row["operation_id"], row["task_id"])
    completed = project_chat_recovery.effective_receipt(store, connection, original) or original
    attachment = project_chat_attachment.receipt(connection, store.scope, row["operation_id"])
    return {**{k: row[k] for k in ("sequence", "operation_id", "text", "source_id", "created_utc", "reply")},
            "thread_id": thread, "inherited": True, "kind": "chat",
            "task": {"executor": "opencode", "status": "completed", "updated_utc": completed["updated_utc"]},
            **({"attachment": attachment} if attachment else {})}
