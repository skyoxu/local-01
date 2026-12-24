"""Bind creator-selected GDD inputs to immutable project revisions (AD-1, AD-3, AD-6, ADR-0031)."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection

from .intake import MAX_INPUT_BYTES, _check_filename, decode_design_text
from .paths import ProjectError, pin_project_file, plain_file


_SIDECARS = ("epics.md", "decision-log.md", ".decision-log.md")


@dataclass(frozen=True)
class DesignInput:
    name: str
    original: bytes
    encoding: str
    text: str

    @property
    def sha256(self) -> str:
        return sha256(self.original).hexdigest()


def brief_choices(items):
    from .artifact_lineage import _material

    return [item for item in items.values() if item["native_name"] == "brief.md" and _material(item, items)]


def brief_reference(item):
    return {key: item[key] for key in ("artifact_id", "version_id", "filename", "native_name", "sha256")} | {
        "group_id": item["result_id"],
    }


def select_brief(db, scope, version=None):
    from .artifact_revisions import history

    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    items, _ = history(db, scope, project, version)
    choices = brief_choices(items)
    if version is not None:
        for item in choices:
            if item["version_id"] == version:
                return brief_reference(item), item["markdown"]
        raise ProjectError("gdd_brief_changed", "Select a verified brief version in this project.")
    if not choices:
        raise ProjectError("gdd_brief_required", "Prepare a brief from your existing ideas before creating a GDD.")
    if len(choices) != 1:
        raise ProjectError("gdd_brief_ambiguous", "Select one project brief by name and version.")
    return brief_reference(choices[0]), None


def _present(connection: Connection, table: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,),
    ).fetchone() is not None


def _source_id(project_id: str, kind: str, key: int | str) -> str:
    return sha256(f"{project_id}/{kind}/{key}".encode("ascii")).hexdigest()


def _read(project: Path, name: str) -> DesignInput | None:
    try:
        path = project / name
        if not plain_file(path, single_link=True):
            return None
        with pin_project_file(path) as pinned, pinned.open("rb") as stream:
            original = stream.read(MAX_INPUT_BYTES + 1)
        if len(original) > MAX_INPUT_BYTES:
            return None
        text, encoding = decode_design_text(original)
        return DesignInput(name, original, encoding, text)
    except (OSError, ProjectError, UnicodeError):
        return None


def capture_recovered(connection: Connection, project: Path, name: str | None, revision: int) -> None:
    """Capture an existing file at the revision whose transaction first reads it."""
    if name not in ("gdd.md", "gdd.txt") or _present(connection, "gds_recovered"):
        return
    primary = _read(project, name)
    if primary is None:
        return
    documents = [primary, *filter(None, (_read(project, name) for name in _SIDECARS))]
    connection.execute(
        """CREATE TABLE gds_recovered (
           sequence INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
           original BLOB NOT NULL, encoding TEXT NOT NULL, text TEXT NOT NULL, revision INTEGER NOT NULL)"""
    )
    connection.executemany(
        "INSERT INTO gds_recovered(name, original, encoding, text, revision) VALUES (?, ?, ?, ?, ?)",
        [(document.name, document.original, document.encoding, document.text, revision) for document in documents],
    )


def _recovered_revision(row):
    # The original schema only captured revision one.
    return row["revision"] if "revision" in row.keys() else 1


def manual_drafts(db, scope, published):
    """Only verified manual descendants of previously published GDD originals may supply a new root."""
    from .artifact_revisions import extend

    if not _present(db, "artifact_revision"):
        return
    items, _ = extend(db, scope, dict(published), 0)
    # Equal project revisions are picked newest-last. Version hashes have no time order.
    for row in db.execute(
        "SELECT version_id,markdown FROM artifact_revision WHERE workspace_id=? AND project_id=? ORDER BY sequence",
        scope,
    ):
        item = items.get(row["version_id"])
        if item and item["native_name"] == "gdd.md" and item["publication"] == "manual":
            source = _source_id(scope[1], "generated", row["version_id"])
            text = row["markdown"]
            doc = DesignInput("gdd.md", text.encode("utf-8"), "utf-8", text)
            yield source, item, (doc,), [brief_reference(item)]


def _candidate_inputs(connection, project_id, workspace_id, *, catalog=None):
    from .gds_publications import verified_groups

    published = {}
    scope = workspace_id, project_id
    for task, _, _, source in verified_groups(connection, scope, gdd_only=True, originals=published):
        yield task, *source
    if catalog is not None:
        catalog.update(published)
    for source, item, documents, _ in manual_drafts(connection, scope, published):
        if catalog is not None:
            catalog[item["version_id"]] = item
        yield item, source, documents


def _checked_snapshot(rows, revision, recovered):
    """Check the immutable bytes against the original decoder before presenting saved text (AD-6)."""
    documents = []
    try:
        for row in rows:
            if recovered:
                name = row["name"]
                allowed = _SIDECARS if documents else ("gdd.md", "gdd.txt")
                if name not in allowed or _recovered_revision(row) != revision:
                    return None
            else:
                name = row["filename"]
                _check_filename(name)
                if row["base_revision"] + 1 != revision:
                    return None
            data = row["original"]
            if not isinstance(data, bytes) or len(data) > MAX_INPUT_BYTES:
                return None
            text, encoding = decode_design_text(data)
            if (text, encoding) != (row["text"], row["encoding"]):
                return None
            documents.append(DesignInput(name, data, encoding, text))
    except (ProjectError, UnicodeError, TypeError):
        return None
    return tuple(documents) or None


def _checked_recovery(connection, rows, revision):
    project = connection.execute("SELECT design_source, revision FROM project WHERE singleton=1").fetchone()
    if (project and rows and rows[0]["name"] == project["design_source"]
            and type(revision) is int and 1 <= revision <= project["revision"]):
        return _checked_snapshot(rows, revision, True)


def _checked_txt(connection, row, revision):
    current = connection.execute("SELECT revision FROM project WHERE singleton=1").fetchone()[0]
    if type(revision) is int and 1 <= revision <= current:
        return _checked_snapshot([row], revision, False)


def fixed_snapshots(connection, project_id):
    if _present(connection, "gds_recovered"):
        rows = connection.execute("SELECT * FROM gds_recovered ORDER BY sequence").fetchall()
        if rows:
            revision = _recovered_revision(rows[0])
            info = {"id": _source_id(project_id, "recovered", revision), "kind": "recovered",
                    "revision": revision, "filename": rows[0]["name"]}
            yield info, _checked_recovery(connection, rows, revision), None, None, None
    if _present(connection, "intake_source"):
        for row in connection.execute(
            "SELECT * FROM intake_source WHERE kind='txt' AND disposition='current' ORDER BY revision",
        ):
            info = {"id": _source_id(project_id, "intake", row["id"]), "kind": "intake",
                    "revision": row["revision"], "filename": row["filename"]}
            edit = None
            if "edit_source_id" in row.keys():
                manifest = row["edit_manifest"] if "edit_manifest" in row.keys() else None
                if row["edit_source_id"] is not None or manifest is not None:
                    version = row["lineage_version"] if "lineage_version" in row.keys() else None
                    edit = row["edit_source_id"], version, manifest
            yield info, _checked_txt(connection, row, row["revision"]), row["created_utc"], row["operation_id"], edit


def _txt_boundary(connection, revision):
    """The latest accepted TXT supersedes older designs even when its bytes cannot be verified."""
    if not _present(connection, "intake_source"):
        return 0
    current = connection.execute("SELECT revision FROM project WHERE singleton=1").fetchone()[0]
    revision = current if revision is None else min(current, revision)
    return connection.execute(
        """SELECT COALESCE(MAX(revision), 0) FROM intake_source
           WHERE disposition='current' AND kind='txt' AND revision BETWEEN 1 AND ?""",
        (revision,),
    ).fetchone()[0]


def _verified_inputs(connection, project_id, workspace_id, *, catalog=None):
    inputs = [info for info, documents, *_ in fixed_snapshots(connection, project_id) if documents]
    for task, identity, _ in _candidate_inputs(connection, project_id, workspace_id, catalog=catalog):
        inputs.append({"id": identity, "kind": "generated", "revision": task["base_revision"],
                       "filename": task["filename"] if "filename" in task.keys() else "gdd.md",
                       "task_id": task["task_id"]})
    return sorted(inputs, key=lambda item: item["revision"])


def list_design_inputs(connection: Connection, project_id: str, workspace_id: str | None = None) -> list[dict]:
    from .gdd_editions import archived
    catalog = {}
    inputs = _verified_inputs(connection, project_id, workspace_id, catalog=catalog)
    history = {_source_id(project_id, "generated", key) for key in archived(catalog)}
    owners = {_source_id(project_id, "generated", key): item["thread_id"]
              for key, item in catalog.items() if item["native_name"] == "gdd.md" and item["thread_id"]}
    eligible = {item["id"] for item in _current_sources(connection, project_id, inputs, catalog)}
    for item in inputs:
        if item["id"] in owners:
            item["thread_id"] = owners[item["id"]]
        if item["id"] not in eligible or item["id"] in history:
            item["edit_blocked"] = True
    return inputs


def current_design_inputs(connection: Connection, project_id: str, workspace_id: str | None) -> list[dict]:
    catalog = {}
    inputs = _verified_inputs(connection, project_id, workspace_id, catalog=catalog)
    return _current_sources(connection, project_id, inputs, catalog)


def _current_sources(connection, project_id, inputs, catalog):
    """ADR-0055. A note or another conversation's save cannot supersede a verified working head."""
    from .working_versions import _verified, heads

    accepted, candidates = eligible_edits(connection, inputs, None)
    owners = {_source_id(project_id, "generated", key): item["thread_id"]
              for key, item in catalog.items() if item["native_name"] == "gdd.md" and item.get("thread_id")}
    if not owners:
        return [*accepted, *candidates]
    valid = _verified(catalog)
    current = {_source_id(project_id, "generated", key) for owner in set(owners.values())
               if (key := heads(catalog, owner, available=valid)["gdd"])}
    # Retain the accepted TXT boundary and standalone import rules. Never promote archived siblings.
    boundary = _txt_boundary(connection, None)
    current.update(i["id"] for i in candidates if i["id"] not in owners)
    return [*accepted, *(i for i in inputs if i["id"] in current and i["revision"] >= boundary)]


