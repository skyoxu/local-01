"""Store a validated TXT attachment with its exact project chat operation."""

from .intake import MAX_INPUT_BYTES, IntakeContent
from .paths import ProjectError


MAX_SEND_BODY = 4 * ((MAX_INPUT_BYTES + 2) // 3) + 64 * 1024


def parse(payload):
    if not isinstance(payload, dict) or set(payload) != {"filename", "content_base64"}:
        raise ProjectError("invalid_txt", "Choose one TXT file and try again.")
    content = IntakeContent.from_txt_payload(payload["filename"], payload["content_base64"])
    visible = content.text.lstrip()
    if not visible:
        raise ProjectError("invalid_txt", "Choose a TXT file containing readable text.")
    if visible.startswith(("%PDF-", "{\\rtf")):
        raise ProjectError("unsupported_format", "Only plain-text TXT files can be attached.")
    return content


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_attachment (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           filename TEXT NOT NULL, original BLOB NOT NULL, text TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, operation_id))"""
    )


def save(connection, scope, operation, content):
    connection.execute(
        """INSERT INTO project_chat_attachment VALUES (?, ?, ?, ?, ?, ?)""",
        (*scope, operation, content.filename, content.original, content.text),
    )


def _read(connection, scope, operation, fields):
    if not connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='project_chat_attachment'"
    ).fetchone():
        return None
    return connection.execute(
        f"""SELECT {fields} FROM project_chat_attachment
            WHERE workspace_id=? AND project_id=? AND operation_id=?""",
        (*scope, operation),
    ).fetchone()


def matches(connection, scope, operation, content):
    saved = _read(connection, scope, operation, "filename, original")
    if content is None:
        return saved is None
    return saved is not None and tuple(saved) == (content.filename, content.original)


def receipt(connection, scope, operation):
    row = _read(connection, scope, operation, "filename, length(original) AS byte_count")
    return dict(row) if row is not None else None


def context(connection, scope, operation):
    row = _read(connection, scope, operation, "filename, text")
    return dict(row) if row is not None else None
