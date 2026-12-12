"""Keep a durable reference to an observed handoff review (AD-1, AD-5, ADR-0032)."""

from datetime import datetime, timezone
from hashlib import sha256
import re

from . import handoff_evidence, handoff_snapshot
from .execution_intent import _revision
from .gds_sources import _present
from .handoff_review import project_review
from .paths import ProjectError


PREPARE_COMMAND = "prepare-review"
PREPARE_ROUTE = "/api/projects/handoff/prepare"
PREPARED_COMMAND = "prepared-review"
PREPARED_ROUTE = "/api/projects/handoff/prepared"
PROJECT_FIELDS = {"name", "project_id"}
_REFERENCE_FIELDS = PROJECT_FIELDS | {"preparation_id"}
_PREPARE_FIELDS = PROJECT_FIELDS | {"source_id", "source_revision", "review_id", "base_revision"}
_ID = re.compile(r"[a-f0-9]{64}")
_BASELINE_ID = re.compile(r"[A-Za-z0-9._-]{1,128}")
_TABLE = """CREATE TABLE IF NOT EXISTS handoff_preparation (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    preparation_id TEXT NOT NULL, review_id TEXT NOT NULL, baseline_confirmation_id TEXT,
    prepared_utc TEXT NOT NULL, portfolio TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, preparation_id)
)"""


def identity(value, field):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ProjectError("invalid_review_reference", f"Use the exact {field} from the handoff review.")
    return value


def project_scope(index, body):
    if any(not isinstance(body.get(field), str) or not body[field].strip() for field in PROJECT_FIELDS):
        raise ProjectError("invalid_request", "Send the selected initialized project name and ID.")
    return index.workspace_id, body["project_id"]


def _reference(scope, review_id, baseline_id):
    return sha256(handoff_snapshot.canonical_portfolio((*scope, review_id, baseline_id)).encode("utf-8")).hexdigest()


def load(connection, scope, preparation_id):
    row = None
    if _present(connection, "handoff_preparation"):
        row = connection.execute(
            """SELECT preparation_id, review_id, baseline_confirmation_id, prepared_utc, portfolio
               FROM handoff_preparation WHERE workspace_id=? AND project_id=? AND preparation_id=?""",
            (*scope, preparation_id),
        ).fetchone()
    if row is None:
        return None
    try:
        snapshot = handoff_snapshot.parse_portfolio(row["portfolio"], scope, row["review_id"])
        if (_reference(scope, row["review_id"], row["baseline_confirmation_id"]) != preparation_id
                or snapshot["source"] is None):
            raise ValueError("The saved portfolio does not match its preparation.")
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ProjectError("invalid_prepared_review", "The saved review reference could not be verified.") from error
    return {**dict(row), "portfolio": snapshot}


def require(connection, scope, preparation_id):
    saved = load(connection, scope, preparation_id)
    if saved is None:
        raise ProjectError("unknown_prepared_review", "Use a prepared review reference from this project.")
    return saved


def _receipt(scope, name, prepared):
    snapshot = prepared["portfolio"]
    return {"status": "prepared", "workspace_id": scope[0], "project_id": scope[1], "project_name": name,
            "preparation_id": prepared["preparation_id"], "review_id": prepared["review_id"],
            "baseline_confirmation_id": prepared["baseline_confirmation_id"], "prepared_utc": prepared["prepared_utc"],
            "project_revision": snapshot["project_revision"], "source_id": snapshot["source"]["id"],
            "source_revision": snapshot["source"]["revision"], "portfolio": snapshot}


def read(index, body):
    if body.keys() != _REFERENCE_FIELDS:
        raise ProjectError("invalid_request", "Send the selected project and its prepared review reference.")
    scope = project_scope(index, body)
    preparation_id = identity(body["preparation_id"], "preparation ID")
    with index.project_observation(body["name"], scope[1]) as (connection, _, path, _):
        return _receipt(scope, path.name, require(connection, scope, preparation_id))


def prepare(index, body):
    if not _PREPARE_FIELDS <= body.keys() <= _PREPARE_FIELDS | handoff_evidence.SELECTION_FIELDS | {"baseline_confirmation_id"}:
        raise ProjectError("invalid_request", "Send the project, selected source and exact observed review.")
    scope = project_scope(index, body)
    review_id = identity(body["review_id"], "review ID")
    base_revision = _revision(body)
    baseline_id = body.get("baseline_confirmation_id")
    if baseline_id is not None and (not isinstance(baseline_id, str) or not _BASELINE_ID.fullmatch(baseline_id)):
        raise ProjectError("invalid_review_reference", "Use the baseline confirmation ID from the handoff review.")
    fields = (body["source_id"], body["source_revision"])
    selection = handoff_evidence.selection_fields(body)
    selection["mechanic_ids"] = sorted(selection["mechanic_ids"])
    identity(fields[0], "source ID")
    if type(fields[1]) is not int or not 0 <= fields[1] < 2**63:
        raise ProjectError("invalid_revision", "Use the source revision shown by review.")
    preparation_id = _reference(scope, review_id, baseline_id)
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, path):
        existing = load(connection, scope, preparation_id)
        if existing is not None:
            snapshot = existing["portfolio"]
            if (snapshot["project_revision"] != base_revision or snapshot["selection"] != selection
                    or (snapshot["source"]["id"], snapshot["source"]["revision"]) != fields):
                raise ProjectError("review_changed", "The source, revision or selection does not match the prepared review.")
            return _receipt(scope, path.name, existing)

        report, _ = project_review(connection, scope, project, path, body)
        baseline = report["comparison"]["baseline"]
        if (project["revision"] != base_revision or report["review_id"] != review_id
                or (baseline["confirmation_id"] if baseline else None) != baseline_id):
            raise ProjectError("review_changed", "The observed review changed. Open the current review before preparing it.")
        if not report["combination"]["ready_for_review"]:
            raise ProjectError("review_ineligible", "Resolve the remaining review blockers before preparing H1.")
        snapshot = handoff_snapshot.review_portfolio(report)
        prepared = {"preparation_id": preparation_id, "review_id": review_id, "baseline_confirmation_id": baseline_id,
                    "prepared_utc": datetime.now(timezone.utc).isoformat(), "portfolio": snapshot}
        connection.execute(_TABLE)
        connection.execute(
            """INSERT INTO handoff_preparation
               (workspace_id, project_id, preparation_id, review_id, baseline_confirmation_id, prepared_utc, portfolio)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (*scope, preparation_id, review_id, baseline_id, prepared["prepared_utc"],
             handoff_snapshot.canonical_portfolio(snapshot)),
        )
        return _receipt(scope, path.name, prepared)
