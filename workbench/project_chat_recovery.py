"""Join a verified native history replacement to its original chat turn (AD-3, AD-4)."""

from . import execution_choice, execution_history, project_chat_context, session_memory
from .design_projection import delegation_history
from .execution_intent import _ROLE
from .gds_sources import design_edit_inputs
from .paths import ProjectError


def _original(connection, scope, proof):
    from .project_chat import _turn

    turn = _turn(connection, scope, proof["operation_id"])
    if turn is None or turn["task_id"] != proof["original_task_id"]:
        raise ProjectError("session_mismatch", "The missing session does not own this conversation turn.")
    return turn


def main_materials(connection, project, scope, thread):
    """AD-8: ordinary and replacement conversations share the same child boundary."""
    from . import edition_scope, artifact_catalog
    source = edition_scope.source_id(connection, scope, project, thread)
    origins = artifact_catalog._origins(connection, scope)
    children = project_chat_context.child_task_ids(connection, scope)
    inputs = design_edit_inputs(connection, scope[1], scope[0], project["revision"])
    sources = [item for group in inputs for item in group if item["id"] == source and item.get("task_id") not in children]
    records = execution_choice.main_records(connection, scope, project, project["revision"], _ROLE)
    return sources[-4:], delegation_history((key, value) for key, value in records if key not in children and origins.get(key) == thread)


def memory(connection, project, scope, proof):
    turn = _original(connection, scope, proof)
    sources, records = main_materials(connection, project, scope, turn["thread_id"])
    snapshot = session_memory.collect(connection, project, scope, proof["last_checkpoint"],
                                      allowed_sources={item["id"] for item in sources},
                                      include_source_text=False, exact_interview_source=True)
    snapshot["pillar_decisions"] = [
        {field: item[field] for field in ("source_id", "finding_id", "choice", "reason")}
        for item in snapshot["pillar_decisions"]
    ]
    snapshot["verified_design_records"] = records
    snapshot["conversation"] = {"creator_inputs": project_chat_context.creator_inputs(connection, scope, turn)}
    return snapshot


def link(connection, scope, proof, replacement_task, previous_replacement=None):
    from .project_chat import _latest

    turn = _original(connection, scope, proof)
    latest = _latest(connection, scope, turn["thread_id"])
    if latest is None or latest["operation_id"] != turn["operation_id"] or turn["reply"] is not None:
        raise ProjectError("session_replacement_denied", "Only the last unsent conversation turn can be restored.")
    bound_task = previous_replacement or turn["task_id"]
    updated = connection.execute(
        """UPDATE project_chat_thread SET task_id=? WHERE workspace_id=? AND project_id=?
           AND thread_id=? AND task_id=?""",
        (replacement_task, *scope, turn["thread_id"], bound_task),
    )
    if updated.rowcount != 1:
        raise ProjectError("session_mismatch", "The conversation is no longer bound to this original native session.")


def effective_receipt(store, connection, task):
    from .session_replacement import _gap

    if not task.get("history_gap"):
        return None
    gap = _gap(connection, store.scope, task)
    if gap is None or gap["replacement_id"] is None:
        return None
    return execution_history.operation_receipt(store, connection, gap["replacement_id"], gap["replacement_task_id"])


def original_owner(connection, scope, task):
    from .session_replacement import _replacement

    receipt = _replacement(connection, scope, task["task_id"])
    if receipt is not None and receipt["replacement_id"] == task["operation_id"]:
        return receipt["task_id"], receipt["operation_id"]
    return task["task_id"], task["operation_id"]
