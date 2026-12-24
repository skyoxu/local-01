"""Exact, one-way publication edges for delivery (AD-6/10/11, ADR-0031/32/35)."""

from hashlib import sha256
import json

from . import artifact_catalog, artifact_lineage, artifact_mentions, gds_execution_state, gds_sources
from .paths import ProjectError


def roots(scope, items):
    return {k: item for k, item in items.items()
            if artifact_mentions._design(scope, item) and artifact_lineage._target(item, items)}


def member(item):
    return {**artifact_lineage.reference(item), "native_name": item["native_name"],
            "group_id": item["result_id"], "revision": item["base_revision"]}


def _links(db, scope, items, target):
    if not gds_sources._present(db, "artifact_reuse"):
        return
    for row in db.execute("SELECT * FROM artifact_reuse WHERE workspace_id=? AND project_id=? AND target_id=?",
                          (*scope, target)):
        try:
            link = artifact_lineage._check_link(scope, items, row)
        except ProjectError:
            yield None, row["source_id"]
        else:
            yield link, row["source_id"]


def _ancestors(items, item):
    while item:
        yield item
        item = items.get((item["parent"] or {}).get("version_id"))


def is_brief(db, scope, items, key):
    """Classify a broken alternative without treating it as evidence or guessing from its filename."""
    if key in items:
        return items[key]["native_name"] == "brief.md"
    if not all(gds_sources._present(db, name) for name in ("executor_task", "executor_gds")):
        return False
    for task, operation in db.execute("""SELECT task_id, operation_id FROM executor_task
            JOIN executor_gds USING (workspace_id, project_id, task_id)
            WHERE workspace_id=? AND project_id=? AND workflow_id='gds-create-game-brief'""", scope):
        if gds_execution_state.candidate_identity(scope, task, operation, "brief.md") == key:
            return True
    return False


def _inputs(db, scope, items, root, groups):
    # Manual text revisions inherit the specific input chain, never their parent's other children.
    briefs, reports, invalid = {}, {}, set()
    for ancestor in _ancestors(items, root):
        key = ancestor["version_id"]
        if ancestor.get("copy_brief"):
            briefs[ancestor["copy_brief"]] = {}
        lineage = groups.get(ancestor["result_id"], {})
        for ref in lineage.get("sources", []):
            if ref["native_name"] == "brief.md" and ref["version_id"] in items:
                briefs[ref["version_id"]] = {"publication": lineage["group_id"]}
        # A manual revision proves the original publication inputs, not the parent's mutable reuse list.
        if ancestor is not root:
            continue
        for link, version in _links(db, scope, items, key):
            if link is None:
                invalid.add(version)
            elif items[version]["native_name"] == "brief.md":
                briefs.setdefault(version, {"relation_id": link["relation_id"]})
            else:
                reports[version] = {"relation_id": link["relation_id"]}
    if root.get("thread_id"):
        from .working_versions import heads
        active = heads(items, root["thread_id"])["brief"]
        briefs = {k: v for k, v in briefs.items() if k == active}
    return briefs, reports, sorted(invalid)


def _dependencies(items, groups, brief):
    pending, seen, result = [brief], set(), {}
    while pending:
        candidate = pending.pop()
        if candidate in seen:
            continue
        seen.add(candidate)
        for origin in _ancestors(items, items[candidate]):
            for ref in groups.get(origin["result_id"], {}).get("sources", []):
                key = ref["version_id"]
                if ref["native_name"] in ("brief.md", "domain-research.md"):
                    result[key] = member(items[key])
                    if ref["native_name"] == "brief.md":
                        pending.append(key)
    return result


def _groups(db, scope):
    return {task["result_id"]: result["lineage"] for task, result, _, _ in artifact_catalog.verified_groups(db, scope)
              if result and result["current_revision"] and result.get("source_contract") == 1}


def _briefs(items, groups, briefs):
    choices = {}
    for key, edge in briefs.items():
        dependencies = _dependencies(items, groups, key)
        choices[key] = dict(id=key, files=[member(items[key]), *dependencies.values()], **edge)
    return choices


def brief_choices(db, scope, items, root):
    groups = _groups(db, scope)
    briefs, _, _ = _inputs(db, scope, items, root, groups)
    return _briefs(items, groups, briefs)


def provenance(db, scope, items, root):
    """Follow only verified publication inputs, never siblings by filename, reuse or newer drafts."""
    if not root["result_id"] or root["workflow_id"] != "gds-gdd" or not root.get("source_id"):
        return []
    groups, origins, pending = _groups(db, scope), {}, [root["result_id"]]
    while pending:
        lineage = groups[pending.pop()]
        for source in lineage["sources"]:
            key = source["version_id"]
            if "source_id" not in source or key in origins:
                continue
            item = items[key]
            origins[key] = dict(member(item), provenance=True)
            if item["result_id"] in groups:
                pending.append(item["result_id"])
    return list(origins.values())


