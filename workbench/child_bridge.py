"""Read-only main conversation access to one named or active child (ADR-0041)."""

import re

from . import child_evidence, gds_execution_state
from .paths import ProjectError

READ = re.compile(r"子会话|子智能体|读取|查看|读一下|调取|聊了|\b(?:child|read|conversation)\b", re.I)
LABEL = {"research": "公开研究", "design": "GDD 创作"}
WORKFLOWS = {"游戏简报": "gds-create-game-brief", "设计稿": "gds-gdd", "视觉与交互": "gds-ux",
             "叙事设计": "gds-create-narrative", "公开研究": "gds-domain-research"}


def named(tasks, message):
    query = " ".join(message.casefold().split())
    matches = []
    for item in tasks:
        title = " ".join(item["title"].casefold().split())
        label = LABEL[item["kind"]].casefold() + " · " + title
        if title and (label in query or title in query and (len(title) >= 3 or READ.search(message))):
            matches.append(item)
    if len(matches) > 1:
        numbered = [t for t in matches if re.search(r"·\s*" + str(t["sequence"]) + r"(?!\d)", query)]
        if len(numbered) == 1:
            return numbered
    return matches


def select(tasks, message, guard, question, kinds):
    matches = named(tasks, message)
    if matches:
        return matches[0] if len(matches) == 1 else None
    if READ.search(message):
        workflows = {v for k, v in WORKFLOWS.items() if k in message}
        if workflows:
            eligible = [t for t in tasks if t["workflow_id"] in workflows]
            return eligible[0] if len(eligible) == 1 else None
        if len(tasks) == 1:
            return tasks[0]
    if question.search(message) or READ.search(message):
        labels = [kind for kind, pattern in kinds.items() if pattern.search(message)]
        if labels:
            eligible = [task for task in tasks if task["kind"] in labels]
            return eligible[0] if len(eligible) == 1 else None
    if guard and not READ.search(message):
        return next((t for t in tasks if t["kind"] == guard.get("discussion_slot")
                     and t["operation_id"] == guard.get("discussion_child")), None)


def excerpt(text, limit):
    return "\n".join(line for line in (text or "").splitlines() if not child_evidence._PRIVATE.search(line))[:limit]


def broader(question, rows, links):
    # Only an explicit request to read the child can request an overview without matching keywords.
    if not READ.search(question):
        return {"evidence_missing": True}
    items = []
    for row in rows[:3]:
        text = excerpt(row["markdown"], 3200)
        if text:
            items.append({"id": row["candidate_id"], "name": row["artifact_name"],
                          "excerpt": text, "truncated": text != row["markdown"]})
    return {"artifacts": items, "citations": [u for u in links if any(u in i["excerpt"] for i in items)][:6]} if items else {"evidence_missing": True}


def interview_point(db, scope, task):
    from .guided_grill import pending
    return pending(db, scope, task)


def _interview_question(db, scope, task, point):
    from .guided_grill import material
    from .interview_memory import stage_history
    for session in stage_history(db, scope):
        if (session["offer"].get("moment") != "stage_end" or session["offer"]["task_id"] != task
                or session["status"] != "active" or session.get("in_flight")):
            continue
        for question in session["asked"]:
            if question["status"] == "awaiting_answer" and question["id"] == point:
                material(db, scope, session)
                return excerpt(question.get("decision") or question.get("text") or question.get("question"), 600)


def live(db, scope, choice, snapshot, message, discussion=None):
    """Keep the binding stable while a child advances. Never substitute a new answer target."""
    if snapshot["status"] == "completed" and choice["kind"] == "design" and discussion == choice["operation_id"]:
        if point := interview_point(db, scope, choice["child_task_id"]):
            return {**{k: snapshot[k] for k in ("operation_id", "kind", "base_revision")},
                    "live": True, "interview": True, "point": point}
    if snapshot["status"] not in ("awaiting_answer", "retryable", "invalid_result", "paused", "running", "queued"):
        return snapshot
    result = {k: snapshot[k] for k in ("operation_id", "kind", "base_revision")}
    result["live"] = True
    task = choice["child_task_id"] or choice["task_id"]
    card = gds_execution_state.public(db, scope, task, snapshot["status"])
    if card:
        result["point"] = card["checkpoint"]["id"]
    return result


# ADR-0041. Only display advice from the same main thread and question. It has no execution authority.
_LABELS = {"可以起草": "ready", "换组提问": "next", "更新问题": "update", "问题已过时": "stale", "建议回复": "answer", "恢复原问题": "restore"}


def feedback(reply):
    if not reply:
        return None
    line = reply.rstrip().rsplit("\n", 1)[-1].strip()
    match = re.fullmatch(r"(可以起草|换组提问|更新问题|问题已过时|建议回复|恢复原问题)[：:]([^\r\n]{1,600})", line)
    if match and (text := match[2].strip()) and excerpt(text, 600) == text:
        return {"kind": _LABELS[match[1]], "text": text}


