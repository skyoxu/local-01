"""Persist task checkpoints and candidates in the project transaction (AD-1, AD-3)."""

from hashlib import sha256
import json

from .design_projection import _object

from .gdd_progress import design_replies, select_mode
from . import research_discovery, brief_progress, design_drafts, execution_runs
from . import gds_stage_sequence as staged
from .gds_research import MAX_RESEARCH_FAILURES, RESEARCH_ID, RESEARCH_UNAVAILABLE
from .gds_sources import _present, checked_validation_input, select_brief, select_design_input
from .gds_workflow import WorkflowRun, checkpoint, starting_step
from .paths import ProjectError


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_gds (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           workflow_id TEXT NOT NULL, mode TEXT NOT NULL, source_id TEXT, initial_prompt TEXT NOT NULL,
           checkpoint TEXT NOT NULL, attempt_no INTEGER NOT NULL,
           PRIMARY KEY (workspace_id, project_id, task_id))""",
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_gds_candidate (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, base_revision INTEGER NOT NULL,
           candidate_id TEXT NOT NULL, artifact_name TEXT NOT NULL, markdown TEXT NOT NULL,
           sha256 TEXT NOT NULL, PRIMARY KEY (workspace_id, project_id, task_id, candidate_id))""",
    )


def register(connection, scope, task_id, intent):
    request = intent.workflow
    saved = checkpoint(task_id, intent.operation_id, starting_step(request))
    if request.id == "gds-gdd" and request.mode != "validate":
        saved["gdd_brief"], _ = select_brief(connection, scope, intent.brief_version)
    if intent.validation_sha256 is not None:
        checked_validation_input(connection, scope, intent.base_revision, request.source_id, intent.validation_sha256)
        saved["validation_sha256"] = intent.validation_sha256
    elif request.id in design_drafts.BRANCHES:
        docs = () if not request.source_id else select_design_input(
            connection, scope[1], intent.base_revision, request.source_id, scope[0])
        saved["branch_input"] = design_drafts.binding(
            connection, scope, intent.base_revision, request.source_id, request.id, docs)
    elif request.source_id is not None:
        select_design_input(connection, scope[1], intent.base_revision, request.source_id, scope[0])
    connection.execute(
        """INSERT INTO executor_gds
           (workspace_id, project_id, task_id, workflow_id, mode, source_id, initial_prompt, checkpoint, attempt_no)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)""",
        (*scope, task_id, request.id, request.mode, request.source_id, intent.prompt, json.dumps(saved)),
    )


def read(connection, scope, task_id):
    return connection.execute(
        "SELECT * FROM executor_gds WHERE workspace_id=? AND project_id=? AND task_id=?",
        (*scope, task_id),
    ).fetchone()


def public(connection, scope, task_id, status):
    row = read(connection, scope, task_id)
    if row is None:
        return None
    saved = json.loads(row["checkpoint"])
    pending = saved.pop("pending_reply", None)
    saved.pop("reply_sha256", None)
    saved.pop("validation_sha256", None)
    draft_only = saved.pop("unaccepted_draft", None)
    blocker = saved.pop("blocker_message", None)
    saved.pop("design_replies", None)
    saved.pop("creative_context", None)
    saved.pop("ux_history", None)
    saved.pop("discussion_context", None)
    approved = saved.pop("approved_sections", None)
    draft = saved.pop("ready_draft", None)
    review = saved.pop("review_preview", None)
    saved.pop("final_answered", None)
    saved.pop("revision_feedback", None)
    reviewed = saved.pop("reviewed_document", None)
    saved.pop("research_urls", None)
    saved.pop("search_focus", None)
    saved.pop("next_search_focus", None)
    saved.pop("scope_dialogue", None)
    saved.pop("new_scope", None)
    failures = saved.pop("research_failures", 0)
    if approved is not None:
        saved["completed_steps"] = [section["step"] for section in approved]
    card = {"workflow_id": row["workflow_id"], "mode": row["mode"], "source_id": row["source_id"],
            "checkpoint": saved, "attempt": row["attempt_no"]}
    from .question_groups import plan
    if status == "awaiting_answer" and (groups := plan(row["mode"], saved)):
        card["question_plan"] = groups
    if draft_only and status == "invalid_result":
        card["unaccepted_draft"] = draft_only
    if pending is not None and status in ("invalid_result", "retryable", "unavailable"):
        card["pending_reply"] = pending
    # AD-4, ADR-0031. Closing a search must not hide its last verified blocker.
    closed_research = (row["workflow_id"] == RESEARCH_ID and status == "unavailable"
                       and failures >= MAX_RESEARCH_FAILURES)
    if blocker is not None and (closed_research or status in ("retryable", "invalid_result")):
        card["blocker_message"] = blocker
    if draft is not None and status in ("awaiting_answer", "invalid_result", "retryable"):
        card["stage_draft"] = draft
    if review is not None and status in ("awaiting_answer", "invalid_result", "retryable"):
        card["stage_review"] = review
    if row["workflow_id"] == RESEARCH_ID and status == "unavailable" and reviewed is not None:
        card["stage_review"] = reviewed
    return card


