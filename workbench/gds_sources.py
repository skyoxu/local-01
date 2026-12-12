"""Bind creator-selected GDD inputs to immutable project revisions (AD-1, AD-3)."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection

from .intake import MAX_INPUT_BYTES, decode_design_text
from .paths import ProjectError, pin_project_file, plain_file


_SIDECARS = ("epics.md", "decision-log.md", ".decision-log.md")
_GENERATED = """
    FROM executor_gds_candidate AS material
    JOIN executor_task AS task USING (workspace_id, project_id, task_id)
    JOIN executor_gds AS workflow USING (workspace_id, project_id, task_id)
    WHERE workspace_id=? AND project_id=? AND workflow.workflow_id='gds-gdd' AND task.status='completed'
    AND material.operation_id=task.operation_id AND material.base_revision=task.base_revision
"""


CANDIDATE_PUBLICATION = """
    SELECT json_extract(result.payload, '$.current_revision')
    FROM executor_parent_result AS result, json_each(result.payload, '$.candidate_refs') AS reference
    WHERE result.workspace_id=material.workspace_id AND result.project_id=material.project_id
      AND result.task_id=material.task_id
      AND json_extract(result.payload, '$.base_revision')=material.base_revision
      AND json_extract(reference.value, '$.id')=material.candidate_id
      AND json_extract(reference.value, '$.name')=material.artifact_name
      AND json_extract(reference.value, '$.sha256')=material.sha256
    ORDER BY result.sequence DESC LIMIT 1
"""


@dataclass(frozen=True)
class DesignInput:
    name: str
    original: bytes
    encoding: str
    text: str

    @property
    def sha256(self) -> str:
        return sha256(self.original).hexdigest()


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


def _candidate_inputs(connection, project_id, workspace_id):
    if workspace_id is None or not _present(connection, "executor_gds_candidate"):
        return []
    return connection.execute(
        f"""SELECT material.task_id, material.base_revision, material.candidate_id, material.operation_id,
                   ({CANDIDATE_PUBLICATION}) AS published_current
            {_GENERATED} AND material.artifact_name='gdd.md' ORDER BY material.rowid""",
        (workspace_id, project_id),
    ).fetchall()


def list_design_inputs(connection: Connection, project_id: str, workspace_id: str | None = None) -> list[dict]:
    inputs = []
    if _present(connection, "gds_recovered"):
        row = connection.execute("SELECT * FROM gds_recovered ORDER BY sequence LIMIT 1").fetchone()
        if row is not None:
            revision = _recovered_revision(row)
            inputs.append({"id": _source_id(project_id, "recovered", revision), "kind": "recovered",
                           "revision": revision, "filename": row["name"]})
    if _present(connection, "intake_source"):
        for row in connection.execute(
            """SELECT id, revision, filename FROM intake_source
               WHERE kind='txt' AND disposition='current' ORDER BY revision""",
        ):
            inputs.append({"id": _source_id(project_id, "intake", row["id"]), "kind": "intake",
                           "revision": row["revision"], "filename": row["filename"]})
    for row in _candidate_inputs(connection, project_id, workspace_id):
        if row["published_current"] == 1:
            inputs.append({"id": _source_id(project_id, "generated", row["candidate_id"]), "kind": "generated",
                           "revision": row["base_revision"], "filename": "gdd.md", "task_id": row["task_id"]})
    return sorted(inputs, key=lambda item: item["revision"])


def current_design_inputs(connection: Connection, project_id: str, workspace_id: str | None) -> list[dict]:
    accepted, candidates = design_edit_inputs(connection, project_id, workspace_id)
    return [*accepted, *candidates]


def design_edit_inputs(connection, project_id, workspace_id, revision=None):
    observed = [item for item in list_design_inputs(connection, project_id, workspace_id)
                if revision is None or item["revision"] <= revision]
    accepted = [item for item in observed if item["kind"] in ("recovered", "intake")]
    accepted = [item for item in accepted if item["revision"] == accepted[-1]["revision"]]
    generated = [item for item in observed if item["kind"] == "generated"
                 and item["revision"] == observed[-1]["revision"]]
    return accepted, generated


def select_design_input(
    connection: Connection, project_id: str, revision: int, source_id: str, workspace_id: str | None = None,
) -> tuple[DesignInput, ...]:
    if source_id == _source_id(project_id, "recovered", revision) and _present(connection, "gds_recovered"):
        rows = connection.execute("SELECT * FROM gds_recovered ORDER BY sequence").fetchall()
        if rows and _recovered_revision(rows[0]) == revision:
            return tuple(DesignInput(row["name"], row["original"], row["encoding"], row["text"]) for row in rows)
    if _present(connection, "intake_source"):
        row = connection.execute(
            "SELECT * FROM intake_source WHERE revision=? AND kind='txt' AND disposition='current'", (revision,),
        ).fetchone()
        if row is not None and source_id == _source_id(project_id, "intake", row["id"]):
            return (DesignInput(row["filename"], row["original"], row["encoding"], row["text"]),)
    for row in _candidate_inputs(connection, project_id, workspace_id):
        if row["base_revision"] == revision and source_id == _source_id(project_id, "generated", row["candidate_id"]):
            return _read_generated(connection, project_id, workspace_id, row)
    raise ProjectError("gds_source_mismatch", "Select an available GDD source from this project and revision.")


def _read_generated(connection, project_id, workspace_id, primary):
    rows = connection.execute(
        f"""SELECT material.artifact_name, material.markdown, material.sha256 {_GENERATED}
            AND material.task_id=? AND material.operation_id=? AND material.base_revision=? ORDER BY material.rowid""",
        (workspace_id, project_id, primary["task_id"], primary["operation_id"], primary["base_revision"]),
    ).fetchall()
    if sorted(row["artifact_name"] for row in rows) != ["decision-log.md", "epics.md", "gdd.md"]:
        raise ProjectError("gds_source_mismatch", "The generated GDD and its original sidecars are incomplete.")
    documents = [DesignInput(row["artifact_name"], row["markdown"].encode("utf-8"), "utf-8", row["markdown"])
                 for row in rows]
    if any(document.sha256 != row["sha256"] for document, row in zip(documents, rows)):
        raise ProjectError("gds_source_mismatch", "The generated GDD or one of its sidecars changed after registration.")
    return tuple(sorted(documents, key=lambda document: document.name != "gdd.md"))
