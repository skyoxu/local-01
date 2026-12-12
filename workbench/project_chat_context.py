"""Freeze project-owned creator context for design delegation and native conversation recovery (AD-3, AD-4)."""

import json
import re

from . import gds_execution_state, project_chat_attachment, project_options, session_memory
from .execution_intent import _json
from .gds_sources import current_design_inputs, select_design_input
from .paths import ProjectError


_QUESTION = re.compile(
    r"[?？]|结论|结果|进度|引用|报告|发现|总结|来源|证据|\b(?:status|findings?|results?|sources?|citations?|progress|summary)\b",
    re.IGNORECASE,
)
_KINDS = {"research": re.compile(r"研究|调研|\bresearch\b", re.IGNORECASE),
          "design": re.compile(r"设计流程|设计任务|子会话设计|\bdesign (?:task|work|workflow)\b", re.IGNORECASE)}


def has_turn_kind(connection):
    return any(column["name"] == "kind" for column in connection.execute("PRAGMA table_info(project_chat_turn)"))


def creator_inputs(connection, scope, turn):
    main_turns = "AND message.kind='chat'" if has_turn_kind(connection) else ""
    context_turns = """
        AND NOT EXISTS (SELECT 1 FROM project_chat_reference AS reference
                        WHERE reference.workspace_id=message.workspace_id AND reference.project_id=message.project_id
                        AND reference.operation_id=message.operation_id)
    """ if _has_references(connection) else ""
    inherited = """OR message.sequence IN (SELECT turn_sequence FROM project_chat_inherited
                    WHERE workspace_id=message.workspace_id AND project_id=message.project_id AND thread_id=?)
                 """ if connection.execute("SELECT 1 FROM sqlite_schema WHERE name='project_chat_inherited'").fetchone() else ""
    prior = connection.execute(
        f"""SELECT source.id, substr(source.text, 1, 1536) AS text FROM project_chat_turn AS message
           JOIN intake_source AS source ON source.id=message.source_id AND source.operation_id=message.operation_id
           WHERE message.workspace_id=? AND message.project_id=? AND (message.thread_id=? {inherited})
           AND message.sequence<? {main_turns} {context_turns}
           AND source.kind='chat' AND source.disposition='conversation'
           ORDER BY message.sequence DESC LIMIT 6""",
        (*scope, turn["thread_id"], *((turn["thread_id"],) if inherited else ()), turn["sequence"]),
    ).fetchall()
    return [{"source_id": row["id"], "text": row["text"]} for row in reversed(prior)]


def collect(connection, project, scope, turn):
    sources = current_design_inputs(connection, scope[1], scope[0])
    dispositions = connection.execute(
        """SELECT receipt FROM pillar_disposition WHERE workspace_id=? AND project_id=?
           AND json_extract(receipt, '$.source_id') IN (SELECT value FROM json_each(?))
           AND json_extract(receipt, '$.origin')='creator' ORDER BY sequence DESC LIMIT 16""",
        (*scope, _json([item["id"] for item in sources])),
    )
    pillars = {}
    for row in dispositions:
        receipt = json.loads(row["receipt"])
        key = (receipt["source_id"], receipt["finding_id"])
        pillars.setdefault(key, {field: receipt[field] for field in ("receipt_id", "source_id", "finding_id", "choice")})
    session = session_memory.interviews.latest(connection, scope)
    interview = {}
    if session:
        reference = session.get("source", {})
        identity = (reference.get("id"), reference.get("revision"))
        if any((entry["id"], entry["revision"]) == identity for entry in sources):
            original, *_ = select_design_input(connection, scope[1], identity[1], identity[0], scope[0])
            verified = [{"source_id": identity[0], "revision": identity[1], "sha256": original.sha256}]
            interview = session_memory._interview(connection, scope, verified, session)
    options = project_options.choices(connection, project, scope)["choices"]
    return {
        "creator_inputs": creator_inputs(connection, scope, turn),
        "accepted_decision_refs": {
            "pillars": [receipt for receipt in pillars.values() if receipt["choice"] != "reject"],
            "interview": [{"interview_id": interview["interview_id"], "candidate_id": entry["candidate_id"]}
                          for entry in interview.get("answers", ())],
            "options": {key: {"choice": entry["choice"], "generation": entry["generation"]}
                        for key, entry in options.items() if entry["generation"]},
        },
    }


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_design_context (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, main_task_id TEXT NOT NULL,
           child_task_id TEXT, context TEXT NOT NULL, PRIMARY KEY (workspace_id, project_id, main_task_id),
           UNIQUE (workspace_id, project_id, child_task_id))"""
    )


def initialize_references(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_reference (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           requested_operation TEXT, snapshot TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, operation_id))"""
    )


def save(connection, project, scope, turn):
    context = collect(connection, project, scope, turn)
    reference = saved_reference(connection, scope, turn["operation_id"])
    if reference:
        context["creator_selected_child_context"] = reference
    attachment = project_chat_attachment.context(connection, scope, turn["operation_id"])
    if attachment:
        context["creator_attachment"] = attachment
    connection.execute(
        "INSERT INTO project_chat_design_context VALUES (?, ?, ?, NULL, ?)",
        (*scope, turn["task_id"], _json(context)),
    )


def _present(connection):
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='project_chat_design_context'"
    ).fetchone() is not None


