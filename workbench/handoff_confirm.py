"""Record an explicit creator H1 in one scoped project transaction (AD-1, AD-5, ADR-0032)."""

from contextlib import ExitStack
from datetime import datetime, timezone
import json
from uuid import uuid4

from . import handoff_frozen, handoff_prepare, handoff_snapshot
from .execution_intent import _operation, _revision
from .gds_sources import _present
from .handoff_actions import _person
from .handoff_passages import source_lineage
from .handoff_review import project_review
from .paths import ProjectError


COMMAND = "confirm-review"
ROUTE = "/api/projects/handoff/confirm"
RECEIPT_COMMAND = "confirmation-receipt"
RECEIPT_ROUTE = "/api/projects/handoff/confirmation-receipt"
_FIELDS = handoff_prepare.PROJECT_FIELDS | {"preparation_id", "review_id", "base_revision", "operation_id", "confirmed"}
_RECEIPTS = """CREATE TABLE IF NOT EXISTS handoff_confirmation_receipt (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, confirmation_id TEXT NOT NULL, receipt TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, confirmation_id)
)"""
_OPERATIONS = """CREATE TABLE IF NOT EXISTS handoff_confirmation_operation (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
    preparation_id TEXT NOT NULL, confirmation_id TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, operation_id)
)"""


def _saved_operation(connection, scope, operation):
    if not _present(connection, "handoff_confirmation_operation"):
        return None
    return connection.execute(
        """SELECT preparation_id, confirmation_id FROM handoff_confirmation_operation
           WHERE workspace_id=? AND project_id=? AND operation_id=?""", (*scope, operation),
    ).fetchone()


def _bind_operation(connection, scope, operation, preparation_id, confirmation_id):
    connection.execute(_OPERATIONS)
    connection.execute(
        """INSERT INTO handoff_confirmation_operation
           (workspace_id, project_id, operation_id, preparation_id, confirmation_id)
           VALUES (?, ?, ?, ?, ?)""", (*scope, operation, preparation_id, confirmation_id),
    )


def _verified_receipt(connection, scope, row, snapshot):
    review_id = row["review_id"]
    saved = None
    if _present(connection, "handoff_confirmation_receipt"):
        saved = connection.execute(
            """SELECT receipt FROM handoff_confirmation_receipt
               WHERE workspace_id=? AND project_id=? AND confirmation_id=?""", (*scope, row["confirmation_id"]),
        ).fetchone()
    expected = {"workspace_id": scope[0], "project_id": scope[1], "review_id": review_id, "snapshot_id": review_id,
                "status": "confirmed", "project_revision": snapshot["project_revision"], "source": snapshot["source"],
                **{field: row[field] for field in ("confirmation_id", "creator", "confirmed_utc")}}
    try:
        if saved is None or handoff_snapshot.parse_portfolio(row["portfolio"], scope, review_id) != snapshot:
            raise ValueError
        receipt = json.loads(saved["receipt"])
        if any(receipt.get(key) != value for key, value in expected.items()):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ProjectError("invalid_confirmation_snapshot", "The existing confirmation could not be verified.") from error
    return receipt


def _prior_receipt(connection, scope, review_id, snapshot):
    if not _present(connection, "handoff_confirmation"):
        return None
    row = connection.execute(
        """SELECT confirmation_id, review_id, creator, confirmed_utc, portfolio FROM handoff_confirmation
           WHERE workspace_id=? AND project_id=? AND review_id=?""", (*scope, review_id),
    ).fetchone()
    if row is None:
        return None
    receipt = _verified_receipt(connection, scope, row, snapshot)
    handoff_frozen.read(connection, scope, receipt["confirmation_id"], snapshot)
    return receipt


def frozen_confirmation(connection, scope, confirmation_id):
    row = None
    if _present(connection, "handoff_confirmation"):
        row = connection.execute(
            """SELECT confirmation_id, review_id, creator, confirmed_utc, portfolio FROM handoff_confirmation
               WHERE workspace_id=? AND project_id=? AND confirmation_id=?""", (*scope, confirmation_id),
        ).fetchone()
    if row is None:
        raise ProjectError("unknown_confirmation", "Use a recorded H1 confirmation from this project.")
    try:
        snapshot = handoff_snapshot.parse_portfolio(row["portfolio"], scope, row["review_id"])
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ProjectError("invalid_confirmation_snapshot", "The selected confirmation could not be verified.") from error
    receipt = _verified_receipt(connection, scope, row, snapshot)
    originals = handoff_frozen.read(connection, scope, confirmation_id, snapshot)
    return receipt, snapshot, originals


def read_receipt(index, body):
    if body.keys() != handoff_prepare.PROJECT_FIELDS | {"operation_id"}:
        raise ProjectError("invalid_request", "Send the selected project and the confirmation operation ID.")
    scope = handoff_prepare.project_scope(index, body)
    operation = _operation(body)
    with index.project_observation(body["name"], scope[1]) as (connection, *_):
        result = {"workspace_id": scope[0], "project_id": scope[1], "operation_id": operation}
        entry = _saved_operation(connection, scope, operation)
        if entry is None:
            return {**result, "status": "not_registered", "receipt": None}
        prepared = handoff_prepare.require(connection, scope, entry["preparation_id"])
        receipt = _prior_receipt(connection, scope, prepared["review_id"], prepared["portfolio"])
        if receipt is None or receipt["confirmation_id"] != entry["confirmation_id"]:
            raise ProjectError("invalid_confirmation_snapshot", "The saved operation has no matching confirmation.")
        return {**result, "status": "confirmed", "receipt": receipt}


