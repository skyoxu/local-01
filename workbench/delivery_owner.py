"""Confirm only the explicitly viewed, current preflight. AD-7/11/12, ADR-0032/35."""

from contextlib import ExitStack

from . import artifact_catalog, delivery_frozen as frozen, delivery_receipts, delivery_selection, operation_access
from .execution_intent import _check_request, _operation
from .paths import ProjectError
from .save_evidence import digest


CONFIRM = "/api/projects/delivery/confirm"
RECEIPT = "/api/projects/delivery/receipt"
EXPORT = "/api/projects/delivery/export"
EXPORT_RECEIPT = "/api/projects/delivery/export-receipt"
ROUTES = {CONFIRM, RECEIPT, EXPORT, EXPORT_RECEIPT}
_SCOPE = {"name", "project_id"}


def sections(binding):
    return dict(root=binding["root"], source=digest(binding["source"]), members=digest(binding["members"]),
                choices=digest(binding["pins"]), narrative=digest(binding["narrative"]),
                decisions=digest(binding["decisions"]),
                evidence=digest([binding["layers"], binding["receipt"], binding["contracts"]]))


def versions(view):
    """Retain display endpoints with the preflight. Never reconstruct an old version from current files."""
    return dict(members=sorted(f'{m["filename"]} · {m["version_id"]}' for m in view["members"]),
                choices=sorted(f'{kind} · {pin["id"]}' for kind, pin in view["pins"].items()),
                source=[f'{view["source"]["id"]} · r{view["source"]["revision"]}'],
                narrative=[view["narrative"]["choice"]])


def _compare(old, current, before, after):
    differences = []
    for key, value in old.items():
        if key not in current or value == current[key]:
            continue
        change = dict(section=key, before=value, after=current[key])
        if key in before and key in after:
            change.update(removed=sorted(set(before[key]) - set(after[key])),
                          added=sorted(set(after[key]) - set(before[key])))
        differences.append(change)
    return dict(differences=differences, unknown=sorted(old.keys() - current.keys()))


def _seen(owner, view):
    return digest([owner, operation_access.owner_session(), view["workspace_id"], view["project_id"],
                   view["generation"], view["combination_id"], view["preflight"]["review_id"]])


def attach(db, scope, view, composition):
    """Use the original preflight and last signature as separate comparison baselines."""
    records = list(frozen.history(db, scope))
    roots = None
    if "thread_id" in view:
        from . import artifact_revisions
        project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
        items, _ = artifact_revisions.history(db, scope, project)
        roots = {key for key, item in items.items() if view["thread_id"] and item.get("thread_id") == view["thread_id"]
                 and item["native_name"] == "gdd.md" and item.get("origin_status") != "unverified"}
    prior = next((item["evidence"]["binding"] for item in records if "evidence" in item
                  and (roots is None or item["evidence"]["binding"]["root"] in roots)), None)
    attempts = delivery_receipts._records(db, scope)
    reviewed = next((row for row in reversed(attempts) if "sections" in row
                     and (roots is None or row["sections"].get("root") in roots)), {})
    binding = composition["binding"] if composition else None
    current = sections(binding) if binding else {}
    if not binding and view.get("root_id"):
        current.update(root=view["root_id"], choices=digest(view["pins"]))
        for key in ("source", "narrative"):
            if view.get(key) is not None:
                current[key] = digest(view[key])
        # The partial graph may omit inaccessible members, decisions or checks.
        if "blocked_decisions" in view:
            current["decisions"] = digest(view["blocked_decisions"])
    endpoints = versions(view) if view.get("source") and view.get("narrative") else {}
    signed_diff = _compare(sections(prior) if prior else {}, current, versions(prior) if prior else {}, endpoints)
    review_diff = _compare(reviewed.get("sections", {}), current, reviewed.get("versions", {}), endpoints)
    signed = next((item["receipt"] for item in records if "evidence" in item
                   and item["receipt"]["combination_id"] == view.get("combination_id")), None)
    state = dict(history=[item["receipt"] for item in records], current=signed,
                 changes=[d["section"] for d in signed_diff["differences"]],
                 since_preflight=[d["section"] for d in review_diff["differences"]],
                 signature_comparison=signed_diff, preflight_comparison=review_diff,
                 sections=current, decisions=binding["decisions"] if binding else view.pop("blocked_decisions", []),
                 can_confirm=False)
    if composition:
        state["members"] = [dict(kind="provenance" if member.get("provenance") else "artifact",
                                 **{k: member[k] for k in ("version_id", "filename", "sha256")})
                            for member in binding["members"]]
        state["members"].extend(dict(kind="attachment", version_id=doc["document_id"], filename=doc["name"],
                                     sha256=doc["sha256"]) for doc in composition["report"]["documents"][1:])
    view["owner"] = state
    try:
        owner = operation_access.verified_owner()
    except ProjectError as error:
        if error.code not in ("owner_unverified", "observer_only"):
            raise
        state.update(reason=error.code)
        return view
    state.update(signer_id=owner)
    if view["preflight"]["status"] != "passed":
        state.update(reason="delivery_preflight_required")
    else:
        state.update(can_confirm=True, seen=_seen(owner, view))
    return view


