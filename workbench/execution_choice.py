"""Bind optional task results to the choice and edit state at dispatch (AD-1, AD-3, AD-4)."""

import json

from . import project_options
from .gds_publications import verified_result_ids
from .paths import ProjectError


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_choice_window (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           project_revision INTEGER NOT NULL, research_generation INTEGER NOT NULL,
           narrative_generation INTEGER NOT NULL, PRIMARY KEY (workspace_id, project_id, task_id))""",
    )


def bind(connection, scope, task_id, project):
    connection.execute(
        """INSERT INTO executor_choice_window VALUES (?, ?, ?, ?, ?, ?)""",
        (*scope, task_id, project["revision"], project_options.generation(connection, scope, "research"),
         project_options.generation(connection, scope, "narrative")),
    )


def window(connection, scope, task, workflow_id):
    option = project_options.WORKFLOW_OPTIONS.get(workflow_id)
    if option is None:
        return None
    saved = connection.execute(
        """SELECT * FROM executor_choice_window WHERE workspace_id=? AND project_id=? AND task_id=?""",
        (*scope, task["task_id"]),
    ).fetchone()
    return {"scope": option, "generation": saved[option + "_generation"] if saved else 0,
            "revision": saved["project_revision"] if saved else task["base_revision"]}


def current(window, option_state):
    if window is None:
        return True
    choice = option_state["choices"][window["scope"]]
    return (choice["generation"] == window["generation"] and option_state["revision"] == window["revision"]
            and choice["choice"] not in ("declined", "skipped"))


def narrative_publication(connection, scope, project, task, source_current):
    state = project_options.choices(connection, project, scope)
    narrative = state["choices"]["narrative"]
    launch = window(connection, scope, task, project_options.NARRATIVE_ID)
    return {"project_revision": state["revision"], "generation": narrative["generation"],
            "eligible": source_current and narrative["choice"] == "undecided" and current(launch, state)}


def require_current(connection, scope, project, task, workflow_id):
    project_options.require_workflow(project, workflow_id)
    if not current(window(connection, scope, task, workflow_id), project_options.choices(connection, project, scope)):
        raise ProjectError("option_superseded", "This task belongs to an earlier option choice or GDD. Start a new task.")


def mark_card(connection, scope, card, option_state):
    workflow_id = card.get("gds", {}).get("workflow_id")
    values = card.get("choice_window") or window(connection, scope, card, workflow_id)
    if values is not None:
        card["choice_window"] = values
        card["option_current"] = current(values, option_state)
    return card


def main_records(connection, scope, project, revision, role):
    state = project_options.choices(connection, project, scope)
    research = state["choices"]["research"]
    narrative = state["choices"]["narrative"]
    rows = connection.execute(
        """SELECT result.task_id, result.result_id, result.payload, gds.task_id AS workflow_task
           FROM executor_parent_result AS result
           JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           LEFT JOIN executor_gds AS gds USING (workspace_id, project_id, task_id)
           LEFT JOIN executor_choice_window AS window USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND task.role=? AND task.base_revision=?
           AND CASE gds.workflow_id
               WHEN ? THEN ? != 'skipped' AND COALESCE(window.research_generation, 0)=?
                           AND COALESCE(window.project_revision, task.base_revision)=?
               WHEN ? THEN ? != 'declined' AND COALESCE(window.narrative_generation, 0)=?
                           AND COALESCE(window.project_revision, task.base_revision)=?
               ELSE TRUE END
           ORDER BY result.sequence DESC""",
        (*scope, role, revision, project_options.RESEARCH_ID, research["choice"], research["generation"],
         project["revision"], project_options.NARRATIVE_ID, narrative["choice"], narrative["generation"],
         project["revision"]),
    )
    publications = None
    history = []
    for row in rows:
        if row["workflow_task"] is not None:
            if publications is None:
                publications = verified_result_ids(connection, scope)
            if (row["task_id"], row["result_id"]) not in publications:
                continue
        try:
            result = json.loads(row["payload"])
        except (TypeError, ValueError, RecursionError):
            continue
        # A missing workflow row cannot turn its former GDS receipt into an ordinary task.
        if not isinstance(result, dict) or (row["workflow_task"] is None and
                {"source_contract", "candidate_refs", "workflow_step"}.intersection(result)):
            continue
        history.append((row["task_id"], result))
        if len(history) == 8:
            break
    return list(reversed(history))