def resume(connection, scope, task, intent):
    row = read(connection, scope, task["task_id"])
    if row is None:
        if intent.checkpoint_id is not None:
            raise ProjectError("gds_checkpoint_mismatch", "This task has no GDS checkpoint.")
        return
    if execution_runs.research_auth_blocked(task):
        raise ProjectError("task_pending", "Recover the original unsent research operation before answering again.")
    from .conversation_state import consume_child
    from . import previous_question
    guard = intent.view_guard
    checked = {k: v for k, v in guard.items() if k != "previous_question"} if guard is not None else None
    consumed = consume_child(connection, scope, checked, task["task_id"], intent.prompt,
                             answer=intent.checkpoint_id, operation=intent.operation_id)
    saved = json.loads(row["checkpoint"])
    if intent.checkpoint_id != saved["id"]:
        raise ProjectError("gds_checkpoint_mismatch", "Reopen the task and use its saved checkpoint ID.")
    if task["status"] == "completed" or (row["workflow_id"] == RESEARCH_ID and task["status"] == "unavailable"
                                         and task["diagnostic"] == RESEARCH_UNAVAILABLE):
        raise ProjectError("gds_task_closed", "This workflow is closed. Start a new task if needed.")
    if task["session_id"] is None and task["diagnostic"] != RESEARCH_UNAVAILABLE:
        run = execution_runs.read(connection, scope, task)
        install_blocked = (row["workflow_id"] == RESEARCH_ID and task["executor"] == "opencode"
                           and task["status"] == "unavailable" and task["diagnostic"] == "executor_not_installed"
                           and run is not None and not run["uncertain"])
        if not install_blocked:
            raise ProjectError("session_unavailable", "The saved native session cannot be opened.")
    saved.pop("unaccepted_draft", None)
    saved = previous_question.choose(connection, scope, task, row, saved, guard)
    if guard and guard.get("main_reply") and "pending_reply" not in saved:
        from .project_chat_activity import record_main_question
        record_main_question(connection, scope, task["task_id"], intent.operation_id, saved)
        previous_question.remember(connection, scope, task, row, saved, intent.operation_id, guard)
    workflow_id = row["workflow_id"]
    if row["mode"] == "guided":
        brief_progress.check_reply(saved, task["status"], intent.prompt)
    is_staged = bool(staged.native_steps(workflow_id))
    if workflow_id == RESEARCH_ID and saved["question"]:
        research_discovery.require_proposal(saved, intent.prompt)
    answer = staged.checkpoint_answer(saved, intent.prompt)
    choice_mismatch = saved["choices"] and answer not in saved["choices"]
    wants_full_review = is_staged and staged.full_review_requested(workflow_id, saved, answer)
    revising = bool(choice_mismatch and not wants_full_review and is_staged
                    and (saved.get("ready_draft") or saved.get("review_preview")))
    from . import question_groups as groups
    optional = groups.plan(row["mode"], saved)
    if choice_mismatch and not (wants_full_review or revising or optional):
        raise ProjectError("gds_choice_mismatch", "Select one of the saved workflow choices.")
    pending = saved.get("pending_reply")
    if optional and pending is None and guard and guard.get("main_reply") and not guard.get("previous_question"):
        from .child_bridge import last_feedback
        advice = last_feedback(connection, scope, guard["thread_id"], guard["child"], saved["id"])
        if advice and advice["kind"] not in ("restore", "stale"):
            saved["discussion_context"] = {key: advice[key] for key in ("kind", "text")}
            saved["discussed_count"] = min(3, saved.get("discussed_count", 0) + advice.get("groups_advanced", 0))
    if pending is not None and intent.prompt != pending:
        raise ProjectError("gds_saved_reply_mismatch", "Retry the exact reply saved for this checkpoint.")
    if pending is not None:
        from .mention_bindings import retry_answer
        retry_answer(connection, scope, task, workflow_id, intent.operation_id)
    if row["mode"] == "interactive":
        saved = select_mode(saved, answer)
    if saved["question"]:
        saved["pending_reply"] = intent.prompt
        if revising:
            saved["revision_feedback"] = intent.prompt
            saved.pop("final_answered", None)
        elif (is_staged and task["status"] == "awaiting_answer"
              and saved["step"] == staged.completion_step(workflow_id, saved)):
            saved["final_answered"] = True
    transition = staged.approved_transition(workflow_id, saved, answer)
    if workflow_id == RESEARCH_ID and pending is None and research_discovery.restart(
            intent.prompt, task["status"]):
        # Same native session. Previous results remain in the event history only (ADR-0033).
        saved = checkpoint(task["task_id"], intent.operation_id, research_discovery.SCOPE,
                           metadata={"new_scope": intent.prompt, "pending_reply": intent.prompt})
    elif transition is not None:
        step, progress = transition
        progress["pending_reply"] = intent.prompt
        if "branch_input" in saved:
            progress["branch_input"] = saved["branch_input"]
        saved = checkpoint(task["task_id"], intent.operation_id, step, metadata=progress)
    connection.execute(
        """UPDATE executor_gds SET attempt_no=attempt_no+1, checkpoint=?
           WHERE workspace_id=? AND project_id=? AND task_id=?""",
        (json.dumps(saved, ensure_ascii=False), *scope, task["task_id"]),
    )
    return consumed


