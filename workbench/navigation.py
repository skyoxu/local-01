"""Read-only project navigation and non-destructive display preferences (ADR-0031, ADR-0035)."""

from .paths import ProjectError

ROUTE = "/api/projects/navigation"


def _tables(connection):
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_schema WHERE type='table'")}


def visible_turn(alias):
    # ADR-0035: exclude the immutable cancelled operation even after the task advances.
    if alias not in ("candidate", "turn"):
        raise ValueError("Unknown turn alias")
    return f"""NOT EXISTS (SELECT 1 FROM executor_event e
        WHERE e.workspace_id={alias}.workspace_id AND e.project_id={alias}.project_id
        AND e.task_id={alias}.task_id AND json_extract(e.task,'$.operation_id')={alias}.operation_id
        AND json_extract(e.task,'$.diagnostic')='unsent_cancelled')"""


def _conversations(connection, scope, tables):
    if "project_chat_thread" not in tables:
        return []
    visible = visible_turn("candidate") if "executor_event" in tables else "1"
    rows = connection.execute(
        f"""SELECT t.thread_id, t.sequence, substr(s.text,1,72) AS title
           FROM project_chat_thread t LEFT JOIN project_chat_turn u ON u.sequence=(
             SELECT min(sequence) FROM project_chat_turn candidate WHERE workspace_id=t.workspace_id
             AND project_id=t.project_id AND thread_id=t.thread_id AND {visible})
           LEFT JOIN intake_source s ON s.id=u.source_id
           WHERE t.workspace_id=? AND t.project_id=? ORDER BY t.sequence""", scope)
    threads = {row["thread_id"]: dict(row) for row in rows}
    if "working_version" in tables:
        for key, title in connection.execute(
                "SELECT thread_id,title FROM working_version WHERE workspace_id=? AND project_id=?", scope):
            if key in threads and title:
                threads[key]["title"] = title
    if "project_chat_branch" in tables:
        for row in connection.execute(
            "SELECT thread_id,title,parent_thread_id FROM project_chat_branch WHERE workspace_id=? AND project_id=?", scope
        ):
            if row["thread_id"] in threads:
                threads[row["thread_id"]].update(row)
    # ADR-0031/35. Only directly owned turns and delegated tasks count. Inherited
    # branch history and unrelated project work never signal a new conversation reply.
    from .artifact_catalog import _origins as conversation_origins
    origins = conversation_origins(connection, scope) if threads else {}
    for task, key in list(origins.items()):
        if key.startswith("child:"):
            origins[task] = origins.get(key.removeprefix("child:"))
    if origins and "executor_task" in tables:
        for (task_id,) in connection.execute(
            """SELECT task_id FROM executor_task WHERE workspace_id=? AND project_id=?
               AND status IN ('queued','starting','session_ready','running','stopping')""", scope
        ):
            owner = threads.get(origins.get(task_id))
            if owner:
                owner["running"] = True
    if origins and "executor_event" in tables:
        replacements = {}
        if "executor_history_gap" in tables:
            replacements = dict(connection.execute(
                """SELECT replacement_id,operation_id FROM executor_history_gap
                   WHERE workspace_id=? AND project_id=? AND replacement_id IS NOT NULL""", scope))
        owners = dict(connection.execute(
            """SELECT operation_id,thread_id FROM project_chat_turn
               WHERE workspace_id=? AND project_id=? AND reply IS NOT NULL""", scope))
        events = connection.execute(
            """SELECT cursor,task_id,json_extract(task,'$.operation_id'),json_extract(task,'$.updated_utc'),
                      json_extract(task,'$.status')
               FROM executor_event WHERE workspace_id=? AND project_id=?
               AND json_extract(task,'$.status') IN ('completed','awaiting_answer') ORDER BY cursor""", scope)
        # A repeated snapshot of a checkpoint (e.g. a stop or a metadata refresh)
        # must not turn a previously read question back into an unread message.
        seen = set()
        for cursor, task, operation, stamp, status in events:
            key = origins.get(task)
            if key not in threads or not stamp:
                continue
            if (task, operation, status) in seen:
                continue
            seen.add((task, operation, status))
            threads[key]["reply_cursor"] = cursor
            if owners.get(replacements.get(operation, operation)) == key:
                threads[key]["last_reply"] = stamp
            threads[key]["activity_at"] = stamp
    return list(threads.values())


