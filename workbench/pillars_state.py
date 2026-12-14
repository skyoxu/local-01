"""Bind pillar reviews to their immutable GDD (E03.2, AD-1, AD-3)."""

from . import pillar_feedback, save_evidence as ledger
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

    columns = {r[1] for r in connection.execute("PRAGMA table_info(executor_pillars)")}
    for field in ("event_id", "result_hash"):
        if field not in columns:
            connection.execute(f"ALTER TABLE executor_pillars ADD COLUMN {field} TEXT")


def automatic(connection, scope, source_id):
    # Reserve the manual entry as soon as the GDD save commits, including the queued interval.
    return any(j["kind"] == "pillars" or (j["kind"] == "mechanics" and j["epoch"] is not None)
               for j in ledger.rows(connection, scope, source_id))


def register(connection, scope, task_id, intent):
    reference = next((item for item in current_design_inputs(connection, scope[1], scope[0])
                      if item["id"] == intent.pillar_source), None)
    if reference is None:
        raise ProjectError("pillar_source_mismatch", "Select a current GDD source from this project.")
    document, *_ = select_design_input(connection, scope[1], reference["revision"], reference["id"], scope[0])
    event = intent.pillar_event
    if not event and automatic(connection, scope, reference["id"]):
        raise ProjectError("pillar_review_registered", "Use the saved review or retry that exact attempt.")
    snapshot = pillar_feedback.read(connection, scope, event) if event else None
    source = PillarSource(reference["id"], reference["revision"], document, event, snapshot)
    source.prompt()
    connection.execute(
        """INSERT INTO executor_pillars
           (workspace_id, project_id, task_id, source_id, revision, filename, original, encoding, text, event_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*scope, task_id, source.id, source.revision, document.name, document.original, document.encoding, document.text, event),
    )


def load(connection, scope, task_id):
    row = connection.execute(
        "SELECT * FROM executor_pillars WHERE workspace_id=? AND project_id=? AND task_id=?", (*scope, task_id),
    ).fetchone()
    if row is None:
        raise ProjectError("pillar_source_mismatch", "The pillar task's saved GDD is unavailable.")
    event = dict(row).get("event_id")
    snapshot = pillar_feedback.read(connection, scope, event) if event else None
    return PillarSource(row["source_id"], row["revision"],
                        DesignInput(row["filename"], row["original"], row["encoding"], row["text"]), event, snapshot)


def public(connection, scope, task_id):
    """Keep a broken review visible without supplying a substitute input to execution."""
    try:
        return load(connection, scope, task_id).metadata
    except ProjectError as error:
        row = connection.execute("""SELECT source_id, revision, filename FROM executor_pillars
            WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, task_id)).fetchone()
        return {**(dict(row) if row else {}), "evidence_status": "unavailable", "diagnostic": error.code}


def finish(connection, scope, project, row, task, projection, running, materials, stopped):
    from . import execution_choice
    from .narrative_options import FIT_FIELD

    source = load(connection, scope, row["task_id"])
    if (not running or row["session_id"] != task["session_id"] or projection.get("source") != source.metadata
            or materials or source.binding != projection.get("mechanics_revision")):
        raise ProjectError("pillar_source_mismatch", "The confirmed pillar review scope has changed.")
    result = effective(connection, scope, projection, publishing=True)
    if stopped:
        result.update(current_revision=False, evidence_status="historical")
    if FIT_FIELD in result:
        result["narrative_publication"] = execution_choice.narrative_publication(
            connection, scope, project, row, result["current_revision"])
    if source.event:
        connection.execute("""UPDATE executor_pillars SET result_hash=?
            WHERE workspace_id=? AND project_id=? AND task_id=?""",
            (ledger.digest(result), *scope, row["task_id"]))
    return result


def effective(connection, scope, projection, *, publishing=False):
    source = projection["source"]
    current = projection.get("current_revision", True) and any(item["id"] == source["source_id"] and item["revision"] == source["revision"]
                  for item in current_design_inputs(connection, scope[1], scope[0]))
    if current:
        try:
            document, *_ = select_design_input(connection, scope[1], source["revision"], source["source_id"], scope[0])
            current = document.sha256 == source["sha256"]
            binding = projection.get("mechanics_revision")
            jobs = [j for j in ledger.rows(connection, scope, source["source_id"]) if j["kind"] == "pillars"]
            if binding:
                job = next((j for j in jobs if j["event_id"] == binding["event_id"]), None)
                if not job or not job["task_id"]:
                    raise ProjectError("evidence_changed", "Missing review task.")
                pillar_feedback.verify(connection, scope, job)
                saved = load(connection, scope, job["task_id"])
                current = current and saved.binding == binding and saved.document == document
                if not publishing:
                    current = current and pillar_feedback.confirmed(connection, scope, job, projection)
            elif jobs:
                current = False
        except (ProjectError, KeyError, ValueError, TypeError):
            current = False
    return {**projection, "current_revision": current, "evidence_status": "current" if current else "historical"}
