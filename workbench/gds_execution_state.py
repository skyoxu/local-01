"""Persist task checkpoints and candidates in the project transaction (AD-1, AD-3)."""

from hashlib import sha256
import json

from .gdd_progress import design_replies, select_mode
from . import execution_runs
from . import gds_stage_sequence as staged
from .gds_research import RESEARCH_ID, RESEARCH_UNAVAILABLE
from .gds_sources import CANDIDATE_PUBLICATION, select_design_input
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
    if request.source_id is not None:
        select_design_input(connection, scope[1], intent.base_revision, request.source_id, scope[0])
    saved = checkpoint(task_id, intent.operation_id, starting_step(request))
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
    blocker = saved.pop("blocker_message", None)
    saved.pop("design_replies", None)
    approved = saved.pop("approved_sections", None)
    draft = saved.pop("ready_draft", None)
    review = saved.pop("review_preview", None)
    saved.pop("final_answered", None)
    saved.pop("revision_feedback", None)
    reviewed = saved.pop("reviewed_document", None)
    saved.pop("research_urls", None)
    saved.pop("research_failures", None)
    if approved is not None:
        saved["completed_steps"] = [section["step"] for section in approved]
    card = {"workflow_id": row["workflow_id"], "mode": row["mode"], "source_id": row["source_id"],
            "checkpoint": saved, "attempt": row["attempt_no"]}
    if pending is not None and status in ("invalid_result", "retryable", "unavailable"):
        card["pending_reply"] = pending
    if blocker is not None and status in ("retryable", "invalid_result"):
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
    workflow_id = row["workflow_id"]
    is_staged = bool(staged.native_steps(workflow_id))
    answer = staged.checkpoint_answer(saved, intent.prompt)
    choice_mismatch = saved["choices"] and answer not in saved["choices"]
    wants_full_review = is_staged and staged.full_review_requested(workflow_id, saved, answer)
    revising = bool(choice_mismatch and not wants_full_review and is_staged
                    and (saved.get("ready_draft") or saved.get("review_preview")))
    if choice_mismatch and not (wants_full_review or revising):
        raise ProjectError("gds_choice_mismatch", "Select one of the saved workflow choices.")
    pending = saved.get("pending_reply")
    if pending is not None and intent.prompt != pending:
        raise ProjectError("gds_saved_reply_mismatch", "Retry the exact reply saved for this checkpoint.")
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
    if transition is not None:
        step, progress = transition
        progress["pending_reply"] = intent.prompt
        saved = checkpoint(task["task_id"], intent.operation_id, step, metadata=progress)
    connection.execute(
        """UPDATE executor_gds SET attempt_no=attempt_no+1, checkpoint=?
           WHERE workspace_id=? AND project_id=? AND task_id=?""",
        (json.dumps(saved, ensure_ascii=False), *scope, task["task_id"]),
    )


def load(connection, scope, task, registry):
    saved = read(connection, scope, task["task_id"])
    if saved is None:
        return None
    documents = () if saved["source_id"] is None else select_design_input(
        connection, scope[1], task["base_revision"], saved["source_id"], scope[0],
    )
    workflow, files = registry.load(saved["workflow_id"])
    return WorkflowRun(workflow, files, saved["mode"], saved["initial_prompt"], documents,
                       json.loads(saved["checkpoint"]), saved["attempt_no"])


def update_checkpoint(connection, scope, task, saved, *, blocked=False):
    current = read(connection, scope, task["task_id"])
    previous = json.loads(current["checkpoint"])
    if blocked and "pending_reply" in previous:
        saved = {**previous, "blocker_message": saved["question"]}
    replies = design_replies(previous)
    if replies:
        saved = {**saved, "design_replies": replies}
    connection.execute(
        "UPDATE executor_gds SET checkpoint=? WHERE workspace_id=? AND project_id=? AND task_id=?",
        (json.dumps(saved, ensure_ascii=False), *scope, task["task_id"]),
    )


def close_checkpoint(connection, scope, task, result):
    progress = {field: result[field] for field in ("working_mode", "reviewed_steps", "completed_steps") if field in result}
    saved = checkpoint(task["task_id"], task["operation_id"], result["workflow_step"], metadata=progress)
    update_checkpoint(connection, scope, task, saved)


def insert_candidates(connection, scope, task, materials):
    results = []
    for name, markdown in materials:
        key = f'{scope[0]}/{scope[1]}/{task["task_id"]}/{task["operation_id"]}/{name}'
        candidate_id = sha256(key.encode("ascii")).hexdigest()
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
        f"""SELECT material.candidate_id AS id, material.artifact_name AS name, material.base_revision,
                   material.operation_id, material.markdown, material.sha256, workflow.source_id,
                   ({CANDIDATE_PUBLICATION}) AS published_current
            FROM executor_gds_candidate AS material
            JOIN executor_gds AS workflow USING (workspace_id, project_id, task_id)
            WHERE workspace_id=? AND project_id=? AND task_id=? ORDER BY material.rowid""",
        (*scope, task_id),
    )
    return [{**dict(row), "workspace_id": scope[0], "project_id": scope[1], "task_id": task_id} for row in rows]
