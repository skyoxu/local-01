"""Resolve explicit brief dependencies in publication order (AD-6, AD-9, ADR-0031)."""

from hashlib import sha256
import json

from . import artifact_names, brief_progress, execution_runs
from .design_projection import _object
from .gds_research import RESEARCH_ID
from .gds_sources import _present
from .paths import ProjectError


INPUTS = {"research": (RESEARCH_ID, "report"), "design": (brief_progress.ID, "brief")}


def _owner(db, scope, turn, selection):
    from . import project_chat_context

    requested = project_chat_context.requested_reference(db, scope, turn["operation_id"])
    if requested and selection.get("status") == "completed" and requested == selection.get("operation_id"):
        choices = project_chat_context._choices(db, scope, turn["thread_id"], requested, 1)
        if len(choices) == 1 and choices[0]["kind"] == selection["kind"] and choices[0]["sequence"] < turn["sequence"]:
            return choices[0]["child_task_id"] or choices[0]["task_id"]
    raise ProjectError("artifact_unavailable", "Select a completed verified source in this conversation.")


def bind(db, scope, turn, context):
    """Only an explicitly selected report or brief can supply an excerpt to a new brief."""
    from . import gds_publications

    selection = context["creator_selected_child_context"]
    kind = selection["kind"]
    if kind != "research" and context["guide"]["target"] not in (brief_progress.ID, None):
        return
    workflow, key = INPUTS[kind]
    owner = _owner(db, scope, turn, selection)
    for task, result, _, _ in gds_publications.verified_groups(db, scope):
        if (task["task_id"] == owner and task["workflow_id"] == workflow
                and result and result.get("source_contract") == 1 and result["current_revision"]):
            member, = result["lineage"]["members"]
            if not any(a["id"] == member["version_id"] for a in selection.get("artifacts", [])):
                raise ProjectError("brief_topic_required", "Name the selected passage to use in the brief.")
            context["guide"][key] = member
            return
    raise ProjectError("artifact_unavailable", "Select a verified report or brief from this project.")


def _review_owner(db, scope, task, parent, receipt, prompt, original):
    """A replacement may copy a pending answer. Only its proven original owns that review."""
    from . import gds_execution_state
    from .gds_workflow import checkpoint

    owner, operation = task["task_id"], task["operation_id"]
    copied = checkpoint(owner, operation, brief_progress.REVIEW)["id"]
    if not parent or receipt["checkpoint"] != copied:
        return owner, receipt["checkpoint"], None
    gap = db.execute("""SELECT g.task_id,g.operation_id,g.proof,t.session_id FROM executor_history_gap g
                       JOIN executor_task t USING (workspace_id,project_id,task_id,operation_id)
                       WHERE g.workspace_id=? AND g.project_id=? AND g.task_id=?
                       AND g.replacement_task_id=? AND g.replacement_id=?""", (*scope, parent, owner, operation)).fetchone()
    if not gap:
        raise ValueError("Missing replacement approval binding.")
    proof = json.loads(gap["proof"], object_pairs_hook=_object)
    last = proof["last_checkpoint"]
    prior = execution_runs.read(db, scope, gap)
    saved = gds_execution_state.read(db, scope, parent)
    point = json.loads(saved["checkpoint"], object_pairs_hook=_object)
    expected = checkpoint(parent, proof["original_operation_id"], brief_progress.REVIEW)["id"]
    if (proof["original_task_id"] != parent or proof["operation_id"] != gap["operation_id"]
            or proof["original_session_id"] != gap["session_id"] or proof["base_revision"] != task["base_revision"]
            or type(last["cursor"]) is not int or last["status"] != "awaiting_answer"
            or last["gds"]["id"] != expected or point["id"] != expected
            or saved["mode"] != "guided" or saved["workflow_id"] != brief_progress.ID
            or not prior or prior["uncertain"] or prior["prompt"] != prompt
            or not brief_progress.accepting(point, prompt) or point["review_preview"] != original):
        raise ValueError("Unproven original approval.")
    return parent, expected, last["cursor"]


