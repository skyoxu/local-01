"""Project-owned conversation, original sources, and native turn receipts (AD-1, AD-3, AD-4)."""

import json

from . import chat_inputs, execution_history, execution_results, execution_runs, project_chat_activity, project_chat_attachment, project_chat_context, project_chat_recovery, project_options
from . import artifact_names, child_bridge, guide_inputs, material_intent, mention_bindings, project_child_chat, project_chat_branch as branches
from .design_flow import DESIGN_FLOW_ROLE
from .chat_inputs import prompt
from .execution_intent import CHAT_ROLE as ROLE, ExecutionIntent, _ID, _OWNER, _check_request, _operation, _revision
from .execution_schema import initialize as initialize_execution
from .intake import IntakeContent, IntakeSubmission, initialize as initialize_intake, store_source
from .native import NativeOutcome
from .paths import ProjectError


SEND_ROUTE = "/api/projects/chat/send"
HISTORY_ROUTE = "/api/projects/chat/history"
PAGE_SIZE = 30
MAX_REPLY = 12_000


def _initialize(connection):
    initialize_execution(connection)
    initialize_intake(connection)
    branches.initialize(connection)
    guide_inputs.initialize(connection)
    guide_inputs.initialize_references(connection)
    project_chat_attachment.initialize(connection)
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_thread (
           sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
           thread_id TEXT NOT NULL, task_id TEXT, UNIQUE (workspace_id, project_id, thread_id),
           UNIQUE (workspace_id, project_id, task_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_turn (
           sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
           thread_id TEXT NOT NULL, task_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           expected_thread TEXT, previous_operation TEXT, source_id INTEGER NOT NULL, reply TEXT,
           kind TEXT NOT NULL DEFAULT 'chat',
           UNIQUE (workspace_id, project_id, operation_id))"""
    )
    if not project_chat_context.has_turn_kind(connection):
        connection.execute("ALTER TABLE project_chat_turn ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")
    connection.execute(
        """CREATE INDEX IF NOT EXISTS project_chat_turn_thread
           ON project_chat_turn (workspace_id, project_id, thread_id, sequence)"""
    )


def _exists(connection):
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='project_chat_thread'"
    ).fetchone() is not None


def _main_thread(connection, scope):
    # ADR-0031. A hidden thread remains readable by its receipts, never the default destination.
    tables = {r[0] for r in connection.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND name IN ('navigation_item','project_chat_branch')")}
    hidden = set()
    if "navigation_item" in tables:
        hidden.update(r[0] for r in connection.execute(
            "SELECT item FROM navigation_item WHERE workspace_id=? AND project_id=? AND hidden=1", scope))
    if hidden and "project_chat_branch" in tables:
        hidden.update(r[0] for r in connection.execute(
            "SELECT thread_id FROM project_chat_branch WHERE workspace_id=? AND project_id=?", scope))
    rows = connection.execute(
        "SELECT thread_id FROM project_chat_thread WHERE workspace_id=? AND project_id=? ORDER BY sequence", scope)
    return next((row[0] for row in rows if row[0] not in hidden), None)


def _read_thread(connection, scope, thread_id):
    row = connection.execute(
        "SELECT * FROM project_chat_thread WHERE workspace_id=? AND project_id=? AND thread_id=?",
        (*scope, thread_id),
    ).fetchone()
    if row is None:
        raise ProjectError("unknown_chat_thread", "This conversation does not belong to the selected project.")
    return row


def _turn(connection, scope, operation):
    return connection.execute(
        """SELECT turn.*, source.text, source.base_revision, source.created_utc
           FROM project_chat_turn AS turn JOIN intake_source AS source ON source.id=turn.source_id
           WHERE turn.workspace_id=? AND turn.project_id=? AND turn.operation_id=?""",
        (*scope, operation),
    ).fetchone()


def _receipt(store, connection, turn, previews=None, *, history=False):
    original = execution_history.operation_receipt(store, connection, turn["operation_id"], turn["task_id"])
    replacement = project_chat_recovery.effective_receipt(store, connection, original)
    task = replacement if replacement is not None else original
    kind = turn["kind"] if "kind" in turn.keys() else "chat"
    preview = previews.current(store.scope, task) if previews is not None and task["status"] == "running" else None
    delegation = material = None
    if kind == "design" and task["status"] == "completed":
        result = connection.execute(
            """SELECT json_extract(payload, '$.delegation'), json_extract(payload, '$.material') FROM executor_parent_result
               WHERE workspace_id=? AND project_id=? AND task_id=? ORDER BY sequence DESC LIMIT 1""",
            (*store.scope, task["task_id"]),
        ).fetchone()
        if result is not None:
            delegation, material = (json.loads(item) if item else None for item in result)
    activity = project_chat_activity.receipt(store, connection, kind, task, delegation, previews)
    reference = project_chat_context.saved_reference(connection, store.scope, turn["operation_id"])
    if reference:
        # The UI link can name the selected child. Model context never receives the raw title.
        selected = _turn(connection, store.scope, reference["operation_id"])
        reference = {**reference, "title": selected["text"][:96]}
    # ADR-0041. Hydrate older checkpoints even if the advising message paged out of chat history.
    advice = None
    if activity and activity.get("status") == "awaiting_answer" and (card := activity.get("gds")):
        if "pending_reply" not in card and project_chat_context._has_references(connection):
            advice = child_bridge.last_feedback(connection, store.scope, turn["thread_id"], turn["operation_id"],
                                                card["checkpoint"]["id"])
    elif kind == "design" and activity and activity.get("status") == "completed":
        if point := child_bridge.interview_point(connection, store.scope, activity["task_id"]):
            advice = child_bridge.last_feedback(connection, store.scope, turn["thread_id"], turn["operation_id"], point)
    elif kind == "chat" and reference and reference.get("live") and reference.get("point"):
        if child_bridge.feedback(turn["reply"]):
            advice = child_bridge.last_feedback(connection, store.scope, turn["thread_id"], reference["operation_id"],
                                                reference["point"], turn["sequence"] + 1)
    attachment = project_chat_attachment.receipt(connection, store.scope, turn["operation_id"])
    return {
        "sequence": turn["sequence"], "thread_id": turn["thread_id"], "operation_id": turn["operation_id"],
        "source_id": turn["source_id"], "text": turn["text"], "created_utc": turn["created_utc"],
        "kind": kind, "reply": turn["reply"], "preview": preview, "delegation": delegation, "task": task,
        **({"material": material} if material else {}),
        **mention_bindings.receipt(connection, store.scope, turn["operation_id"], history=history),
        **artifact_names.receipt(connection, store.scope, turn), **({"activity": activity} if activity else {}),
        **({"discussion": project_child_chat.messages(store, connection, turn["task_id"], previews)}
           if kind in ("research", "design") else {}),
        **({"attachment": attachment} if attachment else {}),
        **({"checkpoint_feedback": advice} if advice else {}),
        **({"skill_reference": {key: reference[key] for key in ("operation_id", "title", "kind", "point") if key in reference}} if reference else {}),
        **({"original_task": original} if replacement is not None else {}),
    }


def _scope(store):
    return {"workspace_id": store.workspace_id, "project_id": store.project_id}


def _chat_intent(body, attachment):
    text = (IntakeContent("chat", None, "utf-8", b"", "") if body["text"] == "" and attachment is not None
            else IntakeContent.chat(body["text"]))
    if len(text.original) > 8192:
        raise ProjectError("input_too_large", "Use a chat message of up to 8 KiB.")
    return IntakeSubmission(_operation(body), _revision(body), text)


def _thread_parameter(value):
    if value is not None and (not isinstance(value, str) or not _ID.fullmatch(value)):
        raise ProjectError("session_mismatch", "Select a saved project conversation.")
    return value


def send(store, body):
    _check_request(body, {"name", "project_id", "operation_id", "base_revision", "thread_id", "text"},
                   {"previous_operation", "kind", "main", "skill_reference", "attachment", "child_task_id",
                    "artifact_filename", "research_choice", "view_guard", "design_selection"})
    kind, main = body.get("kind", "chat"), body.get("main", False)
    if kind not in ("chat", "design", "research") or type(main) is not bool:
        raise ProjectError("invalid_request", "Choose a conversation or its design or research action.")
    parent_id = body.get("child_task_id")
    if "child_task_id" in body and (main or kind != "chat" or not isinstance(parent_id, str)
                                    or not _ID.fullmatch(parent_id)):
        raise ProjectError("invalid_request", "Select a child task for discussion.")
    if (reference := body.get("skill_reference")) is not None:
        if kind not in ("chat", "design") or not main:
            raise ProjectError("invalid_request", "Use the main conversation to reference a child conversation for chat or design.")
        _operation({"operation_id": reference})
    if "attachment" in body and kind == "research":
        raise ProjectError("research_attachment_unsupported", "Use a directly entered public topic for research.")
    attachment = project_chat_attachment.parse(body["attachment"]) if "attachment" in body else None
    submission = _chat_intent(body, attachment)
    if kind != "research" and material_intent.manual(submission.content.text):
        raise ProjectError("manual_material_denied", "Ask a design question that requires public evidence.")
    thread = _thread_parameter(body["thread_id"])
    if (previous := body.get("previous_operation")) is not None:
        _operation({"operation_id": previous})
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        _initialize(connection)
        if kind == "design" and "artifact_filename" in body and material_intent.verification(submission.content.text):
            raise ProjectError("invalid_request", "A public check cannot reserve an artifact filename.")
        artifact_names.reserve(connection, store.scope, project, body)
        if "research_choice" in body:
            replay = _turn(connection, store.scope, submission.operation_id) is not None
            project = project_chat_activity.enable_research(connection, project, store.scope, body, replay)
        if parent_id:
            thread = project_child_chat.thread_for(store, connection, parent_id, thread)
            kind = "child_chat"
        return _register(store, connection, project, submission, thread, previous, kind,
                         main=main, reference=reference, attachment=attachment, guard=body.get("view_guard"),
                         filename=body.get("artifact_filename"), selection=guide_inputs.selection(body, kind))


def resume(store, intent):
    """Let the normal Local 01 CLI resume the browser conversation by its existing exact task owner."""
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        if not _exists(connection):
            return None
        task_id = intent.ownership[_OWNER.index("task_id")]
        thread = connection.execute(
            """SELECT thread_id FROM project_chat_thread WHERE workspace_id=? AND project_id=? AND task_id=?""",
            (*store.scope, task_id),
        ).fetchone()
        if thread is None:
            tracked = connection.execute(
                "SELECT 1 FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND task_id=? LIMIT 1",
                (*store.scope, task_id),
            ).fetchone()
            if tracked is not None and not project_chat_activity.is_research_checkpoint(
                    connection, store.scope, task_id, intent.checkpoint_id):
                raise ProjectError("session_mismatch", "Continue this activity from its project conversation.")
            return None
        task = store._task(connection, task_id)
        if intent.checkpoint_id is not None or tuple(task[field] for field in _OWNER) != intent.ownership:
            raise ProjectError("session_mismatch", "The saved conversation does not match the requested session owner.")
        _initialize(connection)
        thread_id = thread["thread_id"]
        earlier = _turn(connection, store.scope, intent.operation_id)
        base = project["revision"] if earlier is None else earlier["base_revision"]
        previous = _latest(connection, store.scope, thread_id)["operation_id"] if earlier is None else earlier["previous_operation"]
        submission = IntakeSubmission(intent.operation_id, base, IntakeContent.chat(intent.prompt))
        return _register(store, connection, project, submission, thread_id, previous, "chat")


def _latest(connection, scope, thread_id):
    return connection.execute(
        """SELECT task_id, operation_id FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND thread_id=?
           ORDER BY sequence DESC LIMIT 1""",
        (*scope, thread_id),
    ).fetchone()


def _register(store, connection, project, submission, thread_id, previous, kind, *,
              main=False, reference=None, attachment=None, guard=None, filename=None, selection=None):
    operation = submission.operation_id
    earlier = _turn(connection, store.scope, operation)
    if earlier is not None:
        expected = tuple(earlier[key] for key in ("expected_thread", "previous_operation", "base_revision", "text", "kind"))
        if (expected != (thread_id, previous, submission.base_revision, submission.content.text, kind)
                or main and not branches.allowed(connection, store.scope, earlier["thread_id"])
                or not mention_bindings.matches(connection, store.scope, operation, guard)
                or not guide_inputs.matches(connection, store.scope, earlier, selection)
                or reference != project_chat_context.requested_reference(connection, store.scope, operation)
                or not project_chat_attachment.matches(connection, store.scope, operation, attachment)):
            raise ProjectError("operation_conflict", "This operation ID already belongs to another chat message.")
        return {**_scope(store), "turn": _receipt(store, connection, earlier)}, False
    duplicate = connection.execute(
        "SELECT 1 FROM executor_attempt WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*store.scope, operation),
    ).fetchone()
    if duplicate is not None:
        raise ProjectError("operation_conflict", "This operation ID already belongs to another execution request.")
    if submission.base_revision != project["revision"]:
        raise ProjectError("invalid_revision", "Refresh the project before sending a message.")
    if main and not branches.allowed(connection, store.scope, thread_id):
        raise ProjectError("session_mismatch", "Refresh the project's main conversation before sending.")
    from .conversation_state import acknowledge, prepare_send
    observed = prepare_send(connection, store.scope, thread_id, main, submission, kind, guard, filename, selection)
    intent = ExecutionIntent(operation, submission.content.text, submission.base_revision, None,
                             role=DESIGN_FLOW_ROLE if kind == "design" else ROLE)
    if kind == "design":
        project = guide_inputs.creator_request(connection, project, store.scope, submission, selection)
    if kind == "research":
        intent = project_chat_activity.research_intent(connection, project, store.scope, intent)
    if kind == "child_chat":
        actual_thread = thread_id
        task_id = project_child_chat.bind(store, connection, project, thread_id, previous, intent)
    else:
        actual_thread, task_id = project_chat_activity.register_task(store, connection, project, thread_id, previous, intent)
    source = store_source(connection, project["revision"], submission, conversation=True)
    store._insert_attempt(connection, task_id, intent)
    store._record(connection, task_id)
    connection.execute(
        """INSERT INTO project_chat_turn
           (workspace_id, project_id, thread_id, task_id, operation_id, expected_thread, previous_operation, source_id, kind)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*store.scope, actual_thread, task_id, operation, thread_id, previous, source["id"], kind),
    )
    turn = _turn(connection, store.scope, operation)
    if attachment is not None:
        project_chat_attachment.save(connection, store.scope, operation, attachment)
    infer_child = kind == "chat" and not mention_bindings.receipt(connection, store.scope, operation)
    if (infer_child or reference) and branches.allowed(connection, store.scope, actual_thread):
        project_chat_context.save_reference(connection, store.scope, actual_thread, operation, reference, intent.prompt, guard)
    if kind == "design":
        project_chat_context.save(connection, project, store.scope, turn, guided=observed is not None,
                                  selection=selection)
    if kind != "research":
        chat_inputs.freeze(connection, store, project, turn)
    return {**_scope(store), "turn": _receipt(store, connection, turn),
            **acknowledge(connection, observed, turn, reference)}, True