def read(connection, scope):
    tables = _tables(connection)
    result = {"project_id": scope[1], "hidden": [], "threads": []}
    result["pending"] = False
    prefs = {}
    if "navigation_item" in tables:
        prefs = {row["item"]: row for row in connection.execute(
            "SELECT * FROM navigation_item WHERE workspace_id=? AND project_id=?", scope)}
    if "" in prefs:
        result.update(title=prefs[""]["title"], pinned=bool(prefs[""]["pinned"]))
    for thread in _conversations(connection, scope, tables):
        key = thread["thread_id"]
        if key in prefs:
            pref = prefs[key]
            if pref["hidden"]:
                result["hidden"].append(key)
                continue
            thread.update(title=pref["title"] or thread["title"], pinned=bool(pref["pinned"]))
        if "parent_thread_id" not in thread:
            result.setdefault("main_thread_id", key)
        result["threads"].append(thread)
        if thread.get("running"):
            result["pending"] = True
    return result


def attach(index, projects):
    from .conversation_state import position
    from .operation_access import participation

    # Writers hold the round lock through SQLite commit. Never take it inside a reader.
    access = participation()
    subject = access.subject if access and access.check() else None

    for project in projects:
        # A transient SQLite journal can make a committed project look recoverable.
        # Confirm it via a read-only observation without initializing a bare directory.
        if project["status"] not in {"ready", "recoverable"} or not project.get("directory_id"):
            continue
        try:
            with index.project_observation(project["name"]) as (db, _, path, identity):
                if index._directory_id(path) == project["directory_id"] and not index._removed_from_workbench(path):
                    project["navigation"] = read(db, (index.workspace_id, identity))
                    saved = position(db, (index.workspace_id, identity), subject)
                    if saved and saved["thread_id"] not in project["navigation"]["hidden"]:
                        project["navigation"]["resume"] = saved
        except ProjectError as error:
            if error.code != "project_uninitialized":
                project["navigation_error"] = True
    if subject:
        access.check(write=True)


def change(index, body):
    required = {"name", "project_id", "root_id", "thread_id", "action", "value"}
    if set(body) != required or not all(isinstance(body[key], str) and body[key]
                                        for key in ("name", "project_id", "root_id", "action")):
        raise ProjectError("invalid_request", "Choose a visible project and an action.")
    item, action, value = body["thread_id"], body["action"], body["value"]
    if item is not None and (not isinstance(item, str) or not item):
        raise ProjectError("invalid_request", "Choose a conversation.")
    if action == "rename" and isinstance(value, str) and 0 < len(value.strip()) <= 100 and value.isprintable():
        field, value = "title", value.strip()
    elif action == "pin" and isinstance(value, bool):
        field = "pinned"
    elif action == "hide" and item and value is True:
        field = "hidden"
    else:
        raise ProjectError("invalid_request", "Invalid display name or action.")
    scope = (index.workspace_id, body["project_id"])
    with index.project_transaction(body["name"], scope[1], include_path=True) as (db, _, path):
        if index._removed_from_workbench(path):
            raise ProjectError("project_removed", "The project is no longer listed.")
        if item and ("project_chat_thread" not in _tables(db) or not db.execute(
            "SELECT 1 FROM project_chat_thread WHERE workspace_id=? AND project_id=? AND thread_id=?", (*scope, item)
        ).fetchone()):
            raise ProjectError("unknown_chat_thread", "No matching conversation.")
        db.execute("""CREATE TABLE IF NOT EXISTS navigation_item (
                   workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, item TEXT NOT NULL,
                   title TEXT, pinned INTEGER NOT NULL DEFAULT 0, hidden INTEGER NOT NULL DEFAULT 0,
                   PRIMARY KEY (workspace_id,project_id,item))""")
        db.execute(f"""INSERT INTO navigation_item(workspace_id,project_id,item,{field}) VALUES (?,?,?,?)
                       ON CONFLICT(workspace_id,project_id,item) DO UPDATE SET {field}=excluded.{field}""",
                   (*scope, item or "", value))
        return read(db, scope)