def _require(db, store, project, path, pins, body, owner):
    scope = store.scope
    view, composition = delivery_selection.current(db, scope, project, path, material_pins=pins)
    delivery_receipts.project_view(db, scope, project, view, composition, store.worker_id)
    state = view["preflight"]
    if (type(body["generation"]) is not int or body["generation"] != view["generation"]
            or body["combination_id"] != view.get("combination_id")):
        raise ProjectError("delivery_changed", "Check the changed delivery selection and review again.",
                           details=dict(changes=view["owner"]["since_preflight"], gaps=view["gaps"],
                                        comparison=view["owner"]["preflight_comparison"]))
    if state["status"] != "passed":
        raise ProjectError("delivery_preflight_required", "This exact selection needs a passing preflight.",
                           details=dict(status=state["status"], reason=state.get("reason", state["status"])))
    if body["review_id"] != state["review_id"] or body["seen"] != _seen(owner, view):
        raise ProjectError("review_changed", "Reopen the reviewed version and check its evidence first.")
    return composition, state


def request(store, route, body):
    if route in (EXPORT, EXPORT_RECEIPT):
        from . import delivery_export
        return delivery_export.request(store, route, body)
    scope = store.scope
    if route == RECEIPT:
        _check_request(body, _SCOPE | {"operation_id"})
        operation_access.verified_owner()
        with store.index.project_observation(store.name, store.project_id) as (db, _, path, _):
            artifact_catalog.require_visible(store.index, path)
            receipt = frozen.by_operation(db, scope, _operation(body))
            return dict(workspace_id=scope[0], project_id=scope[1], operation_id=body["operation_id"],
                        status="confirmed" if receipt else "not_registered", receipt=receipt)
    with operation_access.owner_commit() as owner, ExitStack() as pins, store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        artifact_catalog.require_visible(store.index, path)
        _check_request(body, _SCOPE | {"operation_id", "generation", "combination_id", "review_id", "seen"},
                       {"confirmed"})
        if body.get("confirmed") is not True:
            raise ProjectError("confirmation_required", "Explicitly confirm the reviewed delivery in your session.")
        # The viewed session is renewed on each interactive invocation. Only a verified
        # re-presentation of the same project, review and selection may share its operation.
        stamp = digest([owner, operation_access.owner_session(), *scope, body["generation"],
                        body["combination_id"], body["review_id"]])
        operation = _operation(body)
        fingerprint = digest(dict(body, seen=body["seen"] == stamp))
        prior = frozen.by_operation(db, scope, operation, fingerprint)
        if prior:
            if prior["creator"] != owner:
                raise ProjectError("operation_conflict", "This confirmation operation already belongs to another session.")
            return prior
        composition, clearance = _require(db, store, project, path, pins, body, owner)
        receipt = frozen.existing(db, scope, body["combination_id"])
        if receipt is None:
            snapshot, raw = frozen.prepare(db, scope, project, composition, clearance, body["generation"],
                                           owner, body["seen"], operation)
            from . import delivery_package
            delivery_package.validate(snapshot, raw)
            receipt = frozen.save(db, scope, snapshot, raw)
        elif receipt["creator"] != owner:
            raise ProjectError("review_changed", "Already signed by another participant. Refresh the receipt.")
        frozen.link(db, scope, operation, receipt, fingerprint)
        return receipt
