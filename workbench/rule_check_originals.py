"""Persist and read frozen check originals within one owning project (AD-1, INV-1)."""

import hmac
import re

from .paths import ProjectError
from .rule_check_documents import SourceDocument, evidence


_HASH = re.compile(r"[a-f0-9]{64}")
_FIELDS = {"document_id", "sha256", "line", "start", "end", "excerpt"}


def save(connection, scope, source, documents):
    if source is None or not documents:
        return
    connection.execute(
        """CREATE TABLE IF NOT EXISTS local_gdd_check_original (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, source_id TEXT NOT NULL,
           source_revision INTEGER NOT NULL, document_id TEXT NOT NULL, sha256 TEXT NOT NULL,
           name TEXT NOT NULL, encoding TEXT NOT NULL, original BLOB NOT NULL,
           PRIMARY KEY (workspace_id, project_id, source_id, source_revision, document_id))"""
    )
    connection.executemany(
        "INSERT OR IGNORE INTO local_gdd_check_original VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(*scope, source["id"], source["revision"], item.identity, item.sha256, item.input.name,
          item.input.encoding, item.input.original) for item in documents],
    )


def _lookup(connection, scope, source, request):
    exists = connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='local_gdd_check_original'",
    ).fetchone()
    if not exists:
        return None
    return connection.execute(
        """SELECT name, sha256, encoding, original FROM local_gdd_check_original
           WHERE workspace_id=? AND project_id=? AND source_id=? AND source_revision=? AND document_id=? AND sha256=?""",
        (*scope, source["id"], source["revision"], request["document_id"], request["sha256"]),
    ).fetchone()


def original_context(connection, scope, source, documents, request, *, live_documents=None):
    from .gds_sources import DesignInput
    from .intake import decode_design_text

    error = ProjectError("gdd_citation_mismatch", "Select an exact GDD citation from this project's check evidence.")
    if (source is None or any(not isinstance(request[key], str) or not _HASH.fullmatch(request[key])
                              for key in ("document_id", "sha256"))
            or any(type(request[key]) is not int or not 0 <= request[key] < 2**63 for key in ("line", "start", "end"))
            or not isinstance(request["excerpt"], str) or not 1 <= len(request["excerpt"]) <= 280):
        raise error
    frozen = _lookup(connection, scope, source, request)
    if frozen is None:
        candidates = [SourceDocument(source["id"], item) for item in documents]
        document = next((item for item in candidates if item.identity == request["document_id"]), None)
        if document is None and live_documents is not None:
            document = next((item for item in live_documents() if item.identity == request["document_id"]), None)
        if document is None:
            raise error
    else:
        text, _ = decode_design_text(frozen["original"])
        document = SourceDocument(source["id"], DesignInput(
            frozen["name"], frozen["original"], frozen["encoding"], text,
        ))
    if not hmac.compare_digest(document.identity, request["document_id"]) or document.sha256 != request["sha256"]:
        raise error
    target = document.lines.get(request["line"])
    if target is None:
        raise error
    offset, text = target
    start, end = request["start"] - offset, request["end"] - offset
    if not 0 <= start < end <= len(text) or text[start:end] != request["excerpt"]:
        raise error
    return {
        "workspace_id": scope[0], "project_id": scope[1], "source": source,
        "citation": evidence(document, request["line"], span=(start, end)),
        "context": [{"line": number, "text": document.lines[number][1]} for number in
                    range(max(1, request["line"] - 2), min(len(document.lines), request["line"] + 2) + 1)],
    }
