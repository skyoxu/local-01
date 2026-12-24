"""Append named manual drafts and their publication events in one project transaction (AD-6, ADR-0031, ADR-0035)."""

from datetime import datetime, timezone
import json
from hashlib import sha256

from . import artifact_catalog as catalog, artifact_lineage, artifact_names, gdd_editions
from .execution_intent import _check_request, _json, _operation
from .gds_research import check_report_citations
from .gds_sources import _present
from .paths import ProjectError, validate_name


ROUTE = "/api/projects/artifacts/revise"
MAX_MARKDOWN = 64 * 1024
MAX_BODY = MAX_MARKDOWN * 6 + 4096  # UTF-8 JSON may escape individual characters.
_TARGET = {"filename", "version_id", "sha256"}


def _initialize(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS artifact_revision (
           sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, version_id TEXT NOT NULL,
           parent_id TEXT NOT NULL, saved_utc TEXT NOT NULL, requested_name TEXT,
           sha256 TEXT NOT NULL, markdown TEXT NOT NULL,
           UNIQUE (workspace_id, project_id, operation_id), UNIQUE (workspace_id, project_id, version_id))"""
    )
    if not any(row[1] == "save_revision" for row in db.execute("PRAGMA table_info(artifact_revision)")):
        db.execute("ALTER TABLE artifact_revision ADD COLUMN save_revision INTEGER")
    if not any(row[1] == "working_thread" for row in db.execute("PRAGMA table_info(artifact_revision)")):
        db.execute("ALTER TABLE artifact_revision ADD COLUMN working_thread TEXT")
    if not any(row[1] == "copy_binding" for row in db.execute("PRAGMA table_info(artifact_revision)")):
        db.execute("ALTER TABLE artifact_revision ADD COLUMN copy_binding TEXT")
    if not any(row[1] == "restore_id" for row in db.execute("PRAGMA table_info(artifact_revision)")):
        db.execute("ALTER TABLE artifact_revision ADD COLUMN restore_id TEXT")
    db.execute(
        """CREATE TABLE IF NOT EXISTS artifact_publication (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           version_id TEXT NOT NULL, digest TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, operation_id))"""
    )


def _digest(value):
    return sha256(_json(value).encode("utf-8")).hexdigest()


def _text_digest(text):
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise ProjectError("invalid_artifact_text", "Enter the revised document.")
    try:
        original = text.encode("utf-8")
    except UnicodeError as error:
        raise ProjectError("invalid_artifact_text", "Use valid UTF-8 text.") from error
    if len(original) > MAX_MARKDOWN:
        raise ProjectError("input_too_large", "A revision must fit in 64 KiB.")
    return sha256(original).hexdigest()


def _ref(item):
    return {key: item[key] for key in _TARGET}


def _fingerprint(scope, parent, name, digest, working=None, restore_id=None):
    parts = ["revision", *scope, _ref(parent), name, digest]
    if restore_id is not None:
        parts.extend(["restore", restore_id])
    return _digest(parts if working is None else [*parts, "working-gdd", working])


def _working(row):
    return row["working_thread"] if "working_thread" in row.keys() else None


def _copy_root(scope, row, items):
    # ADR-0055. Detached bytes are independently replayable even when a source later disappears.
    native, brief = json.loads(row["copy_binding"])
    thread = _working(row)
    if not thread or native not in ("brief.md", "gdd.md") or row["parent_id"]:
        raise ValueError("Invalid copy owner.")
    if brief is not None:
        linked = catalog.exact(items, brief)
        if (native != "gdd.md" or linked["native_name"] != "brief.md" or linked["thread_id"] != thread
                or not linked.get("detached")):
            raise ValueError("Invalid local copy binding.")
    fingerprint = _digest(["copy", *scope, thread, native, brief, _text_digest(row["markdown"])])
    draft = {k: row[k] for k in ("operation_id", "version_id", "saved_utc", "sha256")}
    draft.update(artifact_id=_digest(["edition", row["version_id"]]), native_name=native,
                 workflow_id="gds-gdd" if native == "gdd.md" else "gds-create-game-brief",
                 filename=catalog.timestamped(native, row["saved_utc"]).removesuffix(".md") + "-" + thread[:8] + ".md",
                 thread_id=thread, task_id=None, executor=None, result_id=None, source_id=None, parent=None,
                 base_revision=row["save_revision"], publication="manual", status="draft", detached=True,
                 copy_brief=brief)
    if draft["sha256"] != _text_digest(row["markdown"]):
        raise ValueError("Invalid copy digest.")
    return fingerprint, draft


def _metadata(parent, row):
    # ADR-0031. Reconstruct old receipt digests without assigning the current head to historical drafts.
    saved = row["save_revision"] if "save_revision" in row.keys() else None
    thread = _working(row)
    filename = row["requested_name"] or catalog.timestamped(parent["native_name"], row["saved_utc"])
    if thread is not None:
        if not parent["thread_id"] or thread == parent["thread_id"]:
            filename = parent["filename"]
        else:
            filename = filename.removesuffix(".md") + "-" + thread[:8] + ".md"
    return {
        **{field: parent[field] for field in ("artifact_id", "native_name", "task_id", "workflow_id",
                                             "executor", "source_id")},
        "base_revision": parent["base_revision"] if saved is None else saved,
        **{field: row[field] for field in ("operation_id", "version_id", "saved_utc", "sha256")},
        "filename": filename, "thread_id": thread or parent["thread_id"],
        "parent": _ref(parent), "result_id": None, "publication": "manual", "status": "draft",
    }


def _project(draft, parent, reports, text):
    # ADR-0041. An edited URL is advisory. A missing original receipt remains a provenance failure.
    if parent.get("origin_status") == "unverified":
        return {**draft, "origin_status": "unverified"}
    if draft["native_name"] == "domain-research.md":
        try:
            check_report_citations(reports.get(draft["artifact_id"]), (text,))
        except ValueError:
            return {**draft, "citation_notice": True}
    return draft


def history(db, scope, project, requested=None, *, reports=None):
    roots = {} if requested is not None else None
    reports = {} if reports is None else reports
    items, rejected = catalog.originals(db, scope, project, requested, roots=roots, reports=reports)
    return extend(db, scope, items, rejected, requested, roots, reports)


def extend(db, scope, items, rejected, requested=None, roots=None, reports=None):
    """Replay only descendants of the supplied verified originals, without re-entering the catalog."""
    reports = {} if reports is None else reports
    if not _present(db, "artifact_publication"):
        return items, rejected
    if not _present(db, "artifact_revision"):
        count = db.execute("SELECT count(*) FROM artifact_publication WHERE workspace_id=? AND project_id=?",
                           scope).fetchone()[0]
        return items, rejected + count
    rows = db.execute(
        """SELECT draft.*, event.digest FROM artifact_publication AS event
           LEFT JOIN artifact_revision AS draft USING (workspace_id, project_id, operation_id, version_id)
           WHERE workspace_id=? AND project_id=? ORDER BY draft.sequence""", scope,
    )
    for row in rows:
        try:
            if "copy_binding" in row.keys() and row["copy_binding"] is not None:
                fingerprint, draft = _copy_root(scope, row, items)
                parent = None
            else:
                parent = catalog.exact(items, row["parent_id"])
                fingerprint = _fingerprint(scope, parent, row["requested_name"], _text_digest(row["markdown"]),
                                           _working(row), row["restore_id"] if "restore_id" in row.keys() else None)
                draft = _metadata(parent, row)
            version = _digest([*scope, row["operation_id"], fingerprint])
            if (fingerprint != row["fingerprint"] or version != row["version_id"] or version in items
                    or _digest(draft) != row["digest"]):
                raise ValueError("Invalid revision or publication receipt.")
        except (ProjectError, ValueError, TypeError):
            rejected += 1
            continue
        if parent:
            draft = _project(draft, parent, reports, row["markdown"])
        if roots is not None:
            roots[version] = version if draft["native_name"] == "gdd.md" else roots.get(parent["version_id"]) if parent else None
        if requested == version:
            draft.update(markdown=row["markdown"], project_id=scope[1],
                         lineage=artifact_lineage.revision_lineage(draft, parent or draft, roots[version]))
            if not parent:
                from .gds_sources import brief_reference
                brief = draft["copy_brief"]
                draft["lineage"]["sources"] = [brief_reference(items[brief])] if brief else []
        items[version] = draft
    return items, rejected


def _publish(db, scope, draft):
    db.execute(
        "INSERT INTO artifact_publication VALUES (?, ?, ?, ?, ?)",
        (*scope, draft["operation_id"], draft["version_id"], _digest(draft)),
    )


def _previous(db, scope, operation):
    if _present(db, "artifact_revision"):
        prior = db.execute(
            """SELECT * FROM artifact_revision
               WHERE workspace_id=? AND project_id=? AND operation_id=?""", (*scope, operation),
        ).fetchone()
        if prior:
            return prior
    if _present(db, "artifact_publication") and db.execute(
            "SELECT 1 FROM artifact_publication WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*scope, operation)).fetchone():
        raise ProjectError("artifact_unavailable", "This publication is missing its revision.")


def save(store, body):
    if body.get("action") == "create":
        from .working_versions import create
        return create(store, body)
    if "action" in body:
        if body["action"] not in ("edit", "restore"):
            raise ProjectError("invalid_request", "Choose edit or restore.")
        value = "restore_id" if body["action"] == "restore" else "markdown"
        _check_request(body, _TARGET | {"name", "project_id", "operation_id", "thread_id", "action", value})
        if not isinstance(body[value], str) or not isinstance(body["thread_id"], str) or not body["thread_id"]:
            raise ProjectError("invalid_request", "Choose a saved document in this conversation.")
    else:
        _check_request(body, {"name", "project_id", "operation_id", "markdown"}, _TARGET | {"new_filename", "thread_id"})
    if not all(isinstance(body.get(field), str) and body[field].strip() for field in _TARGET):
        raise ProjectError("artifact_target_required", "Select the filename and exact version to revise.")
    name = body.get("new_filename")
    if "new_filename" in body:
        validate_name(name)
    with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
        catalog.require_visible(store.index, path)
        return append_revision(db, store.scope, project, body, public=True)


def append_revision(db, scope, project, body, *, repairing=False, copying=False, local_brief=None, public=False):
    """The caller owns the project transaction, including any dependent decision."""
    operation = _operation(body)
    from . import operation_access, working_versions

    if _present(db, "working_version") and db.execute(
            "SELECT 1 FROM working_version WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*scope, operation)).fetchone():
        raise ProjectError("operation_conflict", "This request already created a working version.")
    restore_id = body.get("restore_id")
    if restore_id is not None:
        restored, _ = history(db, scope, project, restore_id)
        body = dict(body, markdown=catalog.exact(restored, restore_id)["markdown"])
    digest = _text_digest(body["markdown"])
    name = body.get("new_filename")
    reports = {}
    items, _ = history(db, scope, project, reports=reports)
    parent = catalog.exact(items, body["version_id"])
    if parent["publication"] == "original":
        raise ProjectError("artifact_read_only", "Imported originals are read-only. Use direct validation.")
    if _ref(parent) != _ref(body):
        raise ProjectError("artifact_changed", "Reload the original filename and exact version before revising.")
    response = {"workspace_id": scope[0], "project_id": scope[1]}
    earlier = _previous(db, scope, operation)
    owner = parent.get("thread_id")
    managed = parent["native_name"] in ("brief.md", "gdd.md")
    scoped = managed and (owner or "thread_id" in body or operation_access.browser_action())
    if "thread_id" in body and not managed:
        raise ProjectError("invalid_request", "Select a working brief or GDD.")
    working = body.get("thread_id") if public else owner
    if not scoped:
        # An unowned standalone API revision stays unowned. Browser saves always require an owner.
        working = "" if parent["native_name"] == "gdd.md" and name is None else None
    if earlier and _working(earlier) is None and "thread_id" not in body:
        working = None
    binding = None
    if copying:
        working = body["thread_id"]
        binding = _json([parent["native_name"], local_brief])
        fingerprint = _digest(["copy", *scope, working, parent["native_name"], local_brief, digest])
    else:
        fingerprint = _fingerprint(scope, parent, name, digest, working, restore_id)
    if earlier is not None:
        if earlier["fingerprint"] != fingerprint:
            raise ProjectError("operation_conflict", "This operation already belongs to another revision.")
        return {**response, "artifact": catalog.exact(items, earlier["version_id"])}
    if name is not None and (scoped or parent["native_name"] == "gdd.md"):
        raise ProjectError("invalid_request", "Create a conversation to branch a working document.")
    if not copying:
        if scoped:
            working_versions.guard(db, scope, items, parent, working, restore_id)
        elif managed and parent["version_id"] in gdd_editions.archived(items):
            raise ProjectError("artifact_changed", "Open the current GDD before saving changes.")
    if name is not None:
        artifact_names.available(db, scope, name, items)
    version = _digest([*scope, operation, fingerprint])
    saved = datetime.now(timezone.utc).isoformat()
    _initialize(db)
    revision = project["revision"] if working is not None else None
    parent_id = "" if copying else parent["version_id"]
    db.execute(
        """INSERT INTO artifact_revision
           (workspace_id, project_id, operation_id, fingerprint, version_id, parent_id,
            saved_utc, requested_name, sha256, markdown, save_revision, working_thread, copy_binding, restore_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*scope, operation, fingerprint, version, parent_id, saved, name, digest, body["markdown"], revision, working, binding, restore_id),
    )
    staged = db.execute(
        "SELECT * FROM artifact_revision WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*scope, operation),
    ).fetchone()
    if (staged is None or _text_digest(staged["markdown"]) != digest or staged["sha256"] != digest
            or staged["save_revision"] != revision or _working(staged) != working
            or staged["parent_id"] != parent_id or staged["version_id"] != version or staged["copy_binding"] != binding
            or staged["restore_id"] != restore_id or staged["requested_name"] != name or staged["fingerprint"] != fingerprint or staged["saved_utc"] != saved):
        raise ProjectError("artifact_unavailable", "The staged revision could not be verified.")
    draft = _copy_root(scope, staged, items)[1] if copying else _metadata(parent, staged)
    _publish(db, scope, draft)
    if not db.execute(
        """SELECT 1 FROM artifact_publication WHERE workspace_id=? AND project_id=? AND operation_id=?
           AND version_id=? AND digest=?""", (*scope, operation, version, _digest(draft)),
    ).fetchone():
        raise ProjectError("artifact_unavailable", "The revision publication could not be verified.")
    if copying:
        return {**response, "artifact": draft}
    from .save_evidence import manual
    # ADR-0055. The editor invalidates prior checks. Reverification requires an explicit action.
    if not (public and scoped):
        manual(db, scope, draft, staged["markdown"])
    if working is not None and not repairing and parent["native_name"] == "gdd.md":
        gdd_editions.release_selection(db, scope, parent, draft)
    return {**response, "artifact": _project(draft, parent, reports, staged["markdown"])}