def link(connection, scope, main_task_id, child_task_id):
    if _present(connection):
        connection.execute(
            """UPDATE project_chat_design_context SET child_task_id=? WHERE workspace_id=? AND project_id=?
               AND main_task_id=? AND child_task_id IS NULL""",
            (child_task_id, *scope, main_task_id),
        )


def read(connection, scope, task_id):
    if not _present(connection):
        return None
    row = connection.execute(
        """SELECT context FROM project_chat_design_context WHERE workspace_id=? AND project_id=?
           AND (main_task_id=? OR child_task_id=?)""",
        (*scope, task_id, task_id),
    ).fetchone()
    return json.loads(row["context"]) if row is not None else None


def _has_references(connection):
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE name='project_chat_reference' AND type='table'"
    ).fetchone() is not None


def _reference_row(connection, scope, operation):
    if not _has_references(connection):
        return None
    return connection.execute(
        """SELECT requested_operation, snapshot FROM project_chat_reference
           WHERE workspace_id=? AND project_id=? AND operation_id=?""",
        (*scope, operation),
    ).fetchone()


def requested_reference(connection, scope, operation):
    row = _reference_row(connection, scope, operation)
    return row["requested_operation"] if row else None


def saved_reference(connection, scope, operation):
    row = _reference_row(connection, scope, operation)
    return json.loads(row["snapshot"]) if row else None


def save_reference(connection, scope, thread_id, operation, requested, message):
    if not requested and not _QUESTION.search(message):
        return
    limit = 100
    tasks = connection.execute(
        """SELECT turn.operation_id, turn.task_id, turn.kind, source.base_revision,
                  substr(source.text, 1, 96) AS title, design.child_task_id
           FROM project_chat_turn AS turn JOIN intake_source AS source ON source.id=turn.source_id
           LEFT JOIN project_chat_design_context AS design ON
               design.workspace_id=turn.workspace_id AND design.project_id=turn.project_id
               AND design.main_task_id=turn.task_id
           WHERE turn.workspace_id=? AND turn.project_id=? AND turn.thread_id=?
           AND turn.kind IN ('research', 'design') AND (? IS NULL OR turn.operation_id=?)
           ORDER BY turn.sequence DESC LIMIT ?""",
        (*scope, thread_id, requested, requested, limit + 1),
    ).fetchall()
    if requested and not tasks:
        raise ProjectError("session_mismatch", "The selected child conversation does not belong to this conversation.")
    if not tasks:
        return
    if requested:
        selected = tasks[0]
    else:
        selected = _match_reference(tasks, message, limit)
    if selected is None:
        return
    snapshot = _reference_context(connection, scope, selected)
    connection.execute(
        "INSERT INTO project_chat_reference VALUES (?, ?, ?, ?, ?)",
        (*scope, operation, requested, _json(snapshot)),
    )


def _match_reference(tasks, message, limit):
    if len(tasks) > limit:
        return None
    query = " ".join(message.casefold().split())
    named = [task for task in tasks if len(title := " ".join(task["title"].casefold().split())) >= 3 and title in query]
    if named:
        return named[0] if len(named) == 1 else None
    kinds = [kind for kind, pattern in _KINDS.items() if pattern.search(message)]
    if len(kinds) != 1:
        return None
    eligible = [task for task in tasks if task["kind"] == kinds[0]]
    return eligible[0] if len(eligible) == 1 else None


def _reference_context(connection, scope, choice):
    task_id = choice["child_task_id"] or choice["task_id"]
    task = connection.execute(
        """SELECT task_id, status, operation_id FROM executor_task
           WHERE workspace_id=? AND project_id=? AND task_id=?""",
        (*scope, task_id),
    ).fetchone()
    snapshot = {field: choice[field] for field in ("operation_id", "title", "kind", "base_revision")}
    snapshot["status"] = task["status"] if task else "unavailable"
    if task is None:
        return snapshot
    result = connection.execute(
        """SELECT payload FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?
           ORDER BY sequence DESC LIMIT 1""",
        (*scope, task_id),
    ).fetchone()
    if task["status"] == "completed" and result is not None:
        verified = json.loads(result["payload"])
        snapshot["citations"] = verified.get("citations", [])[:12]
        snapshot["artifacts"] = [
            {"id": item["id"], "name": item["name"], "excerpt": item["markdown"][:3200],
             "truncated": len(item["markdown"]) > 3200}
            for item in gds_execution_state.artifact_history(connection, scope, task_id)
            if item["operation_id"] == task["operation_id"]
        ][:3]
    else:
        activity = gds_execution_state.public(connection, scope, task_id, task["status"])
        if activity:
            snapshot["step"] = activity["checkpoint"]["step"]
            snapshot["draft_excerpt"] = (activity.get("stage_review") or activity.get("stage_draft") or "")[:1600]
    return snapshot


def child_task_ids(connection, scope):
    ids = set()
    if has_turn_kind(connection):
        ids.update(row[0] for row in connection.execute(
            "SELECT task_id FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND kind='research'", scope,
        ))
    if _present(connection):
        ids.update(row[0] for row in connection.execute(
            """SELECT child_task_id FROM project_chat_design_context
               WHERE workspace_id=? AND project_id=? AND child_task_id IS NOT NULL""", scope,
        ))
    return ids
