"""Freeze published child output at the main conversation's completion boundary (AD-3, AD-8)."""
from hashlib import sha256
import json

from .execution_intent import _json
from .paths import ProjectError


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS project_chat_result_snapshot (
        workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, thread_id TEXT NOT NULL,
        position INTEGER NOT NULL, own INTEGER NOT NULL, after_sequence INTEGER NOT NULL, digest TEXT NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(workspace_id,project_id,thread_id,position))""")


def changed():
    return ProjectError("chat_result_changed", "Reopen the completed result before creating a branch.")


def snapshot(store, task, result):
    """Match executionResultRows. Do not copy checkpoints, tool traces or child discussion."""
    last = (result["history"] or [{}])[-1]
    artifacts = result["artifacts"]
    if (result["status"] != "completed" or not last.get("result_id") or
            any(item.get("publication") != "current" for item in [last, *artifacts])):
        return None
    records = [{key: row.get(key) for key in ("conclusion", "creator_action")}
               for row in last.get("records", []) if row.get("conclusion")]
    citations = [url for url in last.get("citations", []) if isinstance(url, str) and url.startswith("https://")]
    if not (artifacts or records or citations):
        return None
    keys = ("workspace_id", "project_id", "task_id", "name", "base_revision", "markdown")
    if any(tuple(item.get(k) for k in keys[:3]) != (*store.scope, task["task_id"]) for item in artifacts):
        return None
    return dict(task_id=task["task_id"], operation_id=task["operation_id"], result_id=last["result_id"],
                artifacts=[{k: item[k] for k in keys} for item in artifacts],
                history=[dict(records=records, citations=citations)])


def digest(value):
    return sha256(_json(value).encode("utf-8")).hexdigest()


def read(db, scope, thread):
    rows = db.execute("""SELECT position, after_sequence, digest, payload FROM project_chat_result_snapshot
        WHERE workspace_id=? AND project_id=? AND thread_id=? ORDER BY position""", (*scope, thread))
    values = []
    for row in rows:
        value = json.loads(row["payload"])
        if digest(value) != row["digest"]:
            raise changed()
        values.append(dict(value, after_sequence=row["after_sequence"]))
    return values


def context(db, scope, turn):
    """Include only snapshots not already in the native chat prefix."""
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='project_chat_result_snapshot'").fetchone():
        return []
    thread = turn["thread_id"]
    if not db.execute("""SELECT 1 FROM project_chat_result_snapshot
            WHERE workspace_id=? AND project_id=? AND thread_id=? LIMIT 1""", (*scope, thread)).fetchone():
        return []
    if db.execute("""SELECT 1 FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND thread_id=?
            AND sequence<? AND kind='chat' AND reply IS NOT NULL LIMIT 1""",
            (*scope, thread, turn["sequence"])).fetchone():
        return []
    values = []
    for item in read(db, scope, thread):
        if db.execute("""SELECT 1 FROM project_chat_inherited WHERE workspace_id=?
                AND project_id=? AND thread_id=? AND turn_sequence>? LIMIT 1""",
                (*scope, thread, item["after_sequence"])).fetchone():
            continue
        values.append(dict(item["history"][0], artifacts=[
            {k: a[k] for k in ("name", "base_revision", "markdown")} for a in item["artifacts"]]))
    return values


def _completed(db, scope, task):
    cursor = db.execute("""SELECT MIN(cursor) FROM executor_event WHERE workspace_id=? AND project_id=?
        AND task_id=? AND json_extract(task,'$.operation_id')=? AND json_extract(task,'$.status')='completed'""",
        (*scope, task["task_id"], task["operation_id"])).fetchone()[0]
    if cursor is None:
        raise changed()
    return cursor


def resolve(store, db, project, parent, anchor, expected):
    from . import execution_history, project_chat, project_chat_recovery

    turn = project_chat._turn(db, store.scope, anchor)
    if not turn or turn["thread_id"] != parent or turn["kind"] not in ("research", "design"):
        raise changed()
    child = project_chat._receipt(store, db, turn).get("activity")
    if not child or child["status"] != "completed" or not child.get("gds"):
        raise changed()
    result = execution_history.parent_projection(store, db, project, child["task_id"])
    value = snapshot(store, child, result)
    if not value or digest(value) != expected:
        raise changed()
    cutoff = _completed(db, store.scope, child)
    # Commit order is stable even when a question and the report finish in the same second.
    for row in db.execute("""SELECT task_id, operation_id FROM project_chat_turn
            WHERE workspace_id=? AND project_id=? AND kind='chat' AND reply IS NOT NULL
            AND (thread_id=? OR sequence IN (SELECT turn_sequence FROM project_chat_inherited
                WHERE workspace_id=? AND project_id=? AND thread_id=?)) ORDER BY sequence DESC""",
            (*store.scope, parent, *store.scope, parent)):
        original = execution_history.operation_receipt(store, db, row["operation_id"], row["task_id"])
        effective = project_chat_recovery.effective_receipt(store, db, original) or original
        if _completed(db, store.scope, effective) < cutoff:
            return row["operation_id"], value
    return None, value


def save(db, scope, parent, thread, sequence, value):
    # A nested fork of an earlier ordinary reply must omit snapshots that followed it.
    db.execute("""INSERT INTO project_chat_result_snapshot
        SELECT workspace_id, project_id, ?, position, 0, after_sequence, digest, payload
        FROM project_chat_result_snapshot WHERE workspace_id=? AND project_id=? AND thread_id=?
        AND (? OR after_sequence<?)""", (thread, *scope, parent, bool(value), sequence))
    if value:
        db.execute("""INSERT INTO project_chat_result_snapshot
            SELECT ?,?,?,COALESCE(MAX(position),0)+1,1,?,?,? FROM project_chat_result_snapshot
            WHERE workspace_id=? AND project_id=? AND thread_id=?""",
            (*scope, thread, sequence, digest(value), _json(value), *scope, thread))