def design_edit_inputs(connection, project_id, workspace_id, revision=None):
    return eligible_edits(connection, _verified_inputs(connection, project_id, workspace_id), revision)


def eligible_edits(connection, inputs, revision):
    """Use the same eligible parents for intake validation and historical projections."""
    boundary = _txt_boundary(connection, revision)
    observed = [item for item in inputs if item["revision"] >= boundary
                and not (boundary and item["kind"] == "recovered")
                and (revision is None or item["revision"] <= revision)]
    kind = "intake" if boundary else "recovered"
    accepted = [item for item in observed if item["kind"] == kind]
    accepted = [item for item in accepted if item["revision"] == accepted[-1]["revision"]]
    generated = [item for item in observed if item["kind"] == "generated"
                 and item["revision"] == observed[-1]["revision"]]
    return accepted, generated


def _fixed_input(connection, project_id, revision, source_id):
    if source_id == _source_id(project_id, "recovered", revision) and _present(connection, "gds_recovered"):
        rows = connection.execute("SELECT * FROM gds_recovered ORDER BY sequence").fetchall()
        return _checked_recovery(connection, rows, revision)
    if _present(connection, "intake_source"):
        row = connection.execute(
            "SELECT * FROM intake_source WHERE revision=? AND kind='txt' AND disposition='current'", (revision,),
        ).fetchone()
        if row is not None and source_id == _source_id(project_id, "intake", row["id"]):
            return _checked_txt(connection, row, revision)


def checked_validation_input(connection, scope, revision, source, expected):
    """Only the exact fixed originals from the preview may be handed to validation."""
    from .artifact_lineage import fixed_member, validation_digest

    documents = _fixed_input(connection, scope[1], revision, source)
    if documents:
        members = [fixed_member(source, doc) for doc in documents]
        if validation_digest(scope[1], source, revision, members) == expected:
            return documents
    raise ProjectError("gds_original_changed", "The original group changed. Please refresh and review it again.")


def select_design_input(
    connection: Connection, project_id: str, revision: int, source_id: str, workspace_id: str | None = None,
) -> tuple[DesignInput, ...]:
    fixed = _fixed_input(connection, project_id, revision, source_id)
    if fixed:
        return fixed
    for task, identity, documents in _candidate_inputs(connection, project_id, workspace_id):
        if task["base_revision"] == revision and source_id == identity:
            return documents
    raise ProjectError("gds_source_mismatch", "Select an available GDD source from this project and revision.")
