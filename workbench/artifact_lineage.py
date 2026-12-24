"""Bind scoped group receipts and fixed originals to immutable member versions (AD-6, ADR-0011, ADR-0031, ADR-0035)."""

from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256

from .execution_intent import _check_request, _json, _operation
from .gds_sources import _present, eligible_edits, fixed_snapshots
from .paths import ProjectError


REUSE_ROUTE = "/api/projects/artifacts/reuse"
_REFERENCE = ("artifact_id", "version_id", "filename", "sha256")
_MATERIALS = {"brief.md", "domain-research.md"}


def fixed_member(source, doc):
    identity = sha256(f"fixed/{source}/{doc.name}".encode("utf-8")).hexdigest()
    version = sha256(f"{identity}/{doc.sha256}".encode("ascii")).hexdigest()
    return {"artifact_id": identity, "version_id": version, "group_id": source,
            "native_name": doc.name, "filename": doc.name, "sha256": doc.sha256}


def manifest(scope, task, members, sources, gdd_version_id):
    return {"project_id": scope[1], "group_id": task["result_id"], "task_id": task["task_id"],
            "workflow_id": task["workflow_id"], "saved_utc": task["updated_utc"],
            "members": members, "sources": sources, "gdd_version_id": gdd_version_id}


def check_manifest(db, scope, result, expected):
    """Only pre-contract receipts may project from the original task and candidate evidence alone."""
    saved = None
    if _present(db, "artifact_group"):
        saved = db.execute(
            "SELECT manifest FROM artifact_group WHERE workspace_id=? AND project_id=? AND result_id=?",
            (*scope, result["result_id"]),
        ).fetchone()
    if "lineage_version" not in result and saved is None:
        return
    version = result.get("lineage_version")
    if type(version) is not int or version not in (1, 2) or saved is None:
        raise ValueError("Missing or unsupported publication manifest.")
    if version == 2:
        # A downgrade can retire evidence. A late publication can never gain eligibility on reread.
        if not result["current_revision"] and saved["manifest"] == _json({**expected, "published_current": True}):
            return
        expected = {**expected, "published_current": result["current_revision"]}
    if saved["manifest"] != _json(expected):
        raise ValueError("The saved publication and original members differ.")


def save_manifest(db, scope, result):
    db.execute(
        """CREATE TABLE IF NOT EXISTS artifact_group (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, result_id TEXT NOT NULL, manifest TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, result_id))"""
    )
    sealed = {**result["lineage"], "published_current": result["current_revision"]}
    db.execute("INSERT INTO artifact_group VALUES (?, ?, ?, ?)", (*scope, result["result_id"], _json(sealed)))


def revision_lineage(item, parent, root):
    """A draft retains historical GDD context, but only its direct parent supplies the revision."""
    def ref(entry):
        return {field: entry[field] for field in ("artifact_id", "version_id", "native_name", "filename", "sha256")} | {
            "group_id": entry["result_id"],
        }

    return {"group_id": None, "members": [ref(item)], "sources": [ref(parent)],
            "gdd_version_id": root}


def _edit_binding(project_id, source, revision, members):
    return _json({"project_id": project_id, "source_id": source, "revision": revision, "members": members})


def validation_digest(project_id, source, revision, members):
    """Bind the preview to all fixed member identities, names, raw digests and versions."""
    value = _edit_binding(project_id, source, revision, members)
    return sha256(value.encode("utf-8")).hexdigest()