def _review_changes(connection, scope, project, path, snapshot, report, unavailable):
    if "source" not in unavailable:
        return {"comparison_status": "current_selection",
                "changes": handoff_snapshot.portfolio_changes(snapshot, handoff_snapshot.review_portfolio(report))}

    # Only an accepted descendant can stand in as a material preview. It is never selected for confirmation.
    successors = [choice for choice in report["source_choices"] if choice["kind"] == "intake"
                  and choice["revision"] > snapshot["source"]["revision"]
                  and snapshot["source"]["id"] in source_lineage(connection, scope, choice)]
    if len(successors) != 1:
        return {"comparison_status": "source_selection_required", "changes": None}

    successor, = successors
    preview, _ = project_review(connection, scope, project, path, {
        "source_id": successor["id"], "source_revision": successor["revision"],
    })
    changes = handoff_snapshot.portfolio_changes(snapshot, handoff_snapshot.review_portfolio(preview))
    changes["sections"] = {key: value for key, value in changes["sections"].items()
                           if key in {"source", "project_revision"}}
    return {"comparison_status": "accepted_successor_preview", "preview_source": preview["source"], "changes": changes}


def _current_review(connection, scope, project, path, preparation, material_pins):
    snapshot = preparation["portfolio"]
    source = snapshot["source"]
    unavailable = {}
    ux_originals = []
    report, originals = project_review(
        connection, scope, project, path,
        {**snapshot["selection"], "source_id": source["id"], "source_revision": source["revision"]},
        unavailable=unavailable, observe_ux=ux_originals.extend, material_pins=material_pins,
    )
    current_baseline = report["comparison"]["baseline"]
    current_baseline_id = current_baseline["confirmation_id"] if current_baseline else None
    if report["review_id"] != preparation["review_id"] or current_baseline_id != preparation["baseline_confirmation_id"]:
        raise ProjectError("review_changed", "The review or its confirmation baseline changed. Review the current project again.",
                           details={
                               "status": "review_required", "preparation_id": preparation["preparation_id"],
                               "previous_review_id": preparation["review_id"], "current_review_id": report["review_id"],
                               "previous_confirmation_id": preparation["baseline_confirmation_id"],
                               "current_confirmation": current_baseline,
                               **_review_changes(connection, scope, project, path, snapshot, report, unavailable),
                               "unavailable": unavailable, "source_choices": report["source_choices"],
                               "evidence_choices": report["combination"]["choices"],
                           })
    if not report["combination"]["ready_for_review"]:
        raise ProjectError("review_ineligible", "Resolve the current review blockers before confirming H1.",
                           details={"blockers": report["combination"]["blockers"]})
    return originals, ux_originals


def request(index, body):
    mandatory = _FIELDS - {"confirmed"}
    if not mandatory <= body.keys() <= _FIELDS:
        raise ProjectError("invalid_request", "Send the exact prepared review and its confirmation fields.")
    if body.get("confirmed") is not True:
        raise ProjectError("confirmation_required", "The creator must explicitly confirm the prepared review.")
    scope = handoff_prepare.project_scope(index, body)
    preparation_id = handoff_prepare.identity(body["preparation_id"], "preparation ID")
    review_id = handoff_prepare.identity(body["review_id"], "review ID")
    operation, base_revision = _operation(body), _revision(body)
    # Bind material handles before entering SQLite so they remain open through commit or rollback.
    with (
        ExitStack() as material_pins,
        index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, path),
    ):
        earlier = _saved_operation(connection, scope, operation)
        if earlier is not None and earlier["preparation_id"] != preparation_id:
            raise ProjectError("operation_conflict", "This operation ID already belongs to another confirmation request.")
        prepared = handoff_prepare.require(connection, scope, preparation_id)
        snapshot = prepared["portfolio"]
        if prepared["review_id"] != review_id or snapshot["project_revision"] != base_revision:
            code = "operation_conflict" if earlier is not None else "review_mismatch"
            raise ProjectError(code, "Use the exact review identity and revision from the saved review.")
        receipt = _prior_receipt(connection, scope, review_id, snapshot)
        if earlier is not None:
            if receipt is None or earlier["confirmation_id"] != receipt["confirmation_id"]:
                raise ProjectError("invalid_confirmation_snapshot", "The saved operation has no matching confirmation.")
            return receipt
        if receipt is not None:
            _bind_operation(connection, scope, operation, preparation_id, receipt["confirmation_id"])
            return receipt

        originals, ux_originals = _current_review(connection, scope, project, path, prepared, material_pins)
        confirmation_id = uuid4().hex
        receipt = {
            "status": "confirmed", "workspace_id": scope[0], "project_id": scope[1], "project_name": path.name,
            "review_id": review_id, "project_revision": base_revision, "source": snapshot["source"],
            "preparation_id": preparation_id, "operation_id": operation, "confirmation_id": confirmation_id,
            "creator": _person(), "confirmed_utc": datetime.now(timezone.utc).isoformat(), "snapshot_id": review_id,
        }
        connection.execute(handoff_snapshot.CONFIRMATION_TABLE_SQL)
        connection.execute(
            """INSERT INTO handoff_confirmation (workspace_id, project_id, confirmation_id, review_id,
                                                  creator, confirmed_utc, portfolio)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (*scope, confirmation_id, review_id, receipt["creator"], receipt["confirmed_utc"],
             handoff_snapshot.canonical_portfolio(snapshot)),
        )
        handoff_frozen.save(connection, scope, confirmation_id, snapshot, originals, ux_originals)
        connection.execute(_RECEIPTS)
        connection.execute(
            """INSERT INTO handoff_confirmation_receipt (workspace_id, project_id, confirmation_id, receipt)
               VALUES (?, ?, ?, ?)""", (*scope, confirmation_id, handoff_snapshot.canonical_portfolio(receipt)),
        )
        _bind_operation(connection, scope, operation, preparation_id, confirmation_id)
        return receipt