def _cursor(body, field):
    value = body.get(field)
    if value is not None and (type(value) is not int or not 1 <= value < 2**63):
        raise ProjectError("invalid_cursor", "Use the previous page cursor from project chat.")
    return value


def history(store, body, previews):
    _check_request(body, {"name", "project_id"}, {"thread_id", "before", "threads_before", "skills_before", "operation_id"})
    thread = _thread_parameter(body.get("thread_id"))
    before = _cursor(body, "before")
    threads_before = _cursor(body, "threads_before")
    skills_before = _cursor(body, "skills_before")
    operation = _operation(body) if "operation_id" in body else None
    if (operation is not None and any(value is not None for value in (thread, before, threads_before, skills_before))
            or (before is not None or skills_before is not None) and thread is None
            or sum(value is not None for value in (before, threads_before, skills_before)) > 1
            or threads_before is not None and thread is not None):
        raise ProjectError("invalid_request", "Choose one conversation page or one operation receipt.")
    with store.index.project_transaction(store.name, store.project_id) as (connection, project):
        exists = _exists(connection)
        main_thread = _main_thread(connection, store.scope) if exists else None
        result = {**_scope(store), "threads": [], "turns": [], "thread_id": thread, "before": None,
                  "threads_before": None, "skills": [], "skills_before": None,
                  "native_task": None, "main_thread_id": main_thread, "research_suggested": project_chat_activity.guidance(connection, project, store.scope),
                  "research": project_options.choices(connection, project, store.scope)["choices"]["research"]}
        if operation is not None:
            row = _turn(connection, store.scope, operation) if exists else None
            return {**_scope(store), "turn": _receipt(store, connection, row, previews, history=True) if row is not None else None}
        if before is None and threads_before is None and skills_before is None:
            result["guide_inputs"] = guide_inputs.choices(connection, store.scope, project, thread=thread or main_thread, interview_worker=store.worker_id)
        if not exists:
            if thread is not None:
                raise ProjectError("unknown_chat_thread", "This conversation does not belong to the selected project.")
            return result
        branches.initialize(connection)
        threads = connection.execute(
            """SELECT thread.sequence, thread.thread_id, COALESCE(b.title, substr(source.text, 1, 72)) AS title,
                      b.parent_thread_id, b.anchor_operation
               FROM project_chat_thread AS thread
               LEFT JOIN project_chat_branch b USING (workspace_id,project_id,thread_id)
               LEFT JOIN project_chat_turn AS turn ON turn.sequence=(
                   SELECT first.sequence FROM project_chat_turn AS first
                   WHERE first.workspace_id=thread.workspace_id AND first.project_id=thread.project_id
                   AND first.thread_id=thread.thread_id ORDER BY first.sequence LIMIT 1)
               LEFT JOIN intake_source AS source ON source.id=turn.source_id
               WHERE thread.workspace_id=? AND thread.project_id=? AND (? IS NULL OR thread.sequence<?)
               ORDER BY thread.sequence DESC LIMIT ?""",
            (*store.scope, threads_before, threads_before, PAGE_SIZE + 1),
        ).fetchall()
        result["threads"] = [{k: v for k, v in dict(row).items() if v is not None} for row in threads[:PAGE_SIZE]]
        result["threads_before"] = threads[PAGE_SIZE - 1]["sequence"] if len(threads) > PAGE_SIZE else None
        if thread is None and threads_before is None:
            thread = main_thread
        if thread is None:
            return result
        saved = _read_thread(connection, store.scope, thread)
        branch = branches.branch(connection, store.scope, thread)
        if branch:
            result["branch"] = branches.metadata(connection, store.scope, branch)
        if before is None and project_chat_context.has_turn_kind(connection):
            skills = connection.execute(
                """SELECT turn.operation_id, turn.kind, turn.sequence, substr(source.text, 1, 96) AS title
                   FROM project_chat_turn AS turn JOIN intake_source AS source ON source.id=turn.source_id
                   WHERE turn.workspace_id=? AND turn.project_id=? AND turn.thread_id=?
                   AND turn.kind IN ('design', 'research') AND (? IS NULL OR turn.sequence<?)
                   ORDER BY turn.sequence DESC LIMIT ?""",
                (*store.scope, thread, skills_before, skills_before, PAGE_SIZE + 1),
            ).fetchall()
            result.update(thread_id=thread, skills=[dict(row) for row in skills[:PAGE_SIZE]],
                          skills_before=skills[PAGE_SIZE - 1]["sequence"] if len(skills) > PAGE_SIZE else None)
        if skills_before is not None:
            return result
        task_id = saved["task_id"]
        if task_id is not None:
            result["native_task"] = store._reconcile(connection, store._task(connection, task_id))
        turns = connection.execute(
            """SELECT turn.*, source.text, source.created_utc
               FROM project_chat_turn AS turn JOIN intake_source AS source ON source.id=turn.source_id
               WHERE turn.workspace_id=? AND turn.project_id=? AND (turn.thread_id=? OR turn.sequence IN (
                   SELECT turn_sequence FROM project_chat_inherited
                   WHERE workspace_id=? AND project_id=? AND thread_id=?))
               AND (? IS NULL OR turn.sequence<?) ORDER BY turn.sequence DESC LIMIT ?""",
            (*store.scope, thread, *store.scope, thread, before, before, PAGE_SIZE + 1),
        ).fetchall()
        result.update(thread_id=thread, turns=[_receipt(store, connection, row, previews, history=True)
                                              if row["thread_id"] == thread else branches.inherited_turn(store, connection, thread, row)
                                              for row in reversed(turns[:PAGE_SIZE])],
                      before=turns[PAGE_SIZE - 1]["sequence"] if len(turns) > PAGE_SIZE else None)
        return result


