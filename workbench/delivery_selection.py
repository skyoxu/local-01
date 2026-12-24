"""Serial, replay-safe delivery selection and observations (AD-6/7/8/11, ADR-0031/32/35/55)."""

import json

from . import edition_scope, artifact_catalog, artifact_lineage, delivery_match, delivery_tree, delivery_frozen
from . import artifact_mentions, gds_sources, operation_access, project_options, rule_checks, save_evidence
from .execution_intent import _check_request, _json, _operation
from .paths import ProjectError


READ = "/api/projects/delivery/tree"
CHANGE = "/api/projects/delivery/select"
ROUTES = {READ, CHANGE}
_FIELDS = {"name", "project_id"}
_ACTIONS = {"snapshot": {"snapshot_id"}, "root": {"version_id"}, "prepare": {"version_id"}, "directory": set(), "select": {"kind", "id"}, "clear": {"kind"}, "match": set()}
_TABLE = """CREATE TABLE IF NOT EXISTS delivery_selection (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, generation INTEGER NOT NULL,
    operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, root_id TEXT, pins TEXT NOT NULL, digest TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, generation), UNIQUE(workspace_id, project_id, operation_id))"""


def _digest(scope, generation, operation, fingerprint, root, pins):
    return save_evidence.digest([*scope, generation, operation, fingerprint, root, pins])


def _read(db, scope, *, target=None, operation=None):
    if not gds_sources._present(db, "delivery_selection"):
        return None
    condition, args = ("", ())
    if target is not None:
        condition, args = " AND root_id=?", (target,)
    elif operation is not None:
        condition, args = " AND operation_id=?", (operation,)
    row = db.execute("SELECT * FROM delivery_selection WHERE workspace_id=? AND project_id=?" +
                     condition + " ORDER BY generation DESC LIMIT 1", (*scope, *args)).fetchone()
    if row:
        if row["digest"] != _digest(scope, row["generation"], row["operation_id"], row["fingerprint"],
                                    row["root_id"], row["pins"]):
            raise ProjectError("delivery_unverified", "Recheck the recorded delivery selection.")
        return {**dict(row), "pins": json.loads(row["pins"])}


def chose_mechanics(db, scope, root, name, pin):
    """ADR-0046. Recognize a deliberate selection, including pre-upgrade receipts, until cleared."""
    if not pin or not gds_sources._present(db, "delivery_selection"):
        return False
    rows = db.execute("""SELECT * FROM delivery_selection WHERE workspace_id=? AND project_id=?
                         AND root_id=? ORDER BY generation DESC""", (*scope, root))
    for row in rows:
        op, generation = row["operation_id"], row["generation"]
        if row["digest"] != _digest(scope, generation, op, row["fingerprint"], root, row["pins"]):
            _changed()
        if json.loads(row["pins"]).get("mechanics") != pin:
            return False
        request = dict(name=name, project_id=scope[1], action="select", kind="mechanics",
                       operation_id=op, generation=generation-1, id=pin["id"])
        if row["fingerprint"] == save_evidence.digest(request):
            return True
    return False


def active(db, scope):
    """Never consult a sibling's selections, even when a blank edition has no root."""
    if not edition_scope.scoped():
        return _read(db, scope) or dict(generation=0, root_id=None, pins={})
    root = edition_scope.current(db, scope)["gdd"]
    row = _read(db, scope, target=root) if root else None
    return dict(generation=row["generation"] if row else 0, root_id=root, pins={})


def references(db, scope, project, items, state):
    """Recheck the selected graph without consulting a browser's proposed member list."""
    root = delivery_tree.roots(scope, items).get(state["root_id"])
    if not root:
        return {}
    ref = dict(source_id=artifact_mentions._design(scope, root), source_revision=root["base_revision"])
    docs, source = rule_checks.load_source(db, scope, ref)
    story = project_options.choices(db, project, scope)["choices"]["narrative"]
    files, *_ = delivery_match._materials(db, scope, items, root, source, docs, story, dict(state["pins"]), [], False)
    permitted = artifact_mentions.delivery(items, [artifact_lineage.reference(i) for i in files.values()])
    return {i["version_id"]: items[i["version_id"]] for i in permitted}