def last_feedback(db, scope, thread, operation, point, before=2**63-1):
    if not point:
        return None
    rows = db.execute(
        """SELECT t.sequence, t.reply FROM project_chat_turn t JOIN project_chat_reference r
           USING (workspace_id,project_id,operation_id)
           WHERE t.workspace_id=? AND t.project_id=? AND t.thread_id=? AND t.kind='chat'
           AND t.sequence<? AND t.reply IS NOT NULL AND json_valid(r.snapshot)
           AND json_extract(r.snapshot,'$.live')=1 AND json_extract(r.snapshot,'$.operation_id')=?
           AND json_extract(r.snapshot,'$.point')=? ORDER BY t.sequence DESC""",
        (*scope, thread, before, operation, point))
    latest, distinct = None, set()
    for row in rows:
        if not (advice := feedback(row["reply"])):
            continue
        if latest is None:
            latest = dict(advice, point=point, sequence=row["sequence"])
        if advice["kind"] == "restore":
            break
        if advice["kind"] == "next":
            distinct.add(advice["text"].split("｜")[0].strip())
            if len(distinct) == 3:
                break
    if latest and distinct:
        latest["groups_advanced"] = len(distinct)
    return latest


def include(db, scope, turn, reference):
    """Reauthorize at read time. No siblings, hidden prompts, tool streams, attachment bodies or pending sends."""
    from . import project_chat_context as context
    result = {}
    try:
        rows = context._choices(db, scope, turn["thread_id"], reference["operation_id"], 1)
        if len(rows) != 1 or rows[0]["sequence"] >= turn["sequence"]:
            return result
        choice = rows[0]
        task = choice["child_task_id"] or choice["task_id"]
        current = context._reference_context(db, scope, choice, turn["text"])
        if current["status"] == "unavailable" or not context._owned_workflow(db, scope, choice, task):
            return result
        if reference.get("interview"):
            if current["status"] != "completed" or not (question := _interview_question(db, scope, task, reference["point"])):
                return {}
            result.update(status="awaiting_answer", question=question, can_propose=True, interview=True)
        elif reference.get("live"):
            status = result["status"] = current["status"]
            card = gds_execution_state.public(db, scope, task, status)
            point = card["checkpoint"]
            if reference.get("point") == point["id"] and status in ("awaiting_answer", "invalid_result", "retryable", "paused"):
                if plan := card.get("question_plan"):
                    result["question_groups"] = {k: plan[k] for k in ("remaining", "label")}
                result["question"] = excerpt(point.get("question"), 600)
                result["choices"] = [excerpt(c, 160) for c in point.get("choices", [])]
                result["draft"] = excerpt(card.get("unaccepted_draft") or card.get("stage_review") or card.get("stage_draft"), 6000)
                result["can_propose"] = status == "awaiting_answer" and "pending_reply" not in card
        if result.get("can_propose") and (prior := last_feedback(
                db, scope, turn["thread_id"], reference["operation_id"], reference["point"], turn["sequence"])):
            result["previous_advice"] = {key: prior[key] for key in ("kind", "text")}
            if groups := result.get("question_groups"):
                groups["remaining"] = max(1, groups["remaining"] - prior.get("groups_advanced", 0))
        if READ.search(turn["text"]):
            discussions = db.execute(
                """SELECT s.text, t.reply FROM project_chat_turn t JOIN intake_source s
                   ON s.id=t.source_id AND s.operation_id=t.operation_id AND s.disposition='conversation'
                   WHERE t.workspace_id=? AND t.project_id=? AND t.thread_id=? AND t.kind='child_chat'
                   AND t.sequence<? AND t.reply IS NOT NULL ORDER BY t.sequence DESC LIMIT 4""",
                (*scope, "child:" + choice["task_id"], turn["sequence"])).fetchall()
            if discussions:
                result["recent_discussion"] = [{"message": excerpt(r["text"], 480), "reply": excerpt(r["reply"], 900)}
                                               for r in reversed(discussions)]
    except (ProjectError, KeyError, ValueError, TypeError, RecursionError):
        return {}
    return result


def settle(db, identity, revision, view, body, required):
    """Advance only the view revision when the lost submission provably never registered."""
    from .conversation_state import _put, _TOKEN, _json, _invalid
    operation = body["settle_child"]
    if not isinstance(operation, str) or not _TOKEN.fullmatch(operation) or view is None:
        _invalid()
    if _json(body["view"]) != _json(view) or not any(d["slot"] == "child" for d in view["drafts"]):
        raise ProjectError("operation_conflict", "Keep the current view and read the original operation.")
    if db.execute("SELECT 1 FROM executor_attempt WHERE workspace_id=? AND project_id=? AND operation_id=?",
                  (*identity[:2], operation)).fetchone():
        raise ProjectError("operation_conflict", "Read the registered operation from history.")
    if revision == body["revision"]:
        revision += 1
        _put(db, identity, revision, view)
    return {**{k: body[k] for k in required}, "workspace_id": identity[0], "revision": revision, "settled": operation}
