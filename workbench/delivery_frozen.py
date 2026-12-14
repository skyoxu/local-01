"""Transaction-owned immutable original bytes and decision evidence. AD-6/11/12, ADR-0032/35."""

from base64 import b64decode
from datetime import datetime, timezone
from hashlib import sha256
import json
from uuid import uuid4

from . import artifact_revisions, delivery_preflight, delivery_tree, gds_sources
from .execution_intent import _json
from .paths import ProjectError
from .save_evidence import digest


_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS delivery_confirmation (
    sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    combination_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, payload TEXT NOT NULL, checksum TEXT NOT NULL,
    UNIQUE(workspace_id, project_id, combination_id), UNIQUE(workspace_id, project_id, snapshot_id))""",
    """CREATE TABLE IF NOT EXISTS delivery_original (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, snapshot_id TEXT NOT NULL,
    version_id TEXT NOT NULL, original BLOB NOT NULL,
    PRIMARY KEY(workspace_id, project_id, snapshot_id, version_id))""",
    """CREATE TABLE IF NOT EXISTS delivery_confirmation_operation (
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL, fingerprint TEXT NOT NULL, checksum TEXT NOT NULL,
    PRIMARY KEY(workspace_id, project_id, operation_id))""",
)


def _invalid(member="manifest"):
    raise ProjectError("invalid_confirmation_snapshot", f"Cannot verify the frozen delivery member: {member}.")


def _originals(db, scope, project, composition):
    files, raw = [], {}
    binding = composition["binding"]
    for ref in binding["members"]:
        key = ref["version_id"]
        items, _ = artifact_revisions.history(db, scope, project, key)
        item = items.get(key)
        if not item or any(ref.get(k) != v for k, v in delivery_tree.member(item).items()):
            _invalid(key)
        original = b64decode(item["original_base64"], validate=True) if item.get("original_base64") else item["markdown"].encode()
        if not original or sha256(original).hexdigest() != ref["sha256"] or key in raw:
            _invalid(key)
        raw[key] = original
        files.append(dict(ref, kind="provenance" if ref.get("provenance") else "artifact",
                          encoding=item.get("encoding", "utf-8"), size_bytes=len(original),
                          workflow_id=item["workflow_id"], task_id=item["task_id"], saved_utc=item["saved_utc"],
                          source_id=item.get("source_id"), lineage=item.get("lineage"), parent=item.get("parent")))
    documents = composition["report"]["documents"]
    if not documents or len(documents) != len(composition["originals"]):
        _invalid()
    for doc, member in zip(composition["originals"], documents, strict=True):
        original = doc.input.original
        if member["document_id"] != doc.identity or sha256(original).hexdigest() != member["sha256"]:
            _invalid(doc.identity)
        if member["kind"] == "gdd":
            if raw[binding["root"]] != original:
                _invalid(binding["root"])
            continue
        if doc.identity in raw:
            _invalid(doc.identity)
        raw[doc.identity] = original
        files.append(dict(kind="attachment", version_id=doc.identity, filename=member["name"],
                          native_name=member["name"], encoding=member["encoding"], sha256=member["sha256"],
                          size_bytes=len(original), root_id=binding["root"]))
    return files, raw


def prepare(db, scope, project, composition, clearance, generation, owner, seen, operation):
    binding = composition["binding"]
    files, raw = _originals(db, scope, project, composition)
    evidence = dict(binding=binding, report=composition["report"], preflight=clearance, rule=delivery_preflight.RULE)
    members = [{k: f[k] for k in ("kind", "version_id", "filename", "sha256")} for f in files]
    receipt = dict(workspace_id=scope[0], project_id=scope[1], snapshot_id=uuid4().hex, creator=owner,
                   status="confirmed", decision="H1", confirmation_id=uuid4().hex, operation_id=operation,
                   confirmed_utc=datetime.now(timezone.utc).isoformat(), generation=generation,
                   root_id=binding["root"], source=binding["source"], revision=binding["source"]["revision"],
                   combination_id=digest(binding), review_id=clearance["review_id"], seen=seen,
                   evidence_sha256=digest(evidence), members=members, members_sha256=digest(members))
    return dict(format="local01.delivery/1", receipt=receipt, files=files, evidence=evidence), raw


def save(db, scope, snapshot, raw):
    for schema in _SCHEMA:
        db.execute(schema)
    receipt = snapshot["receipt"]
    key, combination = receipt["snapshot_id"], receipt["combination_id"]
    payload = _json(snapshot)
    db.execute("""INSERT INTO delivery_confirmation
        (workspace_id,project_id,combination_id,snapshot_id,payload,checksum) VALUES(?,?,?,?,?,?)""",
               (*scope, combination, key, payload, digest([scope, key, combination, payload])))
    db.executemany("INSERT INTO delivery_original VALUES(?,?,?,?,?)",
                   [(*scope, key, version, value) for version, value in raw.items()])
    return read(db, scope, key)[0]["receipt"]


def read(db, scope, snapshot_id):
    """Return the sealed record and bytes by version ID, without touching current material or the model."""
    row = None
    if isinstance(snapshot_id, str) and gds_sources._present(db, "delivery_confirmation"):
        row = db.execute("""SELECT combination_id,payload,checksum FROM delivery_confirmation
            WHERE workspace_id=? AND project_id=? AND snapshot_id=?""", (*scope, snapshot_id)).fetchone()
    if not row:
        raise ProjectError("unknown_confirmation", "Select a signed version in this project.")
    combination, payload, checksum = row
    if checksum != digest([scope, snapshot_id, combination, payload]) or not gds_sources._present(db, "delivery_original"):
        _invalid()
    snapshot = json.loads(payload)
    receipt = snapshot["receipt"]
    evidence = snapshot["evidence"]
    if (snapshot["format"] != "local01.delivery/1" or receipt["status"] != "confirmed" or receipt["decision"] != "H1"
            or receipt["snapshot_id"] != snapshot_id or (receipt["workspace_id"], receipt["project_id"]) != tuple(scope)
            or receipt["combination_id"] != combination or digest(evidence["binding"]) != combination
            or evidence["preflight"]["status"] != "passed" or evidence["preflight"]["review_id"] != receipt["review_id"]
            or digest(evidence) != receipt["evidence_sha256"] or digest(receipt["members"]) != receipt["members_sha256"]):
        _invalid()
    raw = dict(db.execute("""SELECT version_id,original FROM delivery_original
                           WHERE workspace_id=? AND project_id=? AND snapshot_id=?""", (*scope, snapshot_id)))
    for item in snapshot["files"]:
        key = item["version_id"]
        original = raw.get(key)
        if (not isinstance(original, bytes) or len(original) != item["size_bytes"]
                or sha256(original).hexdigest() != item["sha256"]):
            _invalid(key)
    if len(snapshot["files"]) != len(raw):
        _invalid()
    return snapshot, raw


def history(db, scope):
    if gds_sources._present(db, "delivery_confirmation"):
        for (key,) in db.execute("""SELECT snapshot_id FROM delivery_confirmation
                WHERE workspace_id=? AND project_id=? ORDER BY sequence DESC""", scope):
            try:
                yield read(db, scope, key)[0]
            except ProjectError as error:
                yield dict(receipt=dict(status="invalid", snapshot_id=key, reason=str(error)))
            except (KeyError, TypeError, ValueError):
                yield dict(receipt=dict(status="invalid", snapshot_id=key, reason="invalid_confirmation_snapshot"))


def mark_signed(db, scope, items):
    """Overlay exact signatures on display copies only, never on eligibility inputs."""
    for snapshot in history(db, scope):
        for file in snapshot.get("files", ()):
            item = items.get(file["version_id"])
            if item and file.get("kind") == "artifact" and all(
                    file.get(k) == v for k, v in delivery_tree.member(item).items()):
                item["status"] = "signed"


def existing(db, scope, combination):
    if gds_sources._present(db, "delivery_confirmation"):
        row = db.execute("""SELECT snapshot_id FROM delivery_confirmation
                WHERE workspace_id=? AND project_id=? AND combination_id=?""", (*scope, combination)).fetchone()
        if row:
            return read(db, scope, row[0])[0]["receipt"]


def link(db, scope, operation, receipt, fingerprint):
    data = [*scope, operation, receipt["snapshot_id"], fingerprint]
    db.execute("INSERT INTO delivery_confirmation_operation VALUES(?,?,?,?,?,?)", (*data, digest(data)))


def by_operation(db, scope, operation, fingerprint=None):
    if gds_sources._present(db, "delivery_confirmation_operation"):
        row = db.execute("""SELECT snapshot_id,fingerprint,checksum FROM delivery_confirmation_operation
            WHERE workspace_id=? AND project_id=? AND operation_id=?""", (*scope, operation)).fetchone()
        if row:
            if row[2] != digest([*scope, operation, row[0], row[1]]):
                _invalid()
            if fingerprint is not None and fingerprint != row[1]:
                raise ProjectError("operation_conflict", "That operation is bound to a different decision.")
            return read(db, scope, row[0])[0]["receipt"]


def view(db, scope, state):
    """A read-only selection never becomes an editable root or a credential for another decision."""
    key = state["pins"]["snapshot_id"]
    records = list(history(db, scope))
    selected = next((r for r in records if r["receipt"]["snapshot_id"] == key and "evidence" in r), None)
    current = selected and selected["receipt"]
    owner = dict(history=[r["receipt"] for r in records], current=current, can_confirm=False, reason="snapshot")
    result = dict(generation=state["generation"], workspace_id=scope[0], project_id=scope[1], snapshot_id=key,
                  root_id=state["root_id"], owner=owner, eligible=False, pins={}, members=[], files=[],
                  roots=[], gaps=[], options={}, preflight=dict(status="incomplete", reason="invalid_snapshot"))
    if selected:
        evidence = selected["evidence"]
        binding = evidence["binding"]
        members = binding["members"]
        result.update(root_id=binding["root"], root=next(m for m in members if m["version_id"] == binding["root"]),
                      files=members, members=members, pins=binding["pins"], narrative=binding["narrative"],
                      preflight=evidence["preflight"], combination_id=current["combination_id"],
                      layers={k: v["status"] for k, v in binding["layers"].items()})
        owner.update(decisions=binding["decisions"])
    return result


def references(db, scope, key):
    from .intake import decode_design_text
    snapshot, raw = read(db, scope, key)
    items = {}
    for file in snapshot["files"]:
        if file["encoding"] == "binary" or file["kind"] == "provenance":
            continue
        version = file["version_id"]
        try:
            text, _ = decode_design_text(raw[version])
        except UnicodeError:
            _invalid(version)
        items[version] = dict(file, markdown=text, publication="snapshot", base_revision=file.get("revision",
                              snapshot["receipt"]["revision"]))
    return items