def current(db, scope, project, path, *, material_pins=None):
    """Recompute for every read or subsequent manual transition. No registration or model call."""
    state = active(db, scope)
    view, composition = delivery_match.evaluate(db, scope, project, path, state["root_id"], state["pins"],
                                                material_pins=material_pins, match=edition_scope.scoped(),
                                                first_prepare=edition_scope.scoped())
    if edition_scope.scoped():
        view.update(roots=[], thread_id=edition_scope.thread())
    view.update(generation=state["generation"], workspace_id=scope[0], project_id=scope[1])
    return view, composition


def require_current(db, scope, project, path, generation, combination_id, *, material_pins=None):
    result = current(db, scope, project, path, material_pins=material_pins)
    composition = delivery_match.require_eligible(result)
    view = result[0]
    if (type(generation) is not int or view["generation"] != generation
            or view["combination_id"] != combination_id):
        _changed()
    return composition


def _changed():
    raise ProjectError("delivery_changed", "Refresh this project's delivery tree and check the current selection.")


def observed(db, scope, project, path, worker=None):
    """Share reviewed evidence and receipts without granting draft or selection access."""
    from . import delivery_export, delivery_receipts
    selected = active(db, scope)
    if "snapshot_id" in selected["pins"]:
        view = delivery_frozen.view(db, scope, selected)
    else:
        view = delivery_receipts.project_view(db, scope, project, *current(db, scope, project, path), worker)
    result = dict(workspace_id=scope[0], project_id=scope[1], observing=True, eligible=view["eligible"],
                  preflight=dict(status=view["preflight"]["status"]),
                  gaps=[dict(location=g["location"], actual=g["actual"]) for g in view["gaps"]])
    if not worker:
        # Internal progress readers have no interactive session or delivery action.
        if view.get("snapshot_id"):
            result["signed"] = bool(view["owner"]["current"])
        return result
    owner = delivery_export.attach(db, scope, view)["owner"]
    shared = {k: owner[k] for k in ("history", "current", "can_confirm", "reason", "signer_id",
                                    "exports", "can_export", "export_reason") if k in owner}
    result.update(generation=view["generation"], owner=shared, signed=bool(owner["current"]))
    if view.get("snapshot_id"):
        result.update(snapshot_id=view["snapshot_id"])
    elif owner["can_confirm"]:
        result.update({k: view[k] for k in ("root", "root_id", "pins", "combination_id", "preflight")})
        shared.update({k: owner[k] for k in ("members", "changes", "since_preflight", "sections",
                                            "signature_comparison", "preflight_comparison", "decisions", "seen")})
    return result


def evidence(db, scope, project, path, worker, body):
    """AD-12. Recheck the session and current review before projecting a single selected text."""
    from . import artifact_revisions, delivery_receipts
    _check_request(body, _FIELDS | {"seen", "version_id", "sha256"})
    if worker and "snapshot_id" not in active(db, scope)["pins"]:
        view, composition = current(db, scope, project, path)
        view = delivery_receipts.project_view(db, scope, project, view, composition, worker)
        owner = view["owner"]
        if owner["can_confirm"] and not owner["current"] and owner["seen"] == body["seen"]:
            for member in owner["members"]:
                key = member["version_id"]
                if key != body["version_id"] or member["sha256"] != body["sha256"]:
                    continue
                if member["kind"] == "attachment":
                    docs = composition["report"]["documents"][1:]
                    text = next((d.get("text") for d in docs if d["document_id"] == key
                                 and d["sha256"] == member["sha256"]), None)
                else:
                    items, _ = artifact_revisions.history(db, scope, project, key)
                    text = artifact_catalog.exact(items, key)["markdown"]
                if isinstance(text, str) and text.strip():
                    return dict(workspace_id=scope[0], project_id=scope[1], seen=owner["seen"],
                                **member, markdown=text)
    raise ProjectError("artifact_unavailable", "Recheck the selected version and its current preflight.")


