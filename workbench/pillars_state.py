"""Bind pillar reviews to their immutable GDD (E03.2, AD-1, AD-3)."""

from .gds_sources import DesignInput, current_design_inputs, select_design_input
from .paths import ProjectError
from .pillars import PillarSource


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_pillars (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           source_id TEXT NOT NULL, revision INTEGER NOT NULL, filename TEXT NOT NULL,
           original BLOB NOT NULL, encoding TEXT NOT NULL, text TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, task_id))"""
    )


def register(connection, scope, task_id, intent):
    reference = next((item for item in current_design_inputs(connection, scope[1], scope[0])
                      if item["id"] == intent.pillar_source), None)
    if reference is None:
        raise ProjectError("pillar_source_mismatch", "Select a current GDD source from this project.")
    document, *_ = select_design_input(connection, scope[1], reference["revision"], reference["id"], scope[0])
    source = PillarSource(reference["id"], reference["revision"], document)
    source.prompt()
    connection.execute(
        """INSERT INTO executor_pillars
           (workspace_id, project_id, task_id, source_id, revision, filename, original, encoding, text)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*scope, task_id, source.id, source.revision, document.name, document.original, document.encoding, document.text),
    )


def load(connection, scope, task_id):
    row = connection.execute(
        "SELECT * FROM executor_pillars WHERE workspace_id=? AND project_id=? AND task_id=?", (*scope, task_id),
    ).fetchone()
    if row is None:
        raise ProjectError("pillar_source_mismatch", "The pillar task's saved GDD is unavailable.")
    return PillarSource(row["source_id"], row["revision"],
                        DesignInput(row["filename"], row["original"], row["encoding"], row["text"]))


def effective(connection, scope, projection):
    source = projection["source"]
    current = any(item["id"] == source["source_id"] and item["revision"] == source["revision"]
                  for item in current_design_inputs(connection, scope[1], scope[0]))
    if current:
        try:
            document, *_ = select_design_input(connection, scope[1], source["revision"], source["source_id"], scope[0])
            current = document.sha256 == source["sha256"]
        except ProjectError:
            current = False
    return {**projection, "current_revision": current, "evidence_status": "current" if current else "historical"}