def _approval(db, scope, task, result, original, parent):
    from . import gds_execution_state
    from .gds_workflow import checkpoint

    receipt = result["brief_approval"]
    state = gds_execution_state.read(db, scope, task["task_id"])
    point = json.loads(state["checkpoint"], object_pairs_hook=_object)
    run = execution_runs.read(db, scope, task)
    if (receipt != point.get("brief_approval") or not isinstance(receipt, dict)
            or receipt.get("sha256") != sha256(original.encode("utf-8")).hexdigest()
            or not run or run["prompt"].strip().casefold() not in brief_progress.ADOPT
            or result["workflow_step"] != brief_progress.REVIEW):
        raise ValueError("Missing approval for the exact brief.")
    owner, review_id, cursor = _review_owner(db, scope, task, parent, receipt, run["prompt"], original)
    row = db.execute("""SELECT task FROM executor_event WHERE workspace_id=? AND project_id=? AND task_id=?
                      AND json_extract(task,'$.status')='awaiting_answer'
                      AND json_extract(task,'$.gds.checkpoint.id')=? AND (? IS NULL OR cursor=?)
                      ORDER BY cursor DESC LIMIT 1""", (*scope, owner, review_id, cursor, cursor)).fetchone()
    if not row:
        raise ValueError("The approval does not belong to a saved review.")
    event = json.loads(row["task"], object_pairs_hook=_object)
    if (event["task_id"] != owner or event["gds"]["workflow_id"] != brief_progress.ID
            or checkpoint(owner, event["operation_id"], brief_progress.REVIEW)["id"] != review_id
            or event["gds"]["checkpoint"]["step"] != brief_progress.REVIEW
            or event["gds"]["stage_review"] != original or event["gds"]["checkpoint"]["brief"] != point["brief"]
            or event["gds"]["mode"] != "guided" or event["base_revision"] != task["base_revision"]):
        raise ValueError("The saved review changed.")


def verify(db, scope, task, result, original, inputs):
    """Do not recursively reconstruct a delegated context while checking a publication."""
    from . import project_chat, chat_inputs

    parents = artifact_names.replacement_parents(db, scope)
    _approval(db, scope, task, result, original, parents.get(task["task_id"]))
    if not _present(db, "project_chat_design_context"):
        return []
    initial = artifact_names.initial_task(parents, task["task_id"])
    if not initial:
        raise ValueError("Invalid brief replacement chain.")
    row = db.execute("""SELECT d.context,t.operation_id,i.digest FROM project_chat_design_context d
                     LEFT JOIN project_chat_turn t ON t.workspace_id=d.workspace_id AND t.project_id=d.project_id
                     AND t.task_id=d.main_task_id AND t.kind='design'
                     LEFT JOIN project_chat_input i ON i.workspace_id=t.workspace_id AND i.project_id=t.project_id
                     AND i.task_id=t.task_id AND i.operation_id=t.operation_id
                     WHERE d.workspace_id=? AND d.project_id=? AND d.child_task_id=?""",
                     (*scope, initial)).fetchone()
    if not row:
        return []
    context = json.loads(row["context"], object_pairs_hook=_object)
    turn = project_chat._turn(db, scope, row["operation_id"])
    if not turn or chat_inputs._digest(turn, context) != row["digest"]:
        raise ValueError("The frozen brief context changed.")
    selection = context.get("creator_selected_child_context") or {}
    if not selection:
        if any(key in context["guide"] for _, key in INPUTS.values()):
            raise ValueError("Unexpected brief source.")
        return []
    workflow, key = INPUTS[selection["kind"]]
    member = context["guide"].get(key)
    owner = _owner(db, scope, turn, selection)
    if (not member or inputs.get((owner, workflow)) != member
            or not any(a["id"] == member["version_id"] for a in selection.get("artifacts", []))):
        raise ValueError("Only the original verified passage can supply this brief.")
    return [member]
