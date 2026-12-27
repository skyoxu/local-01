"""Thread identity, current verified documents and detached edition creation (ADR-0055)."""

from datetime import datetime
from uuid import uuid4

from . import artifact_catalog as catalog, artifact_revisions as revisions, navigation, project_chat
from .execution_intent import _check_request, _operation
from .paths import ProjectError


KINDS = ("brief", "gdd")


def _verified(items):
    # Catalog replay emits originals before their revisions. A manual row cannot promote a late root.
    eligible = set()
    for key, item in items.items():
        if item.get("origin_status") == "unverified" or item["native_name"] not in ("brief.md", "gdd.md"):
            continue
        parent = (item.get("parent") or {}).get("version_id")
        if item["publication"] == "current" or (item["publication"] == "manual"
                and (item.get("detached") is True or parent in eligible)):
            eligible.add(key)
    return eligible


def heads(items, thread, *, available=None):
    """Only verified, directly owned working files can become active. Preserve publication order on ties."""
    valid = _verified(items) if available is None else available
    result = {}
    for kind in KINDS:
        rows = [item for key, item in items.items() if key in valid and thread and item.get("thread_id") == thread
                and item["native_name"] == kind + ".md"]
        rows.sort(key=lambda item: (item["base_revision"], item["saved_utc"] or ""))
        ids = [row["version_id"] for row in reversed(rows)]
        result[kind] = ids[0] if ids else None
        result[kind + "_history"] = ids[1:11]
    return result


def versions(db, scope, items):
    valid = _verified(items)
    result = []
    for entry in navigation.read(db, scope)["threads"]:
        current = heads(items, entry["thread_id"], available=valid)
        brief, draft = current["brief"], current["gdd"]
        pending = bool(brief and draft and not _confirmed_pair(db, scope, items, items[draft], brief, None))
        result.append(dict(thread_id=entry["thread_id"], title=entry["title"] or "", sequence=entry["sequence"],
                           needs_brief_confirmation=pending, **current))
    return result


def guard(db, scope, items, parent, thread, restore_id):
    from .conversation_state import _validate_thread

    if thread:
        _validate_thread(db, scope, thread)
    if not thread or parent.get("thread_id") != thread:
        raise ProjectError("artifact_read_only", "Open the conversation that owns this document.")
    current = heads(items, thread)
    kind = parent["native_name"].removesuffix(".md")
    if kind not in KINDS or current[kind] != parent["version_id"]:
        raise ProjectError("artifact_changed", "Reopen the current document in its conversation.")
    if kind == "brief" and current["gdd"]:
        raise ProjectError("artifact_read_only", "The brief is locked after GDD creation.")
    if restore_id is not None and restore_id not in current[kind + "_history"]:
        raise ProjectError("artifact_changed", "Select one of the last ten saves of this document.")


def _initialize(db):
    project_chat._initialize(db)
    db.execute("""CREATE TABLE IF NOT EXISTS working_version (
        workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, thread_id TEXT NOT NULL,
        operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, title TEXT NOT NULL,
        PRIMARY KEY (workspace_id,project_id,thread_id), UNIQUE (workspace_id,project_id,operation_id))""")


def _source(db, scope, project, supplied):
    from .conversation_state import _validate_thread

    if not isinstance(supplied, dict) or supplied.keys() != {"thread_id", *KINDS}:
        raise ProjectError("invalid_request", "Select a complete working version.")
    thread = supplied["thread_id"]
    if not thread:
        raise ProjectError("unknown_chat_thread", "Select a saved conversation.")
    _validate_thread(db, scope, thread)
    items, _ = revisions.history(db, scope, project)
    current = heads(items, thread)
    if any(current[k] != supplied[k] for k in KINDS) or not any(current[k] for k in KINDS):
        raise ProjectError("artifact_changed", "Refresh this conversation before copying its documents.")
    if current["gdd"] and not current["brief"]:
        raise ProjectError("gdd_brief_required", "A GDD without a local brief is for reference only.")
    return current


def _confirmed_pair(db, scope, items, draft, brief_id, boundary):
    """A co-located Brief is not evidence of use. A fork also excludes later confirmations."""
    from .design_drafts import brief_lineage

    link = brief_lineage(db, scope, items, draft, version_id=brief_id, current_pair=True)
    if not link or link["version_id"] != brief_id:
        return False
    if boundary is None or not link.get("relation_id"):
        return True
    # brief_lineage has already checked the receipt against both originals.
    row = db.execute("""SELECT verified_utc FROM artifact_reuse WHERE workspace_id=? AND project_id=?
                        AND target_id=? AND source_id=?""", (*scope, draft["version_id"], brief_id)).fetchone()
    try:
        return bool(row and datetime.fromisoformat(row["verified_utc"]) < boundary)
    except (TypeError, ValueError):
        return False


