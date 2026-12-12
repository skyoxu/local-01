"""Publish one authoritative successor for each confirmed mechanics result (AD-1, AD-3)."""

from .mechanics import MECHANICS_ROLE


def initialize(connection):
    if connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='mechanics_successor'"
    ).fetchone():
        return
    connection.execute(
        """CREATE TABLE mechanics_successor (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
           parent_result_id TEXT NOT NULL, parent_task_id TEXT NOT NULL,
           child_result_id TEXT NOT NULL, child_task_id TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, parent_result_id),
           UNIQUE (workspace_id, project_id, child_result_id))"""
    )
    if not connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='executor_mechanics_recheck'"
    ).fetchone():
        return
    connection.execute(
        """INSERT OR IGNORE INTO mechanics_successor
           SELECT child.workspace_id, child.project_id, parent.result_id, parent.task_id, child.result_id, child.task_id
           FROM executor_parent_result AS child
           JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           JOIN executor_mechanics_recheck AS saved USING (workspace_id, project_id, task_id)
           JOIN executor_parent_result AS parent ON parent.workspace_id=child.workspace_id
             AND parent.project_id=child.project_id AND parent.task_id=saved.prior_task_id
             AND parent.result_id=json_extract(saved.basis, '$.result_id')
           WHERE task.role=? AND task.status='completed' AND task.session_id IS NOT NULL
             AND json_extract(child.payload, '$.review_of.result_id')=parent.result_id
             AND json_extract(child.payload, '$.review_of.task_id')=parent.task_id
             AND json_extract(child.payload, '$.source.source_id')=json_extract(saved.basis, '$.source.source_id')
             AND json_extract(child.payload, '$.current_revision')=1 AND parent.sequence < child.sequence
           ORDER BY child.sequence""",
        (MECHANICS_ROLE,),
    )


def publish(connection, scope, task_id, projection, review):
    connection.execute(
        """INSERT INTO mechanics_successor
           (workspace_id, project_id, parent_result_id, parent_task_id, child_result_id, child_task_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (*scope, review.basis["result_id"], review.task_id, projection["result_id"], task_id),
    )


def successor(connection, scope, result_id):
    return connection.execute(
        """SELECT child_task_id, child_result_id FROM mechanics_successor
           WHERE workspace_id=? AND project_id=? AND parent_result_id=?""",
        (*scope, result_id),
    ).fetchone()


def authoritative(connection, scope, projection):
    result_id = projection["result_id"]
    if successor(connection, scope, result_id) is not None:
        return False
    prior = projection.get("review_of")
    if prior is None:
        return True
    linked = successor(connection, scope, prior["result_id"])
    return linked is not None and linked["child_result_id"] == result_id


def decisions(connection, scope, result_id):
    return connection.execute(
        """WITH RECURSIVE ancestors(result_id) AS (
               SELECT ? UNION SELECT edge.parent_result_id FROM mechanics_successor AS edge
               JOIN ancestors ON edge.child_result_id=ancestors.result_id
               WHERE edge.workspace_id=? AND edge.project_id=?
           )
           SELECT decision.fact_id, decision.source_id, decision.reason, decision.created_utc
           FROM executor_mechanics_discard AS decision JOIN ancestors USING (result_id)
           WHERE decision.workspace_id=? AND decision.project_id=? ORDER BY decision.created_utc""",
        (result_id, *scope, *scope),
    ).fetchall()
