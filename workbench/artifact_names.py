"""Reserve project display names before initial design or research dispatch (AD-6, ADR-0031, ADR-0035)."""

from .gds_research import MAX_RESEARCH_FAILURES, RESEARCH_ID, RESEARCH_UNAVAILABLE
from .gds_sources import _present
from .gds_workflow import _ARTIFACTS, REPORT
from .paths import ProjectError, validate_name


_NATIVE = {file.casefold() for group in _ARTIFACTS.values() for file in group} | {REPORT.casefold()}


def _claimed(db, scope, key):
    if not _present(db, "artifact_name_request"):
        return False
    # A colon cannot start a valid Windows filename. Keep the original name and operation for replay.
    db.execute(
        """UPDATE artifact_name_request SET folded=':' || operation_id
           WHERE workspace_id=? AND project_id=? AND folded=? AND operation_id IN (
               SELECT turn.operation_id FROM project_chat_turn AS turn
               JOIN executor_task AS task USING (workspace_id, project_id, task_id)
               JOIN executor_gds AS gds USING (workspace_id, project_id, task_id)
               LEFT JOIN executor_gds_candidate AS candidate USING (workspace_id, project_id, task_id)
               LEFT JOIN executor_parent_result AS result USING (workspace_id, project_id, task_id)
               WHERE turn.workspace_id=? AND turn.project_id=? AND turn.kind='research' AND gds.workflow_id=?
                 AND task.status='unavailable' AND task.diagnostic=?
                 AND CASE WHEN json_valid(gds.checkpoint) THEN json_extract(gds.checkpoint,'$.research_failures') END=?
                 AND candidate.task_id IS NULL AND result.task_id IS NULL)""",
        (*scope, key, *scope, RESEARCH_ID, RESEARCH_UNAVAILABLE, MAX_RESEARCH_FAILURES),
    )
    return db.execute(
        "SELECT 1 FROM artifact_name_request WHERE workspace_id=? AND project_id=? AND folded=?",
        (*scope, key),
    ).fetchone() is not None


def available(db, scope, name, items):
    validate_name(name)
    if name != name.strip() or not name.lower().endswith(".md") or len(name) < 4:
        raise ProjectError("invalid_name", "Enter a Markdown filename ending in .md.")
    key = name.casefold()
    reserved = _claimed(db, scope, key)
    if (key in _NATIVE or reserved or any(key in (item["native_name"].casefold(), item["filename"].casefold())
                                          for item in items.values())):
        raise ProjectError("artifact_name_conflict", "This name is already in use. Choose a new filename.")


def receipt(db, scope, turn):
    if "kind" in turn.keys() and turn["kind"] in ("design", "research") and _present(db, "artifact_name_request"):
        row = db.execute(
            "SELECT filename FROM artifact_name_request WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*scope, turn["operation_id"]),
        ).fetchone()
        if row:
            return {"artifact_filename": row["filename"]}
    return {}


def reserve(db, scope, project, body):
    """Use the enclosing chat transaction. Identical replays still pass the normal chat fingerprint check."""
    from .artifact_revisions import history

    requested = {key: body[key] for key in ("artifact_filename",) if key in body}
    if requested and body.get("kind") not in ("design", "research"):
        raise ProjectError("invalid_request", "Choose a design or research request to name its result.")
    if not requested and not _present(db, "artifact_name_request"):
        return
    prior = db.execute(
        "SELECT kind, operation_id FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*scope, body["operation_id"]),
    ).fetchone()
    if prior:
        if requested != receipt(db, scope, prior):
            raise ProjectError("operation_conflict", "This operation already has a different display name.")
        return
    if not requested:
        return
    name = requested["artifact_filename"]
    available(db, scope, name, history(db, scope, project)[0])
    db.execute(
        """CREATE TABLE IF NOT EXISTS artifact_name_request (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           filename TEXT NOT NULL, folded TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, operation_id), UNIQUE (workspace_id, project_id, folded))"""
    )
    db.execute("INSERT INTO artifact_name_request VALUES (?, ?, ?, ?, ?)",
               (*scope, body["operation_id"], name, name.casefold()))


def replacement_parents(db, scope):
    """Follow only scoped, current links, even if a later answer changed the child's operation."""
    if not all(_present(db, table) for table in ("executor_history_gap", "executor_task", "executor_attempt")):
        return {}
    return dict(db.execute(
        """SELECT gap.replacement_task_id, gap.task_id FROM executor_history_gap AS gap
           JOIN executor_task AS parent USING (workspace_id, project_id, task_id, operation_id)
           JOIN executor_attempt AS child ON child.workspace_id=gap.workspace_id AND child.project_id=gap.project_id
                AND child.task_id=gap.replacement_task_id AND child.operation_id=gap.replacement_id
           WHERE gap.workspace_id=? AND gap.project_id=? AND parent.status='missing_session'""", scope,
    ))


def initial_task(parents, task_id):
    seen = set()
    while task_id in parents:
        if task_id in seen:
            return None
        seen.add(task_id)
        task_id = parents[task_id]
    return task_id


def primary_labels(db, scope):
    """Follow the initial operation through the durable task binding, including resumed final turns."""
    if not all(_present(db, table) for table in (
            "artifact_name_request", "project_chat_turn", "project_chat_design_context")):
        return {}
    records = db.execute(
        """SELECT request.filename, request.folded, turn.kind, turn.task_id, design.child_task_id
           FROM artifact_name_request AS request
           JOIN project_chat_turn AS turn USING (workspace_id, project_id, operation_id)
           LEFT JOIN project_chat_design_context AS design ON design.workspace_id=turn.workspace_id
                AND design.project_id=turn.project_id AND design.main_task_id=turn.task_id
           WHERE request.workspace_id=? AND request.project_id=? AND turn.kind IN ('design', 'research')""", scope,
    )
    return {(row["child_task_id"] if row["kind"] == "design" else row["task_id"]): row["filename"]
            for row in records if isinstance(row["filename"], str) and row["filename"].casefold() == row["folded"]}


def primary_file(task):
    return REPORT if task["mode"] == "validate" else _ARTIFACTS[task["workflow_id"]][0]
