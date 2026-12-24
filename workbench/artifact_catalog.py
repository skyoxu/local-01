"""Project-wide, verified GDS originals. Browsing never dispatches or adopts (AD-6, ADR-0031, ADR-0035)."""

from base64 import b64decode, b64encode
from hashlib import sha256
import re

from . import artifact_lineage, artifact_names, execution_choice, project_options, kb_service
from .execution_intent import _check_request
from .gds_publications import published_group_ids, timestamped, verified_groups
from .gds_research import reusable_sources
from .gds_sources import _present, _source_id
from .paths import ProjectError


LIST_ROUTE = "/api/projects/artifacts/list"
READ_ROUTE = "/api/projects/artifacts/read"
ROUTES = {LIST_ROUTE, READ_ROUTE}
DOWNLOAD_ROUTE = "/api/projects/artifacts/download"
OPERATOR_ROUTES = {kb_service.ROUTE, DOWNLOAD_ROUTE, "/api/projects/artifacts/mentions"}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _origins(db, scope):
    if not _present(db, "project_chat_turn"):
        return {}
    direct = dict(db.execute(
        "SELECT task_id, thread_id FROM project_chat_turn WHERE workspace_id=? AND project_id=?", scope,
    ))
    if _present(db, "project_chat_design_context"):
        direct.update(dict(db.execute(
            """SELECT design.child_task_id, turn.thread_id FROM project_chat_design_context AS design
               JOIN project_chat_turn AS turn ON design.workspace_id=turn.workspace_id
               AND design.project_id=turn.project_id AND design.main_task_id=turn.task_id
               WHERE design.workspace_id=? AND design.project_id=? AND design.child_task_id IS NOT NULL""", scope,
        )))
    for task, owner in list(direct.items()):
        if owner.startswith("child:"):
            direct[task] = direct.get(owner.removeprefix("child:"), owner)
    return direct


def _signed(db, scope):
    """Only existing, verified frozen originals can carry a signature in this view."""
    signed = set()
    if _present(db, "handoff_confirmation"):
        from .handoff_confirm import frozen_confirmation

        for row in db.execute(
            "SELECT confirmation_id FROM handoff_confirmation WHERE workspace_id=? AND project_id=?", scope,
        ):
            try:
                _, snapshot, originals = frozen_confirmation(db, scope, row["confirmation_id"])
                for item in originals:
                    identity = item["source_id"] if item["kind"] == "native_ux" else snapshot["source"]["id"]
                    signed.add((identity, item["name"], item["sha256"]))
            except (ProjectError, ValueError, KeyError, TypeError):
                continue
    return signed


def _group(db, scope, task, state, thread_id, requested, result, rows):
    workflow = task["workflow_id"]
    published = result["current_revision"]
    current = published and task["base_revision"] == state["revision"] and result.get("source_contract") == 1
    if workflow in project_options.WORKFLOW_OPTIONS:
        window = execution_choice.window(db, scope, task, workflow) if _present(db, "executor_choice_window") else None
        # The selected design may predate the dispatch revision retained in the option window.
        current = published and result.get("source_contract") == 1 and window is not None and execution_choice.current(window, state)
    group = []
    for row, member in zip(rows, result["lineage"]["members"], strict=True):
        name, version, text = row["artifact_name"], row["candidate_id"], row["markdown"]
        item = {key: task[key] for key in ("task_id", "operation_id", "executor", "workflow_id", "source_id",
                                         "base_revision", "result_id")}
        item.update(artifact_id=member["artifact_id"], version_id=version, project_id=scope[1],
                    native_name=name, filename=member["filename"], saved_utc=task["updated_utc"],
                    sha256=row["sha256"], thread_id=thread_id, publication="current" if published else "late",
                    status="candidate" if current else "review", parent=None)
        if "source_contract" not in result:
            item["origin_status"] = "unverified"
        if name == "gdd.md" and published and result.get("source_contract") == 1:
            item["design_id"] = _source_id(scope[1], "generated", version)
        if requested == version:
            item.update(markdown=text, lineage=result["lineage"])
        group.append(item)
    return group