def _update(db, scope, project, path, state, body):
    action = body["action"]
    previous = None
    root, pins = state["root_id"], dict(state["pins"])
    if action == "snapshot":
        key = body["snapshot_id"]
        delivery_frozen.read(db, scope, key)
        return dict(root_id="snapshot:" + key, pins={"snapshot_id": key})
    if "snapshot_id" in pins and action != "directory":
        _changed()
    if action in ("root", "prepare"):
        root = body["version_id"]
        if state["root_id"] or not isinstance(root, str) or not root:
            _changed()
        if action == "prepare" and delivery_match.stage_map(db, scope, project, root).get(root, "missing") is not None:
            _changed()
        previous = _read(db, scope, target=root)
        pins = previous["pins"] if previous else {}
    elif not root:
        _changed()
    elif action == "directory":
        root, pins = None, {}
    elif action in ("select", "clear"):
        kind = body["kind"]
        if not isinstance(kind, str):
            _changed()
        if action == "clear":
            if kind not in pins:
                _changed()
            del pins[kind]
        else:
            view, _ = delivery_match.evaluate(db, scope, project, path, root, pins)
            option = next((o for o in view["options"].get(kind, []) if o["id"] == body["id"]), None)
            if not option:
                _changed()
            # A review is bound to exactly one extraction, including after an explicit change.
            if kind == "mechanics" and "pillars" in pins and pins["pillars"]["mechanics"] != option["id"]:
                del pins["pillars"]
            pins[kind] = option
    view, _ = delivery_match.evaluate(db, scope, project, path, root, pins, match=action in ("match", "prepare"),
                                      first_prepare=action == "prepare" and not previous,
                                      choosing=action == "select" and body["kind"] == "mechanics")
    if action in ("root", "prepare") and not view.get("root"):
        _changed()
    return view


def record(db, scope, state, operation, fingerprint, view):
    generation = state["generation"] + 1
    data = generation, operation, fingerprint, view["root_id"], _json(view["pins"])
    db.execute(_TABLE)
    db.execute("INSERT INTO delivery_selection VALUES (?,?,?,?,?,?,?,?)", (*scope, *data, _digest(scope, *data)))
    if active(db, scope)["generation"] != generation:
        _changed()
    return generation


def request(store, route, body):
    from . import delivery_receipts
    scope = store.scope

    def read():
        from . import delivery_export
        state = active(db, scope)
        if "snapshot_id" in body:
            key = body["snapshot_id"]
            if not isinstance(key, str):
                _changed()
            delivery_frozen.read(db, scope, key)
            state.update(root_id="snapshot:" + key, pins={"snapshot_id": key})
        if "snapshot_id" in state["pins"]:
            view = delivery_frozen.view(db, scope, state)
        else:
            view = delivery_receipts.project_view(db, scope, project, *current(db, scope, project, path), store.worker_id)
        if not view.get("root_id") and view.get("roots"):
            diagnostics = {}
            pending = delivery_match.stage_map(db, scope, project, diagnostics=diagnostics, path=path)
            for root in view["roots"]:
                if root["version_id"] in diagnostics:
                    root["prototype"] = diagnostics[root["version_id"]]
                root["pending_stage"] = pending.get(root["version_id"], "unverified")
        from . import delivery_repair
        delivery_repair.attach(db, scope, project, view, store.worker_id)
        return delivery_export.attach(db, scope, view)

    if route == READ:
        with store.index.project_observation(store.name, store.project_id) as (db, project, path, _):
            artifact_catalog.require_visible(store.index, path)
            if "seen" in body:
                return evidence(db, scope, project, path, store.worker_id, body)
            _check_request(body, _FIELDS, {"snapshot_id"})
            return read()
    operation_access.check_write()
    action = body.get("action")
    if not isinstance(action, str) or action not in _ACTIONS or type(body.get("generation")) is not int:
        raise ProjectError("invalid_request", "Choose a delivery action and its observed generation.")
    if edition_scope.scoped():
        _changed()
    _check_request(body, _FIELDS | {"action", "generation", "operation_id"} | _ACTIONS[action])
    operation, fingerprint = _operation(body), save_evidence.digest(body)
    with operation_access.commit(), store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        artifact_catalog.require_visible(store.index, path)
        previous = _read(db, scope, operation=operation)
        if previous:
            if previous["fingerprint"] != fingerprint:
                raise ProjectError("operation_conflict", "This ID belongs to another delivery selection.")
            view = read()
            return dict(view, operation_id=operation, applied_generation=previous["generation"])
        state = active(db, scope)
        if state["generation"] != body["generation"]:
            _changed()
        view = _update(db, scope, project, path, state, body)
        generation = record(db, scope, state, operation, fingerprint, view)
        return dict(read(), operation_id=operation, applied_generation=generation)