def load(connection, scope, task, registry):
    saved = read(connection, scope, task["task_id"])
    if saved is None:
        return None
    point = json.loads(saved["checkpoint"])
    point.pop("unaccepted_draft", None)
    if "validation_sha256" in point:
        documents = checked_validation_input(connection, scope, task["base_revision"], saved["source_id"],
                                             point.pop("validation_sha256"))
    else:
        documents = () if saved["source_id"] is None else select_design_input(
            connection, scope[1], task["base_revision"], saved["source_id"], scope[0],
        )
    text = None
    if saved["workflow_id"] in design_drafts.BRANCHES:
        verify_dispatch(connection, scope, saved, point)
        expected = design_drafts.binding(connection, scope, task["base_revision"], saved["source_id"],
                                         saved["workflow_id"], documents,
                                         dispatched=point.get("branch_input", {}).get("brief"))
        if point.get("branch_input") != expected:
            raise ProjectError("design_draft_changed", "The selected draft or companion files changed.")
        _, text = select_brief(connection, scope, expected["brief"]["version_id"])
    if saved["workflow_id"] == "gds-gdd" and saved["mode"] != "validate":
        pinned = point.get("gdd_brief") or {}
        verify_dispatch(connection, scope, saved, point)
        if not pinned.get("version_id"):
            raise ProjectError("gdd_brief_required", "Start a new GDD from a selected brief.")
        ref, text = select_brief(connection, scope, pinned["version_id"])
        if ref != pinned:
            raise ProjectError("gdd_brief_changed", "Review the original brief before continuing.")
    workflow, files = registry.load(saved["workflow_id"])
    from .mention_bindings import content
    project = connection.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    mentions = content(connection, scope, project, task["operation_id"], workflow=saved["workflow_id"])
    return WorkflowRun(workflow, files, saved["mode"], saved["initial_prompt"], documents,
                       point, saved["attempt_no"], text, mentions)


def update_checkpoint(connection, scope, task, saved, *, blocked=False):
    current = read(connection, scope, task["task_id"])
    previous = json.loads(current["checkpoint"])
    if blocked and "pending_reply" in previous:
        saved = {**previous, "blocker_message": saved["question"]}
    for field in ("gdd_brief", "branch_input", "confirmed_topic"):
        if field in previous:
            saved = {**saved, field: previous[field]}
    if "validation_sha256" in previous:
        saved = {**saved, "validation_sha256": previous["validation_sha256"]}
    replies = (previous.get("design_replies", []) if saved.get("deferred_from") == previous.get("id") and
               "deferred_from" in saved else design_replies(previous))
    if replies:
        saved = {**saved, "design_replies": replies}
    connection.execute(
        "UPDATE executor_gds SET checkpoint=? WHERE workspace_id=? AND project_id=? AND task_id=?",
        (json.dumps(saved, ensure_ascii=False), *scope, task["task_id"]),
    )


def verify_dispatch(db, scope, saved, point, *, historical=False):
    fields = ("gdd_brief", "branch_input")
    legacy = historical and not any(key in point for key in fields)
    if legacy and not _present(db, "executor_event"):
        return
    event = db.execute("""SELECT task FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
                       ORDER BY cursor LIMIT 1""", (*scope, saved["task_id"])).fetchone()
    if not event and legacy:
        return
    if event:
        card = json.loads(event["task"], object_pairs_hook=_object)
        gds = card.get("gds") or {}
        original = gds.get("checkpoint") or {}
        if legacy and not any(key in original for key in fields):
            return
        if (all(gds.get(k) == saved[k] for k in ("workflow_id", "mode", "source_id"))
                and all(original.get(k) == point.get(k) for k in fields)):
            return
    raise ProjectError("gdd_brief_changed", "The original design dispatch does not match this checkpoint.")


def _free_reply(point):
    return (isinstance(point, dict) and isinstance(point.get("question"), str) and bool(point["question"])
            and point.get("choices") == [] and point.get("working_mode") != "facilitative")


