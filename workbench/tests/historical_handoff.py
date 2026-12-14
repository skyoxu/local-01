"""Historical writer for TEMPORARY fixture databases only. Production routes only replay."""

from contextlib import ExitStack
from datetime import datetime, timezone
from uuid import uuid4

from workbench import handoff_confirm, handoff_prepare, handoff_frozen, handoff_snapshot, operation_access
from workbench.handoff_review import project_review
from workbench.paths import ProjectError


_TABLE = """CREATE TABLE IF NOT EXISTS handoff_preparation (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    preparation_id TEXT NOT NULL, review_id TEXT NOT NULL, baseline_confirmation_id TEXT,
    prepared_utc TEXT NOT NULL, portfolio TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, preparation_id)
)"""


_RECEIPTS = """CREATE TABLE IF NOT EXISTS handoff_confirmation_receipt (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, confirmation_id TEXT NOT NULL, receipt TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, confirmation_id)
)"""
_OPERATIONS = """CREATE TABLE IF NOT EXISTS handoff_confirmation_operation (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
    preparation_id TEXT NOT NULL, confirmation_id TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, operation_id)
)"""


def _bind_operation(connection, scope, operation, preparation_id, confirmation_id):
    connection.execute(_OPERATIONS)
    connection.execute(
        """INSERT INTO handoff_confirmation_operation
           (workspace_id, project_id, operation_id, preparation_id, confirmation_id)
           VALUES (?, ?, ?, ?, ?)""", (*scope, operation, preparation_id, confirmation_id),
    )


def historical(writer, replay, workspace_id):
    def fixture(index, body):
        try:
            return replay(index, body)
        except ProjectError as error:
            if error.code != "delivery_preflight_required" or index.workspace_id != workspace_id:
                raise
        return writer(index, body)
    return fixture


def preparation(index, body):
    scope = handoff_prepare.project_scope(index, body)
    review_id, base_revision = body["review_id"], body["base_revision"]
    baseline_id = body.get("baseline_confirmation_id")
    preparation_id = handoff_prepare._reference(scope, review_id, baseline_id)
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, path):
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
        return handoff_prepare._receipt(scope, path.name, prepared)


def confirmation(index, body):
    creator = operation_access.verified_owner()
    scope = handoff_prepare.project_scope(index, body)
    preparation_id, operation, review_id = body["preparation_id"], body["operation_id"], body["review_id"]
    with (
        ExitStack() as material_pins,
        index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, path),
    ):
        prepared = handoff_prepare.require(connection, scope, preparation_id)
        snapshot = prepared["portfolio"]
        receipt = handoff_confirm._prior_receipt(connection, scope, review_id, snapshot)
        if receipt is not None:
            _bind_operation(connection, scope, operation, preparation_id, receipt["confirmation_id"])
            return receipt
        originals, ux_originals = handoff_confirm._current_review(connection, scope, project, path, prepared, material_pins)
        confirmation_id = uuid4().hex
        receipt = {
            "status": "confirmed", "workspace_id": scope[0], "project_id": scope[1], "project_name": path.name,
            "review_id": review_id, "project_revision": body["base_revision"], "source": snapshot["source"],
            "preparation_id": preparation_id, "operation_id": operation, "confirmation_id": confirmation_id,
            "creator": creator, "confirmed_utc": datetime.now(timezone.utc).isoformat(), "snapshot_id": review_id,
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
