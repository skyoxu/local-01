"""Project-scoped GDS task receipts shown in the conversation (AD-3, AD-4)."""

from dataclasses import replace
import json
from uuid import uuid4

from . import chat_inputs, execution_runs, project_chat_branch as branches, session_replacement
from .execution_intent import CHAT_ROLE as ROLE
from .projects import DEFAULT_EXECUTOR, EXECUTORS

from . import execution_choice, project_options
from .execution_intent import _ROLE, _operation
from .gds_registry import GDSRegistry
from .gds_research import RESEARCH_ID
from .gds_workflow import WorkflowRequest
from .paths import ProjectError


def enable_research(connection, project, scope, body, replay):
    """Reserve and register in the same chat transaction as the observed start or restart."""
    observed = body["research_choice"]
    if (body.get("kind") != "research" or not body.get("main")
            or not isinstance(observed, dict) or observed.keys() != {"choice", "generation"}
            or observed["choice"] not in ("undecided", "skipped") or type(observed["generation"]) is not int
            or not 0 <= observed["generation"] < 2**63 - 1):
        raise ProjectError("invalid_option", "Use the observed research choice for this topic.")
    operation = _operation({"operation_id": body["operation_id"] + ".research-choice"})
    if project_options._receipt(connection, scope, operation) is None:
        if replay:
            raise ProjectError("operation_conflict", "The original message had no research choice.")
        if project_options.choices(connection, project, scope)["choices"]["research"] != observed:
            raise ProjectError("option_changed", "Refresh the project before starting research.")
    action = "restart" if observed["choice"] == "skipped" else "start"
    project_options.decide(connection, project, scope, "research", action, operation, observed["generation"])
    return connection.execute("SELECT * FROM project WHERE singleton=1").fetchone()


def research_intent(connection, project, scope, intent):
    GDSRegistry.require(RESEARCH_ID)
    if project_options.choices(connection, project, scope)["choices"]["research"]["choice"] != "enabled":
        raise ProjectError("research_skipped", "Enable public research in this project before sending its topic.")
    # ADR-0035. Continue belongs to a verified checkpoint, never a fresh chat dispatch.
    if intent.prompt.strip().casefold() in {"c", "continue", "继续"}:
        raise ProjectError("research_topic_required", "请先查看已保存的公开研究，或输入新的研究主题。")
    return replace(intent, role=_ROLE, workflow=WorkflowRequest.parse(RESEARCH_ID, "create", None))


def hidden_research(connection, scope, task_id):
    """ADR-0035 / AD-8. Recover a project checkpoint without reopening its hidden chat."""
    if not project_options._exists(connection, "navigation_item"):
        return False
    owners = connection.execute(
        """SELECT turn.thread_id, nav.hidden FROM project_chat_turn turn
           LEFT JOIN navigation_item nav ON nav.workspace_id=turn.workspace_id
               AND nav.project_id=turn.project_id AND nav.item=turn.thread_id
           WHERE turn.workspace_id=? AND turn.project_id=? AND turn.task_id=? AND turn.kind='research'""",
        (*scope, task_id)).fetchall()
    if len(owners) != 1 or not owners[0]["hidden"]:
        return False
    if project_options._exists(connection, "project_chat_branch") and branches.branch(connection, scope, owners[0]["thread_id"]):
        return False
    project = connection.execute("SELECT options, revision FROM project WHERE singleton=1").fetchone()
    choice = project_options.choices(connection, project, scope)["choices"]["research"]
    saved = project_options.research_task(connection, project, scope, choice)
    return bool(saved and saved["current"] and saved["task_id"] == task_id)


def is_research_checkpoint(connection, scope, task_id, checkpoint_id):
    return checkpoint_id is not None and connection.execute(
        """SELECT 1 FROM project_chat_turn JOIN executor_gds USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND task_id=? AND workflow_id=?""",
        (*scope, task_id, RESEARCH_ID),
    ).fetchone() is not None


