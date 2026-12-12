"""Store and verify the exact material bytes in a handoff transaction (AD-1, AD-5)."""

from hashlib import sha256

from .paths import ProjectError


_TABLE = """CREATE TABLE IF NOT EXISTS handoff_confirmation_original (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, confirmation_id TEXT NOT NULL,
    kind TEXT NOT NULL, name TEXT NOT NULL, source_id TEXT NOT NULL,
    sha256 TEXT NOT NULL, encoding TEXT NOT NULL, original BLOB NOT NULL,
    PRIMARY KEY(workspace_id, project_id, confirmation_id, kind, name)
)"""


def expected_originals(snapshot):
    entries = {
        (item["kind"], name): (item["document_id"], item["sha256"], item["encoding"], item["size_bytes"])
        for name, item in snapshot["documents"].items()
    }
    ux = snapshot["direction"]["ux"]
    if ux is not None:
        entries.update({("native_ux", item["name"]): (item["id"], item["sha256"], "utf-8", None)
                        for item in ux["artifacts"]})
    return entries


def save(connection, scope, confirmation_id, snapshot, originals, ux_originals):
    """Bind all original bytes from the comparison observation to the immutable portfolio."""
    entries = [
        ("gdd" if index == 0 else "attachment", document.input.name, document.identity,
         document.sha256, document.input.encoding, document.input.original)
        for index, document in enumerate(originals)
    ]
    entries.extend(("native_ux", ref["name"], ref["id"], ref["sha256"], "utf-8", original)
                   for ref, original in ux_originals)
    _verify(snapshot, entries)
    connection.execute(_TABLE)
    connection.executemany(
        """INSERT INTO handoff_confirmation_original
           (workspace_id, project_id, confirmation_id, kind, name, source_id, sha256, encoding, original)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(*scope, confirmation_id, *entry) for entry in entries],
    )


def _verify(snapshot, entries):
    expected = expected_originals(snapshot)
    for kind, name, source_id, digest, encoding, original in entries:
        reference = expected.pop((kind, name), None)
        if (reference is None or reference[:3] != (source_id, digest, encoding)
                or not isinstance(original, bytes) or sha256(original).hexdigest() != digest
                or reference[3] is not None and len(original) != reference[3]):
            raise ProjectError("invalid_confirmation_original", f"The original could not be verified: {name}.")
    if expected:
        missing = ", ".join(name for _, name in sorted(expected))
        raise ProjectError("invalid_confirmation_original", f"Required originals are missing: {missing}.")


def read(connection, scope, confirmation_id, snapshot):
    """Read an existing confirmation's scoped originals and verify every member."""
    from .gds_sources import _present

    rows = []
    if _present(connection, "handoff_confirmation_original"):
        rows = connection.execute(
            """SELECT kind, name, source_id, sha256, encoding, original FROM handoff_confirmation_original
               WHERE workspace_id=? AND project_id=? AND confirmation_id=? ORDER BY kind, name""",
            (*scope, confirmation_id),
        ).fetchall()
    _verify(snapshot, rows)
    return [dict(row) for row in rows]
