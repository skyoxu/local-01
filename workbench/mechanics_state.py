"""Persist immutable mechanics selections and creator dispositions (AD-1, AD-3)."""

from datetime import datetime, timezone
import json

from . import mechanics_lineage, mechanics_revisions, save_evidence
from .gds_sources import DesignInput, current_design_inputs, select_design_input
from .mechanics import MECHANICS_ROLE, MechanicSource, _key, _label, parse_selection
from .mechanics_recheck import ReviewInput
from .paths import ProjectError


DISCARD_ROUTE = "/api/projects/execution/discard-mechanic-fact"


def initialize(connection):
    mechanics_revisions.initialize(connection)
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_mechanics (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           source_id TEXT NOT NULL, revision INTEGER NOT NULL, filename TEXT NOT NULL,
           original BLOB NOT NULL, encoding TEXT NOT NULL, text TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, task_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_mechanics_discard (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, result_id TEXT NOT NULL, fact_id TEXT NOT NULL, source_id TEXT NOT NULL,
           reason TEXT NOT NULL, created_utc TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, operation_id),
           UNIQUE (workspace_id, project_id, result_id, fact_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_mechanics_recheck (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           prior_task_id TEXT NOT NULL, basis TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, task_id))"""
    )
    if not any(row[1] == "rule_hash" for row in connection.execute("PRAGMA table_info(executor_mechanics)")):
        connection.execute("ALTER TABLE executor_mechanics ADD COLUMN rule_hash TEXT")
    if not any(row[1] == "event_id" for row in connection.execute("PRAGMA table_info(executor_mechanics)")):
        # ADR-0035. Existing automatic attempts already embed their event in the saved operation ID.
        connection.execute("ALTER TABLE executor_mechanics ADD COLUMN event_id TEXT")
        connection.execute("""UPDATE executor_mechanics AS m SET event_id=substr(t.operation_id,10,64)
            FROM executor_task AS t WHERE m.workspace_id=t.workspace_id AND m.project_id=t.project_id
            AND m.task_id=t.task_id AND t.role=? AND substr(t.operation_id,1,9)='evidence-'
            AND substr(t.operation_id,74,1)='-' AND substr(t.operation_id,10,64) NOT GLOB '*[^a-f0-9]*'
            AND substr(t.operation_id,75) GLOB '[1-9]*'""", (MECHANICS_ROLE,))
    mechanics_lineage.initialize(connection)


def register(connection, scope, task_id, intent, executor):
    from .edition_scope import require_source
    require_source(connection, scope, intent.mechanics_source)
    inputs = current_design_inputs(connection, scope[1], scope[0])
    reference = next((item for item in inputs if item["id"] == intent.mechanics_source), None)
    if reference is None:
        raise ProjectError("mechanics_source_mismatch", "Select the current GDD source from the open project.")
    document, *_ = select_design_input(connection, scope[1], reference["revision"], reference["id"], scope[0])
    review = None
    if intent.review_task_id is not None:
        review = _review(connection, scope, intent.review_task_id, reference["id"])
        connection.execute(
            """INSERT INTO executor_mechanics_recheck (workspace_id, project_id, task_id, prior_task_id, basis)
               VALUES (?, ?, ?, ?, ?)""",
            (*scope, task_id, review.task_id, json.dumps(review.basis, ensure_ascii=False)),
        )
    source = MechanicSource(reference["id"], reference["revision"], document, review)
    from .mechanics_segments import validate
    validate(source, intent.prompt, executor)
    connection.execute(
        """INSERT INTO executor_mechanics
           (workspace_id, project_id, task_id, source_id, revision, filename, original, encoding, text, rule_hash, event_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*scope, task_id, source.source_id, source.revision, document.name, document.original,
         document.encoding, document.text, save_evidence.rules("mechanics"), intent.mechanics_event),
    )


def load(connection, scope, task_id):
    row = connection.execute(
        "SELECT * FROM executor_mechanics WHERE workspace_id=? AND project_id=? AND task_id=?", (*scope, task_id),
    ).fetchone()
    if row is None:
        raise ProjectError("mechanics_source_mismatch", "The task's saved GDD source is unavailable.")
    saved = connection.execute(
        "SELECT prior_task_id, basis FROM executor_mechanics_recheck WHERE workspace_id=? AND project_id=? AND task_id=?",
        (*scope, task_id),
    ).fetchone()
    review = ReviewInput(saved["prior_task_id"], json.loads(saved["basis"])) if saved is not None else None
    return MechanicSource(row["source_id"], row["revision"],
                          DesignInput(row["filename"], row["original"], row["encoding"], row["text"]), review)