def receipt(store, connection, kind, task, delegation, previews=None):
    if kind == "research":
        task_id, workflow_id = task["task_id"], RESEARCH_ID
    elif delegation is not None:
        task_id, workflow_id = delegation["child_task_id"], delegation["workflow_id"]
    else:
        return None
    row = store._task(connection, task_id)
    card = store._reconcile(connection, row)
    if card["role"] != _ROLE or card.get("gds", {}).get("workflow_id") != workflow_id:
        raise ProjectError("session_mismatch", "The activity does not match the conversation task.")
    project = connection.execute("SELECT revision, options FROM project WHERE singleton=1").fetchone()
    state = project_options.choices(connection, project, store.scope)
    card = execution_choice.mark_card(connection, store.scope, card, state)
    from . import previous_question
    previous_question.describe(connection, store.scope, card)
    card["main_answers"] = _main_answers(connection, store.scope, task_id)
    page = answers(connection, store.scope, task_id)
    if previews is not None and card["status"] == "running":
        card["question_preview"] = previews.current(store.scope, card)
    if page["replies"]:
        card.update(page)
    return card


def record_main_question(db, scope, task, operation, checkpoint):
    """AD-8. Index a main-composer answer only inside its guarded registration transaction."""
    db.execute("""CREATE TABLE IF NOT EXISTS project_main_question (
        workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
        operation_id TEXT NOT NULL, question TEXT NOT NULL,
        PRIMARY KEY(workspace_id,project_id,task_id,operation_id))""")
    db.execute("INSERT INTO project_main_question VALUES(?,?,?,?,?)",
               (*scope, task, operation, checkpoint.get("question") or ""))


def _main_answers(db, scope, task):
    # Only creator prompts with an explicit marker. An inspector reply or discussion is private.
    if not project_options._exists(db, "project_main_question"):
        return []
    rows = db.execute("""SELECT q.question, r.prompt AS answer FROM project_main_question q
        JOIN executor_run r USING (workspace_id,project_id,task_id,operation_id)
        WHERE q.workspace_id=? AND q.project_id=? AND q.task_id=? AND r.uncertain=1
        ORDER BY r.rowid DESC LIMIT 48""", (*scope, task)).fetchall()
    return [dict(row) for row in reversed(rows)]


def answers(connection, scope, task_id, before=None):
    """AD-8. Page by dispatched operation, never by the bootstrap or another task's cursor."""
    limit = 12
    owner = (*scope, task_id)
    start = connection.execute(
        "SELECT MIN(rowid) FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=?", owner,
    ).fetchone()[0]
    anchor = None
    if before is not None:
        row = connection.execute(
            """SELECT rowid FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=?
               AND operation_id=? AND uncertain=1 AND rowid>?""", (*owner, before, start),
        ).fetchone()
        if not row:
            raise ProjectError("invalid_cursor", "Reopen this workflow's original answer history.")
        anchor = row[0]
    rows = connection.execute(
        """SELECT operation_id, prompt FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=?
           AND uncertain=1 AND rowid>? AND (? IS NULL OR rowid<?) ORDER BY rowid DESC LIMIT ?""",
        (*owner, start, anchor, anchor, limit + 1),
    ).fetchall()
    replies = [{"operation_id": item["operation_id"], "text": item["prompt"]} for item in reversed(rows[:limit])]
    return {"replies": replies, "replies_before": replies[0]["operation_id"] if len(rows) > limit else None}


