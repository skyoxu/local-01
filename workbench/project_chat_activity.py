"""Project-scoped GDS task receipts shown in the conversation (AD-3, AD-4)."""

from dataclasses import replace

from . import execution_choice, project_options
from .execution_intent import _ROLE
from .gds_registry import GDSRegistry
from .gds_research import RESEARCH_ID
from .gds_workflow import WorkflowRequest
from .paths import ProjectError


def research_intent(connection, project, scope, intent):
    GDSRegistry.require(RESEARCH_ID)
    if project_options.choices(connection, project, scope)["choices"]["research"]["choice"] != "enabled":
        raise ProjectError("research_skipped", "Enable public research in this project before sending its topic.")
    return replace(intent, role=_ROLE, workflow=WorkflowRequest.parse(RESEARCH_ID, "create", None))


def is_research_checkpoint(connection, scope, task_id, checkpoint_id):
    return checkpoint_id is not None and connection.execute(
        """SELECT 1 FROM project_chat_turn JOIN executor_gds USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND task_id=? AND workflow_id=?""",
        (*scope, task_id, RESEARCH_ID),
    ).fetchone() is not None


def receipt(store, connection, kind, task, delegation):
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
    replies = connection.execute(
        """SELECT operation_id, prompt FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=?
           AND rowid > (SELECT MIN(rowid) FROM executor_run WHERE workspace_id=? AND project_id=? AND task_id=?)
           ORDER BY rowid DESC LIMIT 12""",
        (*store.scope, task_id, *store.scope, task_id),
    ).fetchall()
    if replies:
        card["replies"] = [{"operation_id": item["operation_id"], "text": item["prompt"]} for item in reversed(replies)]
    return card