def originals(db, scope, project, requested=None, *, roots=None, reports=None):
    """Rebuild from verified project publications, independent of active thread and event pagination."""
    state = project_options.choices(db, project, scope)
    threads, signed = _origins(db, scope), _signed(db, scope)
    parents = artifact_names.replacement_parents(db, scope)
    items, rejected, edits = artifact_lineage.fixed_originals(db, scope, project, requested, signed)
    used, gdds = set(), {}
    pending = published_group_ids(db, scope)
    for task, result, rows, _ in verified_groups(db, scope):
        if result is None:
            continue
        pending.discard(result["result_id"])
        owner = artifact_names.initial_task(parents, task["task_id"])
        for item in _group(db, scope, task, state, threads.get(owner), requested, result, rows):
            items[item["version_id"]] = item
            if reports is not None and result.get("source_contract") == 1 and item["native_name"] == "domain-research.md":
                reports[item["artifact_id"]] = reusable_sources(result, rows[0]["markdown"])
            if roots is not None:
                roots[item["version_id"]] = result["lineage"]["gdd_version_id"]
            if item["native_name"] == "gdd.md":
                gdds[item["result_id"]] = _source_id(scope[1], "generated", item["version_id"])
            if item["source_id"] and item["status"] == "candidate":
                used.add(item["source_id"])
    rejected += len(pending) + artifact_lineage.resolve_edits(db, scope, items, edits)
    for item in items.values():
        source = gdds.get(item["result_id"])
        if (source or item["version_id"], item["native_name"], item["sha256"]) in signed:
            item["status"] = "signed"
        elif source in used and item["status"] == "candidate":
            item["status"] = "adopted"
    return items, rejected


def exact(items, version):
    if not isinstance(version, str) or not _DIGEST.fullmatch(version) or version not in items:
        raise ProjectError("artifact_unavailable", "Choose a verified version in this project's summary.")
    return items[version]


def require_visible(index, path):
    if index._removed_from_workbench(path):
        raise ProjectError("project_removed", "Select a visible project.")


def _download(items, body):
    from .operation_access import check_write

    check_write()
    exact(items, body["version_id"])
    item = artifact_lineage._selection(items, artifact_lineage.reference(body))
    data = (b64decode(item["original_base64"], validate=True) if item["publication"] == "original"
            else item["markdown"].encode("utf-8"))
    if not data or sha256(data).hexdigest() != item["sha256"]:
        raise ProjectError("artifact_changed", "Reopen a verified, nonempty original.")
    return {"artifact": artifact_lineage.reference(item), "bytes_base64": b64encode(data).decode("ascii")}


def query(store, body, route):
    from .artifact_revisions import history

    from . import artifact_mentions, delivery_frozen, gdd_editions
    if route == kb_service.ROUTE:
        return kb_service.request(store, body)
    if route == artifact_mentions.ROUTE:
        return artifact_mentions.query(store, body)
    fields = {"name", "project_id"}
    if route == READ_ROUTE:
        fields.add("version_id")
    if route == DOWNLOAD_ROUTE:
        fields.update(("filename", "artifact_id", "sha256", "version_id"))
    _check_request(body, fields)
    with store.index.project_observation(store.name, store.project_id) as (db, project, path, _):
        require_visible(store.index, path)
        items, rejected = history(db, store.scope, project, body.get("version_id"))
        result = {"workspace_id": store.workspace_id, "project_id": store.project_id}
        if route == DOWNLOAD_ROUTE:
            return {**result, **_download(items, body)}
        delivery_frozen.mark_signed(db, store.scope, items)
        for key, (edition, head) in gdd_editions.editions(items).items():
            items[key].update(edition_id=edition, edition_head=head)
        if route == READ_ROUTE:
            item = exact(items, body["version_id"])
            item["lineage"] = artifact_lineage.inspect(db, store.scope, items, item)
            return {**result, "artifact": item}
        ordered = sorted(items.values(), key=lambda item: (item["saved_utc"] or "", item["version_id"]), reverse=True)
        from .working_versions import versions
        return {**result, "artifacts": ordered, "unverified_count": rejected,
                "versions": versions(db, store.scope, items)}
