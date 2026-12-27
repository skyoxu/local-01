"""Validate original intake and encode durable source records (ADR-0011, AD-1, AD-3)."""

from __future__ import annotations

from base64 import b64decode, b64encode
import codecs
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import unified_diff
from pathlib import Path
import re
import sqlite3

from .paths import ProjectError, validate_name


INTAKE_ROUTE = "/api/projects/intake"
MAX_INPUT_BYTES = 1024 * 1024
MAX_INTAKE_BODY = 6 * MAX_INPUT_BYTES + 4096
_OPERATION_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_DESIGN_ID = re.compile(r"[a-f0-9]{64}")
_BINARY_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_BOM_ENCODINGS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
    (codecs.BOM_UTF8, "utf-8-sig"),
)
_ENVELOPES = {"chat": {"text"}, "txt": {"filename", "content_base64"}}
_SCHEMA = """CREATE TABLE IF NOT EXISTS intake_source (
    id INTEGER PRIMARY KEY,
    operation_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    filename TEXT,
    encoding TEXT NOT NULL,
    original BLOB NOT NULL,
    text TEXT NOT NULL,
    base_revision INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    disposition TEXT NOT NULL,
    compared_to INTEGER REFERENCES intake_source(id),
    created_utc TEXT NOT NULL,
    edit_source_id TEXT,
    lineage_version INTEGER,
    edit_manifest TEXT
)"""


@dataclass(frozen=True)
class IntakeContent:
    kind: str
    filename: str | None
    encoding: str
    original: bytes
    text: str

    @classmethod
    def chat(cls, text: object) -> IntakeContent:
        if not isinstance(text, str) or not text.strip() or _BINARY_CONTROLS.search(text):
            raise ProjectError("invalid_chat", "Enter nonempty Unicode chat text.")
        try:
            original = text.encode("utf-8")
        except UnicodeError as error:
            raise ProjectError("invalid_chat", "Enter valid Unicode chat text.") from error
        _check_size(original)
        return cls("chat", None, "utf-8", original, text)

    @classmethod
    def txt(cls, filename: object, original: bytes) -> IntakeContent:
        _check_filename(filename)
        _check_size(original)
        try:
            text, encoding = decode_design_text(original)
        except UnicodeError as error:
            raise ProjectError(
                "invalid_txt", "Choose a readable TXT file saved as UTF-8, GB18030, or Unicode with a byte order mark."
            ) from error
        return cls("txt", filename, encoding, original, text)

    @classmethod
    def from_txt_payload(cls, filename, encoded) -> IntakeContent:
        _check_filename(filename)
        if not isinstance(encoded, str):
            raise ProjectError("invalid_txt", "Select the TXT file again and retry.")
        if len(encoded) > 4 * ((MAX_INPUT_BYTES + 2) // 3):
            raise ProjectError("input_too_large", "Choose input of 1 MiB or less.")
        try:
            original = b64decode(encoded, validate=True)
        except ValueError as error:
            raise ProjectError("invalid_txt", "Select the TXT file again and retry.") from error
        return cls.txt(filename, original)

    @classmethod
    def read_file(cls, path: Path) -> IntakeContent:
        _check_filename(path.name)
        try:
            with path.open("rb") as stream:
                original = stream.read(MAX_INPUT_BYTES + 1)
        except OSError as error:
            raise ProjectError("txt_read", "Could not read the TXT file. Check the path and permissions.", path) from error
        return cls.txt(path.name, original)

    def payload(self) -> dict:
        if self.kind == "chat":
            return {"kind": self.kind, "text": self.text}
        return {
            "kind": self.kind, "filename": self.filename,
            "content_base64": b64encode(self.original).decode("ascii"),
        }


@dataclass(frozen=True)
class IntakeSubmission:
    operation_id: str
    base_revision: int
    content: IntakeContent
    edit_source_id: str | None = None
    thread_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.operation_id, str) or not _OPERATION_ID.fullmatch(self.operation_id):
            raise ProjectError(
                "invalid_operation", "Use an operation ID of up to 128 letters, numbers, dots, hyphens or underscores."
            )
        if type(self.base_revision) is not int or not 0 <= self.base_revision < 2**63:
            raise ProjectError("invalid_revision", "Use the nonnegative base revision shown for the project.")
        if self.edit_source_id is not None and (
            self.content.kind != "txt" or not isinstance(self.edit_source_id, str) or not _DESIGN_ID.fullmatch(self.edit_source_id)
        ):
            raise ProjectError("gdd_edit_source_mismatch", "Choose the exact GDD being edited.")

    def payload(self, name: str, project_id: str) -> dict:
        result = {
            "name": name, "project_id": project_id, "base_revision": self.base_revision,
            "operation_id": self.operation_id, **self.content.payload(),
        }
        if self.edit_source_id is not None:
            result["edit_source_id"] = self.edit_source_id
        if self.thread_id is not None:
            result["thread_id"] = self.thread_id
        return result

    @classmethod
    def from_payload(cls, body: dict) -> IntakeSubmission:
        kind = body.get("kind")
        shared = {"name", "project_id", "kind", "operation_id", "base_revision"}
        if not isinstance(kind, str) or kind not in _ENVELOPES:
            raise ProjectError("invalid_request", "Choose chat or TXT input.")
        required = shared | _ENVELOPES[kind]
        optional = {"edit_source_id", "thread_id"} if kind == "txt" else set()
        if "thread_id" in body and (not isinstance(body["thread_id"], str) or not body["thread_id"]
                                    or not body.get("edit_source_id")):
            raise ProjectError("invalid_request", "Choose a working document and its thread.")
        if not required <= body.keys() <= required | optional:
            raise ProjectError("invalid_request", "Send a project, operation ID, base revision and chat or TXT input.")
        if not isinstance(body["project_id"], str):
            raise ProjectError("invalid_request", "Choose an initialized project before submitting input.")
        if kind == "chat":
            content = IntakeContent.chat(body["text"])
        else:
            content = IntakeContent.from_txt_payload(body["filename"], body["content_base64"])
        return cls(body["operation_id"], body["base_revision"], content, body.get("edit_source_id"), body.get("thread_id"))