def edit_manifest(db, scope, previous):
    """Freeze the direct parent inside the same transaction as the accepted TXT."""
    from .gds_publications import verified_groups
    from .gds_sources import select_design_input

    source, revision = previous["id"], previous["revision"]
    if previous["kind"] == "generated":
        from .gds_sources import manual_drafts
        published = {}
        for task, result, _, group in verified_groups(db, scope, gdd_only=True, originals=published):
            if group[0] == source and task["base_revision"] == revision:
                members = sorted(result["lineage"]["members"], key=lambda item: item["native_name"] != "gdd.md")
                break
        else:
            for key, item, _, members in manual_drafts(db, scope, published):
                if key == source and revision == item["base_revision"]:
                    break
            else:
                raise ProjectError("gdd_edit_source_mismatch", "Select a verified design group before editing.")
    else:
        documents = select_design_input(db, scope[1], revision, source, scope[0])
        members = [fixed_member(source, document) for document in documents]
    return _edit_binding(scope[1], source, revision, members)


def verified_edit_parent(db, scope, row, *, legacy_returns):
    """Do not promote an old anchor or a selectable but unbound parent into a successor."""
    from .mechanics_revisions import predecessor
    from .gds_sources import design_edit_inputs

    source, base = row["edit_source_id"], row["base_revision"]
    contract, saved = row["lineage_version"], row["edit_manifest"]
    if row["revision"] != base + 1:
        return None
    if legacy_returns and contract is None and saved is None:
        if source is not None:
            return predecessor(db, scope, base, source)
        accepted, _ = design_edit_inputs(db, scope[1], scope[0], base)
        return accepted[0] if len(accepted) == 1 else None
    if contract == 1 and source is not None and saved is not None:
        previous = predecessor(db, scope, base, source)
        if saved == edit_manifest(db, scope, previous):
            return previous
    return None


def fixed_originals(db, scope, project, requested, signed):
    """Never infer a brief, date or creating task from an existing file's name or timestamp."""
    items, edits, rejected = {}, {}, 0
    recovered = False
    for info, documents, saved, operation, edit in fixed_snapshots(db, scope[1]):
        if info["kind"] == "recovered":
            recovered = True
        if not documents:
            rejected += 1
            continue
        source = info["id"]
        members = [fixed_member(source, entry) for entry in documents]
        for position, doc in enumerate(documents):
            ref = members[position]
            version = ref["version_id"]
            item = {
                "artifact_id": ref["artifact_id"], "version_id": version, "project_id": scope[1],
                "native_name": doc.name, "filename": doc.name, "encoding": doc.encoding,
                "saved_utc": saved, "sha256": doc.sha256, "thread_id": None, "task_id": None,
                "operation_id": operation, "result_id": source, "workflow_id": info["kind"],
                "executor": None, "source_id": None, "base_revision": info["revision"],
                "publication": "original", "origin_status": "unverified", "parent": None,
                "status": "signed" if (source, doc.name, doc.sha256) in signed else "review",
                "design_id": source if position == 0 else None,
            }
            if requested == version:
                item["lineage"] = {"group_id": source, "members": members, "sources": [],
                                   "gdd_version_id": members[0]["version_id"]}
                if position == 0:
                    item["lineage"]["validation_sha256"] = validation_digest(scope[1], source, info["revision"], members)
                item.update(markdown=doc.text, original_base64=b64encode(doc.original).decode("ascii"),
                            text_sha256=sha256(doc.text.encode("utf-8")).hexdigest())
            items[version] = item
            if edit is not None:
                edits[version] = edit
    if project["design_source"] and not recovered:
        rejected += 1
    return items, rejected, edits