def publish(store, task, result, *, recovered):
    text = result.get("text") if isinstance(result, dict) else None
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_REPLY:
        raise NativeOutcome("invalid_result", "chat_reply_invalid")
    with store.index.project_transaction(store.name, store.project_id) as (connection, _project):
        row = store._owned_attempt(connection, task)
        run = execution_runs.read(connection, store.scope, row)
        execution_results.permit_publication(connection, store.scope, row, run, recovered=recovered)
        if (row["role"] != ROLE or row["session_id"] is None or row["session_id"] != task["session_id"]
                or not (row["status"] == "running" or recovered)):
            raise ProjectError("session_mismatch", "The reply does not match the conversation's running native session.")
        owner = project_chat_recovery.original_owner(connection, store.scope, row)
        updated = connection.execute(
            """UPDATE project_chat_turn SET reply=? WHERE workspace_id=? AND project_id=?
               AND task_id=? AND operation_id=? AND reply IS NULL""",
            (text, *store.scope, *owner),
        )
        if updated.rowcount != 1:
            raise ProjectError("operation_conflict", "The conversation no longer owns this reply.")
        execution_results.publish(connection, store.scope, row, run)
        store._update(connection, task["task_id"], status="completed", diagnostic=None)
        store._record(connection, task["task_id"])