def _check_filename(filename: object) -> None:
    if not isinstance(filename, str) or not filename.lower().endswith(".txt"):
        raise ProjectError("unsupported_format", "Choose a file with a .txt extension.")
    try:
        validate_name(filename)
    except ProjectError as error:
        raise ProjectError("invalid_txt_name", "Supply only the TXT file name.") from error


def _check_size(original: bytes) -> None:
    if len(original) > MAX_INPUT_BYTES:
        raise ProjectError("input_too_large", "Choose input of 1 MiB or less.")


def decode_design_text(original: bytes) -> tuple[str, str]:
    bom, encoding = next(
        ((bom, encoding) for bom, encoding in _BOM_ENCODINGS if original.startswith(bom)),
        (b"", "utf-8"),
    )
    try:
        text = original[len(bom):].decode("utf-8" if encoding == "utf-8-sig" else encoding)
    except UnicodeDecodeError:
        if bom:
            raise
        encoding = "gb18030"
        text = original.decode(encoding)
    if _BINARY_CONTROLS.search(text):
        raise UnicodeError("Unexpected binary control characters.")
    return text, encoding


def list_sources(connection: sqlite3.Connection) -> list[dict]:
    if not connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='intake_source'"
    ).fetchone():
        return []
    rows = connection.execute("SELECT * FROM intake_source WHERE disposition<>'conversation' ORDER BY id").fetchall()
    successors = {row["base_revision"]: row for row in rows if row["disposition"] == "current"}
    return [_source(row, successors.get(row["base_revision"])) for row in rows]


def initialize(connection: sqlite3.Connection) -> None:
    connection.execute(_SCHEMA)
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(intake_source)")}
    if "edit_source_id" not in columns:
        connection.execute("ALTER TABLE intake_source ADD COLUMN edit_source_id TEXT")
    if "lineage_version" not in columns:
        # NULL is confined to rows written before explicit parent selection (AD-6).
        connection.execute("ALTER TABLE intake_source ADD COLUMN lineage_version INTEGER")
    if "edit_manifest" not in columns:
        connection.execute("ALTER TABLE intake_source ADD COLUMN edit_manifest TEXT")


def store_source(connection: sqlite3.Connection, revision: int, submission: IntakeSubmission,
                 *, validate=None, conversation=False) -> dict:
    """Persist an original and its receipt in the caller's pinned write transaction."""
    initialize(connection)
    content = submission.content
    existing = connection.execute(
        "SELECT * FROM intake_source WHERE operation_id=?", (submission.operation_id,),
    ).fetchone()
    if existing is not None:
        stored = (existing["kind"], existing["filename"], existing["original"], existing["base_revision"],
                  existing["edit_source_id"])
        requested = (content.kind, content.filename, content.original, submission.base_revision, submission.edit_source_id)
        if stored != requested or (existing["disposition"] == "conversation") != conversation:
            raise ProjectError("operation_conflict", "This operation ID already belongs to different input.")
        return _source(existing, _accepted_successor(connection, submission.base_revision))

    edit_manifest = validate() if validate is not None else None
    current = not conversation and submission.base_revision == revision
    comparison = None
    if current:
        revision += 1
        connection.execute("UPDATE project SET revision=? WHERE singleton=1", (revision,))
    elif not conversation:
        comparison = _accepted_successor(connection, submission.base_revision)
    disposition = "conversation" if conversation else "current" if current else "competing"
    compared_to = comparison["id"] if comparison is not None else None

    row = connection.execute(
        """INSERT INTO intake_source
            (operation_id, kind, filename, encoding, original, text, base_revision, revision,
             disposition, compared_to, created_utc, edit_source_id, lineage_version, edit_manifest)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?) RETURNING *""",
        (submission.operation_id, content.kind, content.filename, content.encoding, content.original, content.text,
         submission.base_revision, revision, disposition,
         compared_to, datetime.now(timezone.utc).isoformat(), submission.edit_source_id, edit_manifest),
    ).fetchone()
    return _source(row, comparison)


def _accepted_successor(connection: sqlite3.Connection, base_revision: int) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT id, revision, text FROM intake_source WHERE disposition='current' AND base_revision=?",
        (base_revision,),
    ).fetchone()


def _source(row: sqlite3.Row, comparison: sqlite3.Row | None) -> dict:
    text = row["text"]
    result = {key: row[key] for key in row.keys() if key not in {"original", "lineage_version", "edit_manifest"}}
    if result.get("edit_source_id") is None:
        result.pop("edit_source_id", None)
    result["offsets"] = {
        "unit": "unicode_code_point", "start": 0, "end": len(text),
        "line_starts": [0, *(match.end() for match in re.finditer(r"\r\n|\r|\n", text))],
    }
    if row["disposition"] == "competing" and comparison is not None:
        result["compared_to"] = comparison["id"]
        result["compared_revision"] = comparison["revision"]
        result["diff"] = list(unified_diff(
            comparison["text"].splitlines(keepends=True), text.splitlines(keepends=True),
            fromfile=f"Accepted input v{comparison['revision']}", tofile="Competing input", lineterm="",
        ))
    return result