def resolve_edits(db, scope, items, edits):
    """A recorded TXT edit points only to its own predecessor and that predecessor's group."""
    if not edits:
        return 0
    parents = {item["design_id"]: item for item in items.values() if item.get("design_id")}
    if any(source not in parents for source, _, _ in edits.values()):
        from .gds_sources import manual_drafts
        originals = {i["version_id"]: i for i in parents.values() if i["publication"] == "current"}
        for source, item, _, _ in manual_drafts(db, scope, originals):
            parents[source] = item
    inputs = sorted(({"id": key, "revision": item["base_revision"],
                      "kind": item["workflow_id"] if item["publication"] == "original" else "generated"}
                     for key, item in parents.items()), key=lambda entry: entry["revision"])
    rejected = 0
    for version, (source, contract, saved) in edits.items():
        child = items[version]
        accepted, generated = eligible_edits(db, inputs, child["base_revision"] - 1)
        verified = False
        if contract == 1 and any(candidate["id"] == source for candidate in (*accepted, *generated)):
            parent = parents[source]
            group = parent["result_id"]
            # A manually saved version has no native companion group, even if its parent does.
            members = [parent] if group is None else [i for i in items.values() if i["result_id"] == group]
            members.sort(key=lambda entry: entry["version_id"] != parent["version_id"])
            refs = [{**reference(i), "native_name": i["native_name"], "group_id": group} for i in members]
            verified = saved == _edit_binding(child["project_id"], source, parent["base_revision"], refs)
        if not verified:
            rejected += 1
            if "lineage" in child:
                child["lineage"]["unverified_count"] = 1
            continue
        child["source_id"] = source
        if "lineage" in child:
            child["lineage"]["sources"] = refs
    return rejected


def reference(item):
    return {key: item[key] for key in _REFERENCE}


def _verified_base(item, items):
    # Revision history already validates each parent and publication in append order.
    while item["parent"]:
        item = items[item["parent"]["version_id"]]
    return (item["publication"] == "current" or item.get("detached") is True) and item.get("origin_status") != "unverified"


def _target(item, items):
    if item["publication"] == "original":
        return bool(item.get("design_id"))
    return item["native_name"] == "gdd.md" and _verified_base(item, items)


def _material(item, items):
    return (item["native_name"] in _MATERIALS and item.get("origin_status") != "unverified"
            and _verified_base(item, items))


def _receipt(scope, target, source, operation, saved):
    identity = sha256(_json([*scope, target, source, operation, saved]).encode("utf-8")).hexdigest()
    return {"operation_id": operation, "target": target, "source": source,
            "verified_utc": saved, "relation_id": identity}


def _check_link(scope, items, row):
    target = items.get(row["target_id"])
    source = items.get(row["source_id"])
    if target and source and _target(target, items) and _material(source, items):
        result = _receipt(scope, reference(target), reference(source), row["operation_id"], row["verified_utc"])
        if row["receipt"] == _json(result):
            return result
    raise ProjectError("artifact_link_unverified", "The recorded reuse could not be verified. Check both originals.")


def inspect(db, scope, items, item):
    """Follow this exact target only. A shared brief never expands to its other descendants."""
    links, rejected = [], item["lineage"].get("unverified_count", 0)
    occupied = set()
    if _present(db, "artifact_reuse"):
        for row in db.execute(
            """SELECT * FROM artifact_reuse WHERE workspace_id=? AND project_id=? AND target_id=?
               ORDER BY rowid""", (*scope, item["version_id"]),
        ):
            occupied.add(row["source_id"])
            try:
                links.append(_check_link(scope, items, row))
            except ProjectError:
                rejected += 1
    eligible = _target(item, items)
    choices = [other["version_id"] for other in items.values()
               if eligible and other["version_id"] not in occupied and _material(other, items)
               and _local_material(item, other, items)]
    return {**item["lineage"], "reuses": links, "unverified_count": rejected,
            "can_reuse": eligible, "choices": choices}


def _local_material(target, source, items):
    from .working_versions import heads

    owner = target.get("thread_id")
    if not owner:
        return source["native_name"] == "domain-research.md" or not source.get("thread_id")
    current = heads(items, owner)
    return (target["version_id"] == current["gdd"]
            and (source["native_name"] == "domain-research.md" or source["version_id"] == current["brief"]))


def _selection(items, supplied):
    if not isinstance(supplied, dict) or supplied.keys() != set(_REFERENCE) or any(
        not isinstance(value, str) or not value.strip() for value in supplied.values()
    ):
        raise ProjectError("artifact_target_required", "Select a specific design and source version.")
    item = items.get(supplied["version_id"])
    if not item or reference(item) != supplied:
        raise ProjectError("artifact_changed", "Reopen the verified versions of the design and material.")
    return item