def former_question(connection, scope, task_id, point):
    """AD-8. A prior public task event can prove draft provenance, never authorize a resume."""
    if not task_id or not _present(connection, "executor_event"):
        return False
    return connection.execute(
        """SELECT 1 FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(CASE WHEN json_valid(task) THEN task END, '$.gds.checkpoint.id')=?
           AND json_extract(task, '$.status')='awaiting_answer' LIMIT 1""",
        (*scope, task_id, point),
    ).fetchone() is not None


def _prior_question(connection, scope, task, attempt):
    """Legacy closed checkpoints can still have an exact running event for the same operation."""
    if not _present(connection, "executor_event"):
        return False
    event = connection.execute(
        """SELECT task FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(CASE WHEN json_valid(task) THEN task END, '$.operation_id')=?
           AND json_extract(CASE WHEN json_valid(task) THEN task END, '$.status')='running'
           ORDER BY cursor DESC LIMIT 1""", (*scope, task["task_id"], task["operation_id"]),
    ).fetchone()
    if not event:
        return False
    card = json.loads(event["task"], object_pairs_hook=_object)
    workflow = card["gds"]
    return (all(card[k] == task[k] for k in ("workspace_id", "project_id", "task_id", "base_revision"))
            and all(workflow[k] == task[k] for k in ("workflow_id", "mode", "source_id"))
            and workflow["attempt"] == attempt and _free_reply(workflow["checkpoint"]))


def completed_reply(connection, scope, task, point, attempt, *, staging):
    if attempt <= 1 or not _present(connection, "executor_run"):
        return None
    run = execution_runs.read(connection, scope, task)
    if run is None or not isinstance(run["prompt"], str):
        return None
    if "reply_sha256" in point:
        if sha256(run["prompt"].encode("utf-8")).hexdigest() != point["reply_sha256"]:
            return None
    elif staging or not _prior_question(connection, scope, task, attempt):
        return None
    return run["prompt"]


def close_checkpoint(connection, scope, task, result):
    progress = {field: result[field] for field in ("working_mode", "reviewed_steps", "deferred_groups", "completed_steps") if field in result}
    current = read(connection, scope, task["task_id"])
    previous = json.loads(current["checkpoint"], object_pairs_hook=_object)
    if current["mode"] == "guided-ux":
        from .ux_progress import history, receipt
        if result.get("ux_decisions") != receipt(previous):
            raise ProjectError("design_draft_changed", "Review the four UX decisions before saving.")
        progress["ux_decisions"] = result["ux_decisions"]
        progress["ux_history"] = history(previous)
    if current["mode"] == "guided":
        if not brief_progress.accepting(previous, previous.get("pending_reply", "")):
            raise ProjectError("brief_review_required", "Only the exact reviewed brief can be adopted.")
        progress["brief_approval"] = result["brief_approval"]
        progress["brief"] = previous["brief"]
    # The scoped executor run already holds the reply. Keep only evidence that it answered a free question.
    if current["attempt_no"] > 1 and _free_reply(previous) and isinstance(previous.get("pending_reply"), str):
        progress["reply_sha256"] = sha256(previous["pending_reply"].encode("utf-8")).hexdigest()
    saved = checkpoint(task["task_id"], task["operation_id"], result["workflow_step"], metadata=progress)
    update_checkpoint(connection, scope, task, saved)


def candidate_identity(scope, task_id, operation_id, name):
    key = f"{scope[0]}/{scope[1]}/{task_id}/{operation_id}/{name}"
    return sha256(key.encode("ascii")).hexdigest()


def insert_candidates(connection, scope, task, materials):
    results = []
    for name, markdown in materials:
        candidate_id = candidate_identity(scope, task["task_id"], task["operation_id"], name)
        digest = sha256(markdown.encode("utf-8")).hexdigest()
        connection.execute(
            """INSERT INTO executor_gds_candidate
               (workspace_id, project_id, task_id, operation_id, base_revision, candidate_id, artifact_name,
                markdown, sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (*scope, task["task_id"], task["operation_id"], task["base_revision"], candidate_id, name, markdown, digest),
        )
        results.append({"id": candidate_id, "name": name, "sha256": digest})
    return results


def artifact_history(connection, scope, task_id):
    rows = connection.execute(
        """SELECT material.candidate_id AS id, material.artifact_name AS name, material.base_revision,
                   material.operation_id, material.markdown, material.sha256, workflow.source_id
            FROM executor_gds_candidate AS material
            LEFT JOIN executor_gds AS workflow USING (workspace_id, project_id, task_id)
            WHERE workspace_id=? AND project_id=? AND task_id=? ORDER BY material.rowid""",
        (*scope, task_id),
    )
    return [{**dict(row), "workspace_id": scope[0], "project_id": scope[1], "task_id": task_id} for row in rows]
