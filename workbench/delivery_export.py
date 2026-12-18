"""Explicit historical export and project-scoped generation receipts. AD-7/8/12, ADR-0032/35."""

from datetime import datetime, timezone
from hashlib import sha256
import json

from . import artifact_catalog, delivery_frozen, delivery_package, delivery_selection, gds_sources
from . import handoff_export, operation_access
from .delivery_owner import EXPORT, EXPORT_RECEIPT as RECEIPT
from .execution_intent import _check_request, _json, _operation
from .paths import ProjectError
from .save_evidence import digest


_SCOPE = {"name", "project_id", "operation_id"}
_TABLE = """CREATE TABLE IF NOT EXISTS delivery_export (
    sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    root_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, operation_id TEXT NOT NULL,
    payload TEXT NOT NULL, checksum TEXT NOT NULL, UNIQUE(workspace_id, project_id, operation_id))"""


def history(db, scope, operation=None):
    if not gds_sources._present(db, "delivery_export"):
        return
    condition, params = ("", ()) if operation is None else (" AND operation_id=?", (operation,))
    for root, key, op, payload, checksum in db.execute(
            "SELECT root_id,snapshot_id,operation_id,payload,checksum FROM delivery_export "
            "WHERE workspace_id=? AND project_id=?" + condition + " ORDER BY sequence DESC", (*scope, *params)):
        if checksum != digest([*scope, root, key, op, payload]):
            raise ProjectError("delivery_unverified", "The recorded export operation could not be verified.")
        yield json.loads(payload)


def attach(db, scope, view):
    owner = view["owner"]
    owner.update(exports=list(history(db, scope)), can_export=False)
    try:
        identity = operation_access.verified_owner()
    except ProjectError as error:
        if error.code not in ("owner_unverified", "observer_only"):
            raise
        owner.update(export_reason=error.code)
        return view
    current = owner.get("current")
    if not current:
        owner.update(export_reason="invalid_snapshot" if view.get("snapshot_id") else "select_signed")
    else:
        owner.update(can_export=True, signer_id=identity)
    return view


def _download(db, scope, body, operation):
    key = body["snapshot_id"]
    generation = body["generation"]
    if type(generation) is not int or generation < 0 or body["export"] is not True:
        raise ProjectError("invalid_request", "Explicitly export a selected signed snapshot.")
    selected = delivery_selection.active(db, scope)
    if selected["generation"] != generation:
        delivery_selection._changed()
    previous = next(history(db, scope, operation), None)
    if previous and (previous["snapshot_id"] != key or previous["generation"] != generation):
        raise ProjectError("operation_conflict", "That operation belongs to a different export.")
    try:
        snapshot, raw = delivery_frozen.read(db, scope, key)
        receipt = snapshot["receipt"]
        # Original operation IDs replay the exact bytes, including pre-v3 archives.
        version = previous.get("package_version", 2) if previous else delivery_package.VERSION
        payload = delivery_package.build(snapshot, raw, version=version)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, RecursionError) as error:
        raise ProjectError("invalid_confirmation_snapshot", "The frozen portfolio is malformed.") from error
    row = dict(status="generated", workspace_id=scope[0], project_id=scope[1], operation_id=operation,
               generation=generation, snapshot_id=key, root_id=receipt["root_id"], revision=receipt["revision"],
               confirmation_id=receipt["confirmation_id"], members_sha256=receipt["members_sha256"],
               sha256=sha256(payload).hexdigest(), size_bytes=len(payload))
    if previous:
        if not row.items() <= previous.items():
            raise ProjectError("delivery_unverified", "This package differs from the recorded export.")
    else:
        row["package_version"] = version
        row["generated_utc"] = datetime.now(timezone.utc).isoformat()
        fields = [*scope, row["root_id"], key, operation, _json(row)]
        db.execute(_TABLE)
        db.execute("""INSERT INTO delivery_export
            (workspace_id,project_id,root_id,snapshot_id,operation_id,payload,checksum) VALUES(?,?,?,?,?,?,?)""",
                   (*fields, digest(fields)))
    return handoff_export.Download(payload, scope, receipt["confirmation_id"])


def request(store, route, body):
    _check_request(body, _SCOPE if route == RECEIPT else _SCOPE | {"generation","snapshot_id","export"})
    operation = _operation(body)
    scope = store.scope
    if route == RECEIPT:
        operation_access.verified_owner()
        with store.index.project_observation(store.name, store.project_id) as (db, _, path, _):
            artifact_catalog.require_visible(store.index, path)
            return dict(workspace_id=scope[0], project_id=scope[1], operation_id=operation,
                        receipt=next(history(db, scope, operation), None))
    with operation_access.owner_commit(), store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, _, path):
        artifact_catalog.require_visible(store.index, path)
        return _download(db, scope, body, operation)