def _copy(db, scope, project, thread, sources, *, boundary=None):
    brief = None
    unconfirmed = False
    for kind in KINDS:
        key = sources[kind]
        if key is None:
            continue
        items, _ = revisions.history(db, scope, project, key)
        parent = catalog.exact(items, key)
        if kind == "gdd" and brief and not _confirmed_pair(db, scope, items, parent, sources["brief"], boundary):
            brief = None
            unconfirmed = True
        body = dict(revisions._ref(parent), operation_id="copy-" + thread + "-" + kind,
                    markdown=parent["markdown"], thread_id=thread)
        copied = revisions.append_revision(db, scope, project, body, copying=True, local_brief=brief)["artifact"]
        if kind == "brief":
            brief = copied["version_id"]
    return unconfirmed


def create(store, body):
    _check_request(body, {"name", "project_id", "operation_id", "action", "source", "title"})
    operation, title, scope = _operation(body), body["title"], store.scope
    if not isinstance(title, str) or len(title) > 100 or not title.isprintable():
        raise ProjectError("invalid_request", "Choose a short printable title.")
    source = body["source"]
    fingerprint = revisions._digest([*scope, title, source])
    with store.index.project_transaction(store.name, scope[1], include_path=True) as (db, project, path):
        catalog.require_visible(store.index, path)
        _initialize(db)
        prior = db.execute("""SELECT * FROM working_version WHERE workspace_id=? AND project_id=?
                              AND operation_id=?""", (*scope, operation)).fetchone()
        if prior:
            if prior["fingerprint"] != fingerprint:
                raise ProjectError("operation_conflict", "This request belongs to another working version.")
            thread = prior["thread_id"]
            project_chat._read_thread(db, scope, thread)
        else:
            if revisions._previous(db, scope, operation):
                raise ProjectError("operation_conflict", "This operation already belongs to a revision.")
            selected = _source(db, scope, project, source) if source is not None else None
            thread = uuid4().hex
            db.execute("INSERT INTO project_chat_thread (workspace_id,project_id,thread_id) VALUES (?,?,?)",
                       (*scope, thread))
            db.execute("INSERT INTO working_version VALUES (?,?,?,?,?,?)",
                       (*scope, thread, operation, fingerprint, title.strip()))
            if selected:
                _copy(db, scope, project, thread, selected)
        return dict(workspace_id=scope[0], project_id=scope[1], thread_id=thread, operation_id=operation)


def fork(db, scope, project, parent, thread, anchor):
    """Use execution order for native receipts, exact save time for manual revisions."""
    from .project_chat_result import _completed

    items, rejected = revisions.history(db, scope, project)
    owned = [i for i in items.values() if i.get("thread_id") == parent and i["native_name"] in ("brief.md", "gdd.md")]
    if not owned and not rejected:
        return False
    valid, available = _verified(items), set()
    try:
        cursor = _completed(db, scope, anchor)
        stamp = db.execute("SELECT json_extract(task, '$.updated_utc') FROM executor_event WHERE cursor=?",
                           (cursor,)).fetchone()[0]
        boundary = datetime.fromisoformat(stamp)
    except (TypeError, ValueError, ProjectError):
        return True
    for item in owned:
        try:
            if item["publication"] == "manual":
                saved = datetime.fromisoformat(item["saved_utc"])
                if saved == boundary:
                    rejected += 1
                if saved >= boundary:
                    continue
            elif _completed(db, scope, item) > cursor:
                continue
            if item["version_id"] not in valid:
                rejected += 1
                continue
            available.add(item["version_id"])
        except (TypeError, ValueError, ProjectError):
            rejected += 1
    selected = heads(items, parent, available=available)
    if selected["gdd"] and not selected["brief"]:
        # Preserve the chat branch and warn that the archive could not seed an editable edition.
        return True
    unconfirmed = _copy(db, scope, project, thread, selected, boundary=boundary)
    return bool(unconfirmed or rejected or (owned and not any(selected[k] for k in KINDS)))


def revise_txt(index, name, project_id, submission):
    """Use the same immutable revision and replay contract as the summary editor (ADR-0055)."""
    from .gds_sources import _source_id
    scope = index.workspace_id, project_id
    with index.project_transaction(name, project_id, include_path=True) as (db, project, path):
        catalog.require_visible(index, path)
        items, _ = revisions.history(db, scope, project)
        parent = next((i for i in items.values() if i["native_name"] == "gdd.md" and i.get("thread_id")
                       and i["thread_id"] == submission.thread_id and _source_id(project_id, "generated", i["version_id"]) == submission.edit_source_id), None)
        if not parent or not submission.edit_source_id or submission.content.kind != "txt":
            raise ProjectError("gdd_edit_source_mismatch", "Select the current document in this conversation.")
        if submission.base_revision != project["revision"] and not revisions._previous(db, scope, submission.operation_id):
            raise ProjectError("invalid_revision", "Reopen the document before revising.")
        body = dict(revisions._ref(parent), operation_id=submission.operation_id, thread_id=submission.thread_id,
                    markdown=submission.content.text)
        receipt = revisions.append_revision(db, scope, project, body, public=True)
        return dict(status="revised", project_id=project_id, operation_id=submission.operation_id,
                    thread_id=submission.thread_id, version_id=receipt["artifact"]["version_id"])