def public(connection, scope, task_id):
    row = connection.execute(
        """SELECT source_id, revision, filename,
             (SELECT count(*) FROM executor_mechanics_discard AS decision
              WHERE decision.workspace_id=task.workspace_id AND decision.project_id=task.project_id
                AND decision.task_id=task.task_id) AS disposition_count,
             (SELECT link.child_task_id FROM mechanics_successor AS link
              WHERE link.workspace_id=task.workspace_id AND link.project_id=task.project_id
                AND link.parent_task_id=task.task_id) AS successor_task_id
           FROM executor_mechanics AS task WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, task_id),
    ).fetchone()
    return dict(row) if row is not None else None


def effective(connection, scope, projection, review=None, *, task_id=None):
    current = any(item["id"] == projection["source"]["source_id"]
                  for item in current_design_inputs(connection, scope[1], scope[0]))
    pinned = connection.execute(
        "SELECT rule_hash FROM executor_mechanics WHERE workspace_id=? AND project_id=? AND task_id=?",
        (*scope, task_id),
    ).fetchone()
    projection = {**projection, "rule_hash": pinned[0] if pinned else None}
    current = current and save_evidence.compatible_mechanics(projection["rule_hash"])
    if current and review is not None:
        try:
            observed = _review(connection, scope, review.task_id, projection["source"]["source_id"])
            current = observed.fingerprint == review.fingerprint and projection.get("review_progress", True)
        except ProjectError:
            current = False
    if not review:
        from . import evidence_report
        source = projection["source"]
        job = next((j for j in save_evidence.rows(connection, scope, source["source_id"])
                    if j["kind"] == "mechanics" and j["task_id"] and j["task_id"] == task_id), None)
        if job:
            projection = {**projection, "version_id": job["version_id"]}
            current = current and job["rule_hash"] == projection["rule_hash"]
            if current and job["parent_source"]:
                try:
                    projection["comparison"] = evidence_report.mechanics_change(
                        connection, scope, job, load(connection, scope, task_id))
                except (ValueError, KeyError, TypeError, ProjectError):
                    projection["comparison"] = {"parent_source": job["parent_source"], "unverified": True}
    return {**projection, "current_revision": current, "evidence_status": "current" if current else "historical"}


def publish_successor(connection, scope, task_id, projection, review):
    mechanics_lineage.publish(connection, scope, task_id, projection, review)


def _review(connection, scope, task_id, source_id):
    row = connection.execute(
        """SELECT result.payload FROM executor_parent_result AS result
           JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND task_id=? AND role=? AND status='completed'
             AND session_id IS NOT NULL ORDER BY result.sequence DESC LIMIT 1""",
        (*scope, task_id, MECHANICS_ROLE),
    ).fetchone()
    current = history(connection, scope, json.loads(row["payload"]), include_impact=True) if row is not None else None
    return ReviewInput.select(task_id, current, source_id)


def history_selection(body):
    fields = body.keys() & {"source_id", "source_revision"}
    if not fields:
        return None
    revision = body.get("source_revision")
    if fields != {"source_id", "source_revision"} or type(revision) is not int or not 0 <= revision < 2**63:
        raise ProjectError("mechanics_history_mismatch", "Supply the selected historical GDD source ID and revision.")
    source_id, _ = parse_selection(body["source_id"], "")
    return source_id, revision


def history(connection, scope, projection, selection=None, *, include_impact=False):
    discarded = mechanics_lineage.decisions(connection, scope, projection["result_id"])
    dispositions = [dict(row, origin="creator", status="discarded") for row in discarded]
    return mechanics_revisions.history(connection, scope, projection, dispositions, selection, include_impact=include_impact)


def discard(connection, scope, body):
    request = tuple(body[key] for key in ("task_id", "operation_id", "result_id", "fact_id", "source_id", "reason"))
    existing = connection.execute(
        """SELECT task_id, operation_id, result_id, fact_id, source_id, reason, created_utc
           FROM executor_mechanics_discard WHERE workspace_id=? AND project_id=? AND operation_id=?""",
        (*scope, body["operation_id"]),
    ).fetchone()
    if existing is not None:
        if tuple(existing)[:-1] != request:
            raise ProjectError("operation_conflict", "This operation ID already belongs to another discard.")
        return _receipt(scope, existing), False
    row = connection.execute(
        """SELECT payload FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?
           AND result_id=?""", (*scope, body["task_id"], body["result_id"]),
    ).fetchone()
    projection = json.loads(row["payload"]) if row is not None else {}
    if projection.get("source"):
        projection = history(connection, scope, projection)
    if (not projection.get("source") or body["source_id"] != projection["source"]["source_id"]
            or not projection["current_revision"]
            or not any(fact["id"] == body["fact_id"] and fact["evidence_status"] != "withdrawn"
                       for mechanism in projection["mechanisms"] for fact in mechanism["facts"])):
        raise ProjectError("mechanics_fact_mismatch", "Open the current mechanics result before discarding a fact.")
    if any(decision["fact_id"] == body["fact_id"] for decision in projection["dispositions"]):
        raise ProjectError("operation_conflict", "The creator already discarded this fact.")
    row = connection.execute(
        """INSERT INTO executor_mechanics_discard
           (workspace_id, project_id, task_id, operation_id, result_id, fact_id, source_id, reason, created_utc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           RETURNING task_id, operation_id, result_id, fact_id, source_id, reason, created_utc""",
        (*scope, *request, datetime.now(timezone.utc).isoformat()),
    ).fetchone()
    return _receipt(scope, row), True


def validate_discard(body):
    parse_selection(body["source_id"], "")
    try:
        parse_selection(body["result_id"], "")
        _key(body["fact_id"])
        _label(body["reason"], maximum=360)
    except (ProjectError, ValueError) as error:
        raise ProjectError("invalid_mechanics_discard", "Choose a fact and explain the discard in up to 360 characters.") from error


def _receipt(scope, row):
    return {"project_id": scope[1], "workspace_id": scope[0], **dict(row), "origin": "creator", "status": "discarded"}
