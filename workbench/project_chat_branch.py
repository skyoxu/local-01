"""Project-local branch membership, idempotent creation and isolated continuation (AD-1, AD-3)."""

from uuid import uuid4

from . import navigation, operation_access, opencode_fork, project_chat_attachment, project_chat_result as results
from .execution_intent import CHAT_ROLE, _check_request, _operation
from .paths import ProjectError


ROUTE = "/api/projects/chat/fork"


def initialize(connection):
    results.initialize(connection)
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
    if thread == _main_thread(connection, scope):
        return True
    from .conversation_state import _validate_thread
    if thread:
        _validate_thread(connection, scope, thread)
        return True
    return False


def _warning(row):
    if "edition_warning" in row.keys() and row["edition_warning"]:
        return {"edition_warning": "Some documents could not be verified at the selected reply."}
    return {}


def _receipt(store, saved):
    return {"workspace_id": store.workspace_id, "project_id": store.project_id,
            **_warning(saved), **{k: saved[k] for k in ("thread_id", "parent_thread_id", "anchor_operation", "operation_id", "title")}}


def metadata(db, scope, row):
    data = {k: row[k] for k in ("parent_thread_id", "anchor_operation", "title")}
    snapshots = results.read(db, scope, row["thread_id"])
    if snapshots:
        data["results"] = snapshots
    return {**data, **_warning(row)}


def _existing(store, connection, operation, parent, anchor, expected):
    row = connection.execute(
        "SELECT * FROM project_chat_branch WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*store.scope, operation),
    ).fetchone()
    if row and (row["parent_thread_id"] != parent or row["anchor_operation"] != anchor):
        raise ProjectError("operation_conflict", "This branch request already belongs to another reply.")
    if not row:
        return None
    own = connection.execute("""SELECT digest FROM project_chat_result_snapshot
        WHERE workspace_id=? AND project_id=? AND thread_id=? AND own=1""", (*store.scope, row["thread_id"])).fetchone()
    if (own[0] if own else None) != expected:
        raise results.changed()
    return {**_receipt(store, row), **({"result_digest": expected} if expected else {})}


def _source(store, connection, parent, anchor):
    from .project_chat import _read_thread, _turn, _receipt
    from .project_chat_activity import _ACTIVE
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


def _branch_title(connection, scope, parent):
    # ADR-0031, ADR-0034. Snapshot the parent's visible title, independent of the chosen reply.
    nav = navigation.read(connection, scope)
    source = next((row for row in nav["threads"] if row["thread_id"] == parent), None)
    if source is None:
        raise ProjectError("chat_fork_scope", "Choose a visible source conversation.")
    label = " ".join((source["title"] or "").split())
    return "分支-" + (label or ("项目主对话" if parent == nav.get("main_thread_id") else "新对话"))


def _plan(store, db, project, parent, anchor, expected):
    operation, value = results.resolve(store, db, project, parent, anchor, expected) if expected else (anchor, None)
    if not operation:
        return 0, None, None, value
    turn, task = _source(store, db, parent, operation)
    return turn["sequence"], task, opencode_fork.boundary(store, db, task, turn["reply"]), value


def create(store, body, stop):
    from .project_chat import _initialize, _thread_parameter
    _check_request(body, {"name", "project_id", "thread_id", "anchor_operation", "operation_id"}, {"result_digest"})
    expected = body.get("result_digest")
    if "result_digest" in body and (not isinstance(expected, str) or len(expected) != 64):
        raise results.changed()
    parent = _thread_parameter(body["thread_id"])
    operation = _operation(body)
    anchor = _operation({"operation_id": body["anchor_operation"]})
    thread = uuid4().hex
    try:
        with operation_access.commit(), store.index.project_transaction(store.name, store.project_id) as (connection, project):
            _initialize(connection)
            existing = _existing(store, connection, operation, parent, anchor, expected)
            if existing:
                return existing
            sequence, task, marker, value = _plan(store, connection, project, parent, anchor, expected)
            title = _branch_title(connection, store.scope, parent)
        operation_access.check_write()
        session = opencode_fork.fork(store, task, marker, thread, stop) if task else ""
        with operation_access.commit(), store.index.project_transaction(store.name, store.project_id) as (connection, project):
            existing = _existing(store, connection, operation, parent, anchor, expected)
            if existing:
                return existing
            current, owner, boundary, verified = _plan(store, connection, project, parent, anchor, expected)
            if (stop.is_set() or (sequence, marker, value) != (current, boundary, verified)
                    or task and task["task_id"] != owner["task_id"]):
                raise opencode_fork.mismatch()
            connection.execute(
                "INSERT INTO project_chat_thread (workspace_id, project_id, thread_id) VALUES (?, ?, ?)",
                (*store.scope, thread),
            )
            if session and task:
                from . import opencode_receipts
                model = opencode_receipts.binding(connection, store.scope, task["task_id"], task["session_id"])
                if model:
                    opencode_receipts.remember(connection, store.scope, thread, session, model)
            from .working_versions import fork
            warning = fork(connection, store.scope, project, parent, thread, value or task)
            if not any(r[1] == "edition_warning" for r in connection.execute("PRAGMA table_info(project_chat_branch)")):
                connection.execute("ALTER TABLE project_chat_branch ADD COLUMN edition_warning INTEGER")
            connection.execute("INSERT INTO project_chat_branch VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               (*store.scope, thread, parent, anchor, operation, session, title, int(warning)))
            connection.execute(
                """INSERT INTO project_chat_inherited
                   SELECT t.workspace_id, t.project_id, ?, t.sequence FROM project_chat_turn t
                   WHERE t.workspace_id=? AND t.project_id=? AND t.kind='chat' AND t.reply IS NOT NULL
                   AND t.sequence<=? AND (t.thread_id=? OR t.sequence IN (
                       SELECT turn_sequence FROM project_chat_inherited
                       WHERE workspace_id=? AND project_id=? AND thread_id=?))""",
                (thread, *store.scope, sequence, parent, *store.scope, parent),
            )
            results.save(connection, store.scope, parent, thread, sequence, value)
            return _existing(store, connection, operation, parent, anchor, expected)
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
