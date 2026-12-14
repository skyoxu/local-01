"""Append named manual drafts and their publication events in one project transaction (AD-6, ADR-0031, ADR-0035)."""

from datetime import datetime, timezone
from hashlib import sha256

from . import artifact_catalog as catalog, artifact_lineage, artifact_names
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


def _fingerprint(scope, parent, name, digest):
    return _digest(["revision", *scope, _ref(parent), name, digest])


def _metadata(parent, row):
    # ADR-0031. Reconstruct old receipt digests without assigning the current head to historical drafts.
    saved = row["save_revision"] if "save_revision" in row.keys() else None
    return {
        **{field: parent[field] for field in ("artifact_id", "native_name", "task_id", "workflow_id",
                                             "executor", "thread_id", "source_id")},
        "base_revision": parent["base_revision"] if saved is None else saved,
        **{field: row[field] for field in ("operation_id", "version_id", "saved_utc", "sha256")},
        "filename": row["requested_name"] or catalog.timestamped(parent["native_name"], row["saved_utc"]),
        "parent": _ref(parent), "result_id": None, "publication": "manual", "status": "draft",
    }


def _project(draft, parent, reports, text):
    # Check this exact draft against the verified publication, never a sibling or an intervening edit.
    if draft["native_name"] == "domain-research.md":
        try:
            check_report_citations(reports.get(draft["artifact_id"]), (text,))
        except ValueError:
            return {**draft, "origin_status": "unverified"}
    elif parent.get("origin_status") == "unverified":
        return {**draft, "origin_status": "unverified"}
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
            parent = catalog.exact(items, row["parent_id"])
            fingerprint = _fingerprint(scope, parent, row["requested_name"], _text_digest(row["markdown"]))
            version = _digest([*scope, row["operation_id"], fingerprint])
            draft = _metadata(parent, row)
            if (fingerprint != row["fingerprint"] or version != row["version_id"] or version in items
                    or _digest(draft) != row["digest"]):
                raise ValueError("Invalid revision or publication receipt.")
        except (ProjectError, ValueError, TypeError):
            rejected += 1
            continue
        draft = _project(draft, parent, reports, row["markdown"])
        if roots is not None:
            roots[version] = version if draft["native_name"] == "gdd.md" else roots.get(parent["version_id"])
        if requested == version:
            draft.update(markdown=row["markdown"], project_id=scope[1],
                         lineage=artifact_lineage.revision_lineage(draft, parent, roots[version]))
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
            """SELECT version_id, fingerprint FROM artifact_revision
               WHERE workspace_id=? AND project_id=? AND operation_id=?""", (*scope, operation),
        ).fetchone()
        if prior:
            return prior
    if _present(db, "artifact_publication") and db.execute(
            "SELECT 1 FROM artifact_publication WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*scope, operation)).fetchone():
        raise ProjectError("artifact_unavailable", "This publication is missing its revision.")


def save(store, body):
    _check_request(body, {"name", "project_id", "operation_id", "markdown"}, _TARGET | {"new_filename"})
    if not all(isinstance(body.get(field), str) and body[field].strip() for field in _TARGET):
        raise ProjectError("artifact_target_required", "Select the filename and exact version to revise.")
    name = body.get("new_filename")
    if "new_filename" in body:
        validate_name(name)
    with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
        catalog.require_visible(store.index, path)
        return append_revision(db, store.scope, project, body)


def append_revision(db, scope, project, body):
    """The caller owns the project transaction, including any dependent decision."""
    operation = _operation(body)
    digest = _text_digest(body["markdown"])
    name = body.get("new_filename")
    reports = {}
    items, _ = history(db, scope, project, reports=reports)
    parent = catalog.exact(items, body["version_id"])
    if parent["publication"] == "original":
        raise ProjectError("artifact_read_only", "Imported originals are read-only. Use direct validation.")
    if _ref(parent) != _ref(body):
        raise ProjectError("artifact_changed", "Reload the original filename and exact version before revising.")
    fingerprint = _fingerprint(scope, parent, name, digest)
    response = {"workspace_id": scope[0], "project_id": scope[1]}
    earlier = _previous(db, scope, operation)
    if earlier is not None:
        if earlier["fingerprint"] != fingerprint:
            raise ProjectError("operation_conflict", "This operation already belongs to another revision.")
        return {**response, "artifact": catalog.exact(items, earlier["version_id"])}
    if name is not None:
        artifact_names.available(db, scope, name, items)
    version = _digest([*scope, operation, fingerprint])
    saved = datetime.now(timezone.utc).isoformat()
    _initialize(db)
    revision = project["revision"] if parent["native_name"] == "gdd.md" else None
    db.execute(
        """INSERT INTO artifact_revision
           (workspace_id, project_id, operation_id, fingerprint, version_id, parent_id,
            saved_utc, requested_name, sha256, markdown, save_revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*scope, operation, fingerprint, version, parent["version_id"], saved, name, digest, body["markdown"], revision),
    )
    staged = db.execute(
        "SELECT * FROM artifact_revision WHERE workspace_id=? AND project_id=? AND operation_id=?",
        (*scope, operation),
    ).fetchone()
    if (staged is None or _text_digest(staged["markdown"]) != digest or staged["sha256"] != digest
            or staged["save_revision"] != revision
            or staged["parent_id"] != parent["version_id"] or staged["version_id"] != version
            or staged["requested_name"] != name or staged["fingerprint"] != fingerprint or staged["saved_utc"] != saved):
        raise ProjectError("artifact_unavailable", "The staged revision could not be verified.")
    draft = _metadata(parent, staged)
    _publish(db, scope, draft)
    if not db.execute(
        """SELECT 1 FROM artifact_publication WHERE workspace_id=? AND project_id=? AND operation_id=?
           AND version_id=? AND digest=?""", (*scope, operation, version, _digest(draft)),
    ).fetchone():
        raise ProjectError("artifact_unavailable", "The revision publication could not be verified.")
    from .save_evidence import manual
    manual(db, scope, draft, staged["markdown"])
    return {**response, "artifact": _project(draft, parent, reports, staged["markdown"])}
