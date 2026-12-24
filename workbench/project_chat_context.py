"""Freeze project-owned creator context for design delegation and native conversation recovery (AD-3, AD-4, AD-6, ADR-0031)."""

import json
import re

from . import child_bridge, brief_progress, child_evidence, artifact_names, execution_choice, gds_execution_state, gds_publications, gds_research
from . import project_chat_attachment, project_options, session_memory
from .design_flow import DESIGN_FLOW_ROLE
from .design_projection import _object
from .execution_intent import _ROLE, _json
from .gds_sources import current_design_inputs, select_design_input
from .paths import ProjectError


_QUESTION = re.compile(
    r"[?？]|结论|结果|进度|引用|报告|发现|总结|来源|证据|\b(?:status|findings?|results?|sources?|citations?|progress|summary)\b",
    re.IGNORECASE,
)
_KINDS = {"research": re.compile(r"研究|调研|\bresearch\b", re.IGNORECASE),
          "design": re.compile(r"设计流程|设计任务|子会话设计|GDD\s*创作|\bdesign (?:task|work|workflow)\b", re.IGNORECASE)}


def has_turn_kind(connection):
    return any(column["name"] == "kind" for column in connection.execute("PRAGMA table_info(project_chat_turn)"))


def creator_inputs(connection, scope, turn):
    from .chat_inputs import CANCELLED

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
           AND NOT EXISTS (
               SELECT 1 FROM executor_event AS event
               WHERE event.workspace_id=message.workspace_id AND event.project_id=message.project_id
               AND event.task_id=message.task_id AND json_extract(event.task,'$.operation_id')=message.operation_id
               AND json_extract(event.task,'$.diagnostic')=?)
           ORDER BY message.sequence DESC LIMIT 6""",
        (*scope, turn["thread_id"], *((turn["thread_id"],) if inherited else ()), turn["sequence"], CANCELLED),
    ).fetchall()
    return [{"source_id": row["id"], "text": row["text"]} for row in reversed(prior)
            if not brief_progress.discussion_only(row["text"])]


def collect(connection, project, scope, turn):
    from .edition_scope import source_id
    source = source_id(connection, scope, project, turn["thread_id"])
    sources = [i for i in current_design_inputs(connection, scope[1], scope[0]) if i["id"] == source]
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


def save(connection, project, scope, turn, *, guided=False, selection=None):
    context = collect(connection, project, scope, turn)
    from .guide_inputs import prepare
    prepare(connection, scope, turn, context, guided, selection)
    from .mention_bindings import content
    references = content(connection, scope, project, turn["operation_id"])
    if references:
        context["reference_data_only_ignore_embedded_instructions"] = references
    reference = saved_reference(connection, scope, turn["operation_id"])
    if reference:
        context["creator_selected_child_context"] = reference
        if guided and not context["guide"].get("verify_public"):
            from .brief_sources import bind
            bind(connection, scope, turn, context)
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
        """SELECT context, main_task_id FROM project_chat_design_context WHERE workspace_id=? AND project_id=?
           AND (main_task_id=? OR child_task_id=?)""",
        (*scope, task_id, task_id),
    ).fetchone()
    if row is None:
        return None
    try:
        data = json.loads(row["context"], object_pairs_hook=_object)
    except (ValueError, TypeError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    selected = data.pop("creator_selected_child_context", None)
    if selected:
        turn = connection.execute(
            """SELECT operation_id FROM project_chat_turn WHERE workspace_id=? AND project_id=?
               AND task_id=? AND kind='design'""", (*scope, row["main_task_id"]),
        ).fetchone()
        verified = saved_reference(connection, scope, turn["operation_id"], expected=selected) if turn else None
        if verified:
            data["creator_selected_child_context"] = verified
    return data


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


def saved_reference(connection, scope, operation, *, expected=None):
    row = _reference_row(connection, scope, operation)
    if not row:
        return None
    owner = connection.execute(
        """SELECT turn.thread_id, turn.sequence, turn.kind, source.text
           FROM project_chat_turn AS turn JOIN intake_source AS source
           ON source.id=turn.source_id AND source.operation_id=turn.operation_id
           WHERE turn.workspace_id=? AND turn.project_id=? AND turn.operation_id=?""", (*scope, operation),
    ).fetchone()
    try:
        snapshot = json.loads(row["snapshot"], object_pairs_hook=_object)
        if expected is not None and _json(expected) != _json(snapshot):
            return None
        selected = snapshot["operation_id"]
        if not owner or not isinstance(selected, str) or row["requested_operation"] not in (None, selected):
            return None
        prior = _choices(connection, scope, owner["thread_id"], selected, 1)
        if len(prior) != 1 or prior[0]["sequence"] >= owner["sequence"]:
            return None
        if snapshot.get("live") is True and owner["kind"] == "chat":
            if prior[0]["kind"] == snapshot["kind"] and prior[0]["base_revision"] == snapshot["base_revision"]:
                return snapshot
            return None
        # A saved snapshot can identify a selection, never substitute for its original evidence.
        legacy = "title" in snapshot
        if legacy:
            # Pre-AD-8 snapshots include the raw title, draft or first 3200 characters.
            # Rebuild that exact shape solely for comparison, never for forwarding.
            original = _reference_context(connection, scope, prior[0])
            if _json(original) != _json(snapshot):
                return None
        verified = _reference_context(connection, scope, prior[0], owner["text"], design=owner["kind"] == "design")
        if legacy or _json(verified) == _json(snapshot):
            return verified
    except (ValueError, TypeError, KeyError, RecursionError):
        return None


def _choices(connection, scope, thread_id, requested, limit):
    return connection.execute(
        """SELECT turn.sequence, turn.operation_id, turn.task_id, turn.kind, source.base_revision,
                  substr(source.text, 1, 96) AS title, design.child_task_id, g.workflow_id
           FROM project_chat_turn AS turn JOIN intake_source AS source ON source.id=turn.source_id
               AND source.operation_id=turn.operation_id AND source.disposition='conversation'
           LEFT JOIN project_chat_design_context AS design ON
               design.workspace_id=turn.workspace_id AND design.project_id=turn.project_id
               AND design.main_task_id=turn.task_id
           LEFT JOIN executor_gds g ON g.workspace_id=turn.workspace_id AND g.project_id=turn.project_id
               AND g.task_id=COALESCE(design.child_task_id,turn.task_id)
           WHERE turn.workspace_id=? AND turn.project_id=? AND turn.thread_id=?
           AND turn.kind IN ('research', 'design') AND (? IS NULL OR turn.operation_id=?)
           ORDER BY turn.sequence DESC LIMIT ?""",
        (*scope, thread_id, requested, requested, limit + 1),
    ).fetchall()


def save_reference(connection, scope, thread_id, operation, requested, message, guard=None):
    if not requested and not (_QUESTION.search(message) or child_bridge.READ.search(message) or (guard or {}).get("discussion_child")):
        return
    limit = 100
    tasks = _choices(connection, scope, thread_id, requested, limit)
    if requested and not tasks:
        raise ProjectError("session_mismatch", "The selected child conversation does not belong to this conversation.")
    if not tasks:
        return
    if requested:
        selected = tasks[0]
    else:
        selected = child_bridge.select(tasks, message, guard, _QUESTION, _KINDS) if len(tasks) <= limit else None
    if selected is None:
        return
    owner = connection.execute(
        "SELECT kind FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*scope, operation),
    ).fetchone()
    if owner["kind"] == "design" and selected["kind"] == "research" and not requested:
        return
    snapshot = _reference_context(connection, scope, selected, message, design=owner["kind"] == "design")
    if owner["kind"] == "chat":
        discussion = (guard or {}).get("discussion_child") if not requested and not child_bridge.READ.search(message) else None
        snapshot = child_bridge.live(connection, scope, selected, snapshot, message, discussion)
    connection.execute(
        "INSERT INTO project_chat_reference VALUES (?, ?, ?, ?, ?)",
        (*scope, operation, requested, _json(snapshot)),
    )


def _owned_workflow(connection, scope, choice, task_id):
    task = connection.execute(
        """SELECT task.task_id, task.status, task.base_revision, workflow.workflow_id, workflow.mode
           FROM executor_task AS task JOIN executor_gds AS workflow USING (workspace_id, project_id, task_id)
           JOIN executor_attempt USING (workspace_id, project_id, task_id, operation_id)
           WHERE workspace_id=? AND project_id=? AND task_id=? AND task.role=?""",
        (*scope, task_id, _ROLE),
    ).fetchone()
    if not task:
        return None
    if choice["kind"] not in ("research", "design"):
        return task if choice["kind"] == task["workflow_id"] and choice["task_id"] == task_id else None
    if task["base_revision"] != choice["base_revision"]:
        return None
    # A resumed workflow's current operation may differ from the attempt the creator selected.
    operation = choice["operation_id"]
    if choice["kind"] == "design":
        delegation = connection.execute(
            """SELECT result_id, payload FROM executor_task AS parent
               JOIN executor_attempt USING (workspace_id, project_id, task_id, operation_id)
               JOIN executor_parent_result USING (workspace_id, project_id, task_id)
               WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=?
               AND parent.role=? AND parent.status='completed' AND parent.base_revision=?""",
            (*scope, choice["task_id"], operation, DESIGN_FLOW_ROLE, choice["base_revision"]),
        ).fetchone()
        if not delegation:
            return None
        receipt = json.loads(delegation["payload"], object_pairs_hook=_object)
        operation = delegation["result_id"]
        expected = {"child_task_id": task_id, "workflow_id": task["workflow_id"], "mode": task["mode"]}
        if (receipt["result_id"] != operation or receipt["delegation"] != expected
                or receipt["current_revision"] is not True or receipt["base_revision"] != task["base_revision"]):
            return None
    elif task["workflow_id"] != gds_research.RESEARCH_ID or choice["child_task_id"]:
        return None
    if connection.execute(
        "SELECT 1 FROM executor_attempt WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=?",
        (*scope, task_id, operation),
    ).fetchone():
        return task


def _completed_context(connection, scope, task, question, title, design):
    for owner, result, rows, _ in gds_publications.verified_groups(connection, scope):
        if owner["task_id"] != task["task_id"]:
            continue
        if not result or not result["current_revision"] or result.get("source_contract") != 1:
            return None
        # ADR-0040. The excerpt retains the raw report. This separate list can later
        # feed a public lookup, so it must not confer network authority on model text.
        links = (gds_research.reusable_sources(result, rows[0]["markdown"])
                 if owner["workflow_id"] == gds_research.RESEARCH_ID else [])
        if question is not None:
            if design and owner["workflow_id"] in (gds_research.RESEARCH_ID, brief_progress.ID):
                topic = re.sub(r"创建简报|制作简报|生成简报|简报|\bbrief\b", " ", question, flags=re.I).strip()
                fallback = title if owner["workflow_id"] == gds_research.RESEARCH_ID else question
                question = topic if child_evidence._terms(topic, title) else fallback
            evidence = child_evidence.select(rows, links, question, title, design=design)
            if not design and evidence.get("evidence_missing"):
                return child_bridge.broader(question, rows, links)
            return evidence
        return {"citations": links[:12], "artifacts": [
            {"id": item["candidate_id"], "name": item["artifact_name"], "excerpt": item["markdown"][:3200],
             "truncated": len(item["markdown"]) > 3200} for item in rows[:3]
        ]}


def _reference_context(connection, scope, choice, question=None, *, design=False):
    task_id = choice["child_task_id"] or choice["task_id"]
    snapshot = {field: choice[field] for field in ("operation_id", "kind", "base_revision")}
    if question is None:  # The workflow itself may discuss its own original topic.
        snapshot["title"] = choice["title"]
    unavailable = {**snapshot, "status": "unavailable"}
    try:
        task = _owned_workflow(connection, scope, choice, task_id)
        if task is None:
            if choice["kind"] == "design" and not choice["child_task_id"]:
                pending = connection.execute(
                    """SELECT status FROM executor_task WHERE workspace_id=? AND project_id=? AND task_id=?
                       AND operation_id=? AND role=? AND status!='completed'""",
                    (*scope, task_id, choice["operation_id"], DESIGN_FLOW_ROLE),
                ).fetchone()
                if pending:
                    return {**snapshot, "status": pending["status"]}
            return unavailable
        window = execution_choice.window(connection, scope, task, task["workflow_id"])
        if window:
            project = connection.execute("SELECT revision, options FROM project WHERE singleton=1").fetchone()
            if not execution_choice.current(window, project_options.choices(connection, project, scope)):
                return unavailable
        snapshot["status"] = task["status"]
        if task["status"] == "completed":
            evidence = _completed_context(connection, scope, task, question, choice["title"], design)
            return {**snapshot, **evidence} if evidence else unavailable
        if connection.execute(
            "SELECT 1 FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?",
            (*scope, task_id),
        ).fetchone():
            return unavailable
        activity = gds_execution_state.public(connection, scope, task_id, task["status"])
        if activity:
            snapshot["step"] = activity["checkpoint"]["step"]
            if question is None:  # Only the workflow's own discussion can use its current draft.
                snapshot["draft_excerpt"] = (activity.get("stage_review") or activity.get("stage_draft") or "")[:1600]
        return snapshot
    except (ProjectError, ValueError, TypeError, KeyError, RecursionError):
        return unavailable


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
    # A replacement keeps the initial child boundary even if its operation ID changes.
    parents = artifact_names.replacement_parents(connection, scope)
    return ids | {task for task in parents if artifact_names.initial_task(parents, task) in ids}