def guidance(db, project, scope, *, entered=False):
    """AD-9. Record the offer once per explicit project decision, never on a history read."""
    choice = project_options.choices(db, project, scope)["choices"]["research"]
    if choice["choice"] != "enabled":
        return False
    generation = choice["generation"]
    if project_options._exists(db, "research_offer") and db.execute(
            "SELECT 1 FROM research_offer WHERE workspace_id=? AND project_id=? AND generation=?",
            (*scope, generation)).fetchone():
        return True
    if project_options._exists(db, "executor_gds") and db.execute(
            """SELECT 1 FROM executor_gds JOIN executor_task USING (workspace_id, project_id, task_id)
               WHERE workspace_id=? AND project_id=? AND workflow_id=? AND status='completed'""",
            (*scope, RESEARCH_ID)).fetchone():
        from .gds_publications import verified_groups
        if any(task["workflow_id"] == RESEARCH_ID and result and result["current_revision"]
               for task, result, _, _ in verified_groups(db, scope)):
            return True
    if entered:
        db.execute("""CREATE TABLE IF NOT EXISTS research_offer (
            workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, generation INTEGER NOT NULL,
            PRIMARY KEY(workspace_id, project_id, generation))""")
        db.execute("INSERT OR IGNORE INTO research_offer VALUES(?,?,?)", (*scope, generation))
    return False


_ACTIVE = {*execution_runs.ACTIVE, "paused"}


def register_task(store, connection, project, thread_id, previous, intent):
    from .project_chat import _latest, _read_thread, _receipt, _turn

    standalone = intent.role != ROLE
    if thread_id is None:
        if previous is not None:
            raise ProjectError("session_mismatch", "A new conversation does not have a previous operation.")
        thread_id = uuid4().hex
        task_id = _new_task(store, connection, project, intent)
        connection.execute(
            "INSERT INTO project_chat_thread (workspace_id, project_id, thread_id, task_id) VALUES (?, ?, ?, ?)",
            (*store.scope, thread_id, None if standalone else task_id),
        )
        return thread_id, task_id
    native_task_id = _read_thread(connection, store.scope, thread_id)["task_id"]
    saved_branch = branches.branch(connection, store.scope, thread_id)
    latest = _latest(connection, store.scope, thread_id)
    if latest is None and saved_branch:
        latest = {"operation_id": saved_branch["anchor_operation"]}
    if latest is None or latest["operation_id"] != previous:
        raise ProjectError("session_mismatch", "Refresh the conversation before continuing it.")
    previous_turn = _turn(connection, store.scope, previous)
    if standalone or previous_turn["kind"] == "chat":
        current = _receipt(store, connection, previous_turn)["task"]
        if current["status"] in _ACTIVE or (current["status"] == "missing_session" and current.get("history_gap")):
            raise ProjectError("task_pending", "Check the prior outcome before sending another message.")
    if standalone:
        return thread_id, _new_task(store, connection, project, intent)
    if native_task_id is None:
        if saved_branch:
            native_task_id = store._insert_task(connection, intent, "opencode", project, reserved_id=thread_id)
            store._update(connection, native_task_id, session_id=saved_branch["session_id"])
        else:
            native_task_id = _new_task(store, connection, project, intent)
        connection.execute(
            "UPDATE project_chat_thread SET task_id=? WHERE workspace_id=? AND project_id=? AND thread_id=?",
            (native_task_id, *store.scope, thread_id),
        )
    else:
        _resume_task(store, connection, native_task_id, intent)
    return thread_id, native_task_id


def _new_task(store, connection, project, intent):
    executor = json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR)
    if executor not in EXECUTORS:
        raise ProjectError("invalid_executor", "Set the project's executor to OpenCode or Codex.")
    return store._insert_task(connection, intent, executor, project)


def _resume_task(store, connection, task_id, intent):
    task = store._reconcile(connection, store._task(connection, task_id))
    if task["role"] != ROLE or task["executor"] not in EXECUTORS:
        raise ProjectError("session_mismatch", "Refresh the conversation before continuing it.")
    if task["status"] in _ACTIVE:
        raise ProjectError("task_pending", "Check the prior outcome before sending another message.")
    if not chat_inputs.can_continue(task):
        raise ProjectError("session_unavailable", "This conversation's native session is unavailable.")
    session_replacement.require_initial_receipt(connection, store.scope, task)
    store._update(connection, task_id, base_revision=intent.base_revision, status="queued", diagnostic=None,
                  operation_id=intent.operation_id, worker_id=store.worker_id)