def _insert(db, scope, receipt):
    db.execute(
        """CREATE TABLE IF NOT EXISTS artifact_reuse (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, target_id TEXT NOT NULL, source_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, verified_utc TEXT NOT NULL, receipt TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, target_id, source_id),
           UNIQUE (workspace_id, project_id, operation_id))"""
    )
    db.execute(
        "INSERT INTO artifact_reuse VALUES (?, ?, ?, ?, ?, ?, ?)",
        (*scope, receipt["target"]["version_id"], receipt["source"]["version_id"],
         receipt["operation_id"], receipt["verified_utc"], _json(receipt)),
    )


def _previous(db, scope, operation):
    if _present(db, "artifact_reuse"):
        return db.execute(
            "SELECT * FROM artifact_reuse WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*scope, operation),
        ).fetchone()


def reuse(store, body):
    """Append a creator-verified, exact-version association. No promotion or delivery state changes."""
    from .artifact_catalog import require_visible
    from .artifact_revisions import history

    from . import operation_access
    from .conversation_state import _validate_thread

    _check_request(body, {"name", "project_id", "operation_id", "target", "source", "verified"}, {"thread_id"})
    operation = _operation(body)
    if body["verified"] is not True:
        raise ProjectError("artifact_confirmation_required", "Verify applicability before adding a source.")
    scope = store.scope
    with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
        require_visible(store.index, path)
        items, _ = history(db, scope, project)
        target, source = (_selection(items, body[key]) for key in ("target", "source"))
        if not _target(target, items) or not _material(source, items):
            raise ProjectError("artifact_link_denied", "Choose a design and a verified brief or research version.")
        # ADR-0055. Browser confirmation is scoped to both exact heads of the open conversation.
        pair = "thread_id" in body or (operation_access.browser_action() and source["native_name"] == "brief.md")
        if pair:
            thread = body.get("thread_id")
            if (not thread or target["native_name"] != "gdd.md" or source["native_name"] != "brief.md"
                    or target.get("thread_id") != thread or source.get("thread_id") != thread
                    or not _local_material(target, source, items)):
                raise ProjectError("artifact_link_denied", "Reopen the current brief and GDD in this conversation.")
            _validate_thread(db, scope, thread)
        response = {"workspace_id": scope[0], "project_id": scope[1]}
        prior = _previous(db, scope, operation)
        if prior is not None:
            verified = _check_link(scope, items, prior)
            if verified["target"] != body["target"] or verified["source"] != body["source"]:
                raise ProjectError("operation_conflict", "This operation belongs to another association.")
            return {**response, "receipt": verified}
        if pair:
            from .working_versions import _confirmed_pair
            if _confirmed_pair(db, scope, items, target, source["version_id"], None):
                raise ProjectError("artifact_already_linked", "The exact association already exists.")
        elif not _local_material(target, source, items):
            raise ProjectError("artifact_link_denied", "Choose current material from this conversation.")
        if _present(db, "artifact_reuse"):
            existing = db.execute(
                "SELECT * FROM artifact_reuse WHERE workspace_id=? AND project_id=? AND target_id=? AND source_id=?",
                (*scope, target["version_id"], source["version_id"]),
            ).fetchone()
            if existing is not None:
                _check_link(scope, items, existing)
                raise ProjectError("artifact_already_linked", "The exact association already exists.")
        receipt = _receipt(scope, reference(target), reference(source), operation, datetime.now(timezone.utc).isoformat())
        _insert(db, scope, receipt)
        saved = _previous(db, scope, operation)
        if saved is None or _check_link(scope, items, saved) != receipt:
            raise ProjectError("artifact_link_unverified", "Could not verify the saved association.")
        return {**response, "receipt": receipt}