def graph(db, scope, items, root, portfolio, narrative):
    """Return file options and their exact prerequisites. Never traverse a reverse source edge."""
    groups = _groups(db, scope)
    briefs, reports, invalid = _inputs(db, scope, items, root, groups)
    fixed = {root["version_id"]: member(root)}
    if root["result_id"]:
        fixed.update((k, member(i)) for k, i in items.items() if i["result_id"] == root["result_id"])
    fixed.update((k, {**member(items[k]), **edge}) for k, edge in reports.items())
    choices = {"brief": {}, "narrative": {}, "ux": {}}
    choices["brief"] = _briefs(items, groups, briefs)
    pairs = {pair["result_id"]: pair for pair in portfolio["ux_options"]}
    from .delivery_inheritance import inherit

    def branch(group, lineage, origin):
        files = [items[i["version_id"]] for i in lineage["members"]]
        if root.get("thread_id") and any(f.get("thread_id") != root["thread_id"] for f in files):
            return None
        identity = artifact_mentions._design(scope, origin)
        if not identity or any(f["source_id"] != identity or f["base_revision"] != origin["base_revision"]
                               or f.get("origin_status") == "unverified" for f in files):
            return None
        if lineage["workflow_id"] == "gds-create-narrative" and files[0]["status"] == "review":
            return None
        state = gds_execution_state.read(db, scope, lineage["task_id"])
        binding = json.loads(state["checkpoint"]).get("branch_input", {})
        brief = binding.get("brief", {}).get("version_id")
        if not brief or brief not in briefs:
            return None
        return dict(id=group, files=[member(i) for i in files], brief=brief)

    for group, lineage in groups.items():
        workflow = lineage["workflow_id"]
        if workflow not in ("gds-create-narrative", "gds-ux") or lineage["gdd_version_id"] != root["version_id"]:
            continue
        kind = "ux" if workflow == "gds-ux" else "narrative"
        if (kind == "ux" and group not in pairs) or (kind == "narrative" and narrative["choice"] != "enabled"):
            continue
        option = branch(group, lineage, root)
        if option:
            choices[kind][group] = option
    inherit(db, scope, items, root, groups, choices, pairs, narrative, branch)
    return fixed, choices, pairs, invalid


def incomplete_pairs(db, scope, root, brief):
    """Diagnose only original UX receipts in this exact branch. Never add rejected groups to the catalog."""
    from . import gds_publications
    from .design_projection import _object, _result_id

    if not all(gds_sources._present(db, name) for name in (*gds_publications._TABLES, "executor_event")):
        return
    source = artifact_mentions._design(scope, root)
    for task in gds_publications._tasks(db, scope):
        if (task["workflow_id"] != "gds-ux" or task["source_id"] != source
                or task["base_revision"] != root["base_revision"] or task["result_id"] != _result_id(task)):
            continue
        try:
            result = json.loads(task["payload"], object_pairs_hook=_object)
            state = gds_execution_state.read(db, scope, task["task_id"])
            point = json.loads(state["checkpoint"], object_pairs_hook=_object)
            gds_execution_state.verify_dispatch(db, scope, state, point)
            branch = point["branch_input"]
            if (result["current_revision"] is not True or result["result_id"] != task["result_id"]
                    or branch["members"][0]["version_id"] != root["version_id"]
                    or branch["brief"]["version_id"] != brief["id"]
                    or branch["brief"]["sha256"] != brief["files"][0]["sha256"]):
                continue
            files = [dict(native_name=r["name"], version_id=r["id"], sha256=r["sha256"])
                     for r in result["candidate_refs"]]
            if sorted(f["native_name"] for f in files) != ["DESIGN.md", "EXPERIENCE.md"] or any(
                    f["version_id"] != gds_execution_state.candidate_identity(
                        scope, task["task_id"], task["operation_id"], f["native_name"]) for f in files):
                continue
            missing = damaged_pair(db, scope, {"files": files})
        except (ProjectError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            continue
        if missing:
            yield task["result_id"], missing


def damaged_pair(db, scope, pin):
    """Diagnose a lost selected group using its stored expectations. Never offer these rows as choices."""
    if not gds_sources._present(db, "executor_gds_candidate"):
        return ["DESIGN.md", "EXPERIENCE.md"]
    missing = []
    for ref in pin["files"]:
        row = db.execute("""SELECT artifact_name, markdown, sha256 FROM executor_gds_candidate
            WHERE workspace_id=? AND project_id=? AND candidate_id=?""", (*scope, ref["version_id"])).fetchone()
        if (not row or row[0] != ref["native_name"] or row[2] != ref["sha256"]
                or not isinstance(row[1], str) or sha256(row[1].encode()).hexdigest() != ref["sha256"]):
            missing.append(ref["native_name"])
    return missing
