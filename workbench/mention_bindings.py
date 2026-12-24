"""Bind a composer selection to exactly one registered operation (AD-6/8/9, ADR-0031/35)."""

import json
from hashlib import sha256

from . import artifact_catalog, artifact_mentions as choices, artifact_revisions, gds_sources
from .execution_intent import _json
from .paths import ProjectError


def _changed():
    raise ProjectError("artifact_changed", "The original reference or task changed. Reselect a permitted version.")


def inspect(db, project, scope, view, prior, history):
    def slots(drafts, version):
        return {(d["slot"], d["child"], d["checkpoint"]) for d in drafts if version in d["versions"]}

    versions = {v for d in view["drafts"] for v in d["versions"]}
    if not versions:
        return [], []
    from .delivery_selection import active
    from .delivery_frozen import references
    snapshot_id = active(db, scope)["pins"].get("snapshot_id")
    reports = {}
    items, _ = history(db, scope, project, reports=reports)
    if snapshot_id:
        try:
            items.update(references(db, scope, snapshot_id))
        except ProjectError:
            return [], ["artifact_unavailable"]
    items.update(choices.public_links(scope, reports))
    refs, issues = [], []
    for version in sorted(versions):
        if version not in items and (prior is None or slots(view["drafts"], version) <= slots(prior.get("drafts", []), version)):
            issues.append("artifact_unavailable")
            continue
        refs.append(choices.metadata(artifact_catalog.exact(items, version)))
    return refs, issues


def _get(db, scope, operation):
    if not gds_sources._present(db, "composer_reference"):
        return None
    row = db.execute("SELECT binding, digest FROM composer_reference WHERE workspace_id=? AND project_id=? AND operation_id=?",
                     (*scope, operation)).fetchone()
    if not row:
        return None
    if row["digest"] != sha256(_json([*scope, operation, row["binding"]]).encode()).hexdigest():
        _changed()
    return json.loads(row["binding"])


def receipt(db, scope, operation, *, history=False):
    try:
        saved = _get(db, scope, operation)
    except ProjectError as error:
        # A damaged read receipt can never stand in for a verified operation guard.
        if not history or error.code != "artifact_changed":
            raise
        return {"mention_error": error.code}
    return {"mentions": saved["guard"]["mentions"]} if saved else {}


def matches(db, scope, operation, guard):
    saved = _get(db, scope, operation)
    if not saved:
        return not isinstance(guard, dict) or "mentions" not in guard
    return saved["guard"] == guard


def _read(db, scope, project, use, selected, *, child=None):
    available = choices.options_for(db, scope, project, use, child=child)
    result = []
    for pin in selected:
        item = available.get(pin["version_id"])
        if not item or item["sha256"] != pin["sha256"]:
            _changed()
        if item["publication"] == "citation":
            result.append({"public_url": item["filename"]})
            continue
        if item["publication"] == "snapshot":
            result.append({**pin, "filename": item["filename"], "native_name": item["native_name"],
                           "text": item["markdown"]})
            continue
        version = item["version_id"]
        items, _ = artifact_revisions.history(db, scope, project, version)
        original = artifact_catalog.exact(items, version)
        text = original["markdown"]
        if (not text.strip() or original["sha256"] != pin["sha256"]
                or sha256(text.encode()).hexdigest() != original.get("text_sha256", original["sha256"])):
            _changed()
        result.append({**pin, "filename": item["filename"], "native_name": item["native_name"], "text": text})
    return result


def bind(db, scope, guard, draft, operation, slot, text, *, task=None, selection=None):
    versions = (draft or {}).get("versions", [])
    if "mentions" not in guard:
        if versions:
            _changed()
        return
    from .edition_scope import references
    with references(db, scope, guard):
        _bind(db, scope, guard, operation, slot, text, task, selection, versions)


def _bind(db, scope, guard, operation, slot, text, task, selection, versions):
    choices.check_generation(db, scope, guard)
    selected = guard["mentions"]
    if (not operation or not isinstance(selected, list) or not selected
            or any(not isinstance(i, dict) or set(i) != {"version_id", "sha256"} for i in selected)
            or [i["version_id"] for i in selected] != versions):
        _changed()
    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    use = choices.purpose(db, scope, project, slot, text, selection or {}, task, guard.get("checkpoint"), sending=True,
                          thread=guard.get("thread_id"))
    if use[0] not in (choices.RESEARCH, choices.PUBLIC_CHECK):
        from .delivery_selection import active
        state = active(db, scope)
        if state["root_id"]:
            use = (*use, state["root_id"], state["generation"])
    _read(db, scope, project, use, selected, child=guard.get("child"))
    _store(db, scope, operation, {"guard": guard, "use": use})


def _store(db, scope, operation, selected):
    binding = _json(selected)
    digest = sha256(_json([*scope, operation, binding]).encode()).hexdigest()
    db.execute("""CREATE TABLE IF NOT EXISTS composer_reference (
               workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
               binding TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(workspace_id,project_id,operation_id))""")
    if _get(db, scope, operation):
        raise ProjectError("operation_conflict", "The original selection already belongs to another operation.")
    db.execute("INSERT INTO composer_reference VALUES (?,?,?,?,?)", (*scope, operation, binding, digest))


def retry_answer(db, scope, task, workflow, operation):
    # A new attempt can only reuse the pending answer, never the operator's newer discussion draft.
    prior = _get(db, scope, task["operation_id"])
    if prior:
        project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
        content(db, scope, project, task["operation_id"], workflow=workflow)
        _store(db, scope, operation, prior)


def content(db, scope, project, operation, *, workflow=None):
    saved = _get(db, scope, operation)
    if not saved:
        return []
    if workflow and saved["use"][0] != workflow:
        _changed()
    from .edition_scope import references
    with references(db, scope, saved["guard"]):
        return _read(db, scope, project, saved["use"], saved["guard"]["mentions"],
                     child=saved["guard"].get("child"))


def checked(db, scope, project, turn):
    from .chat_inputs import CHANGED
    try:
        return content(db, scope, project, turn["operation_id"])
    except ProjectError as error:
        raise ProjectError(CHANGED, "Review the original selected references.") from error


def validate_checkpoint(db, scope, project, task):
    if gds_sources._present(db, "executor_gds"):
        row = choices.gds_execution_state.read(db, scope, task["task_id"])
        if row:
            content(db, scope, project, task["operation_id"], workflow=row["workflow_id"])
