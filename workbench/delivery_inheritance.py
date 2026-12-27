"""Verified working-GDD origins, without moving decisions across revisions. ADR-0031/35/52."""

from . import artifact_mentions, design_portfolio, gdd_editions, gds_sources
from .paths import ProjectError


def prior(items, root):
    """Current heads only. Prefer a verified direct ancestor over an unrelated edit on an old head."""
    versions = gdd_editions.editions(items)
    key = root["version_id"]
    if key not in versions or versions[key][1] != key:
        return []
    edition = versions[key][0]
    seen, ordered = {key}, []
    candidates = sorted((items[k] for k, (e, _) in versions.items() if e == edition and k != key),
                        key=lambda i: (i["base_revision"], i["saved_utc"] or ""), reverse=True)
    item = root
    while True:
        parent = (item.get("parent") or {}).get("version_id")
        if not parent or parent in seen or versions.get(parent) != (edition, key):
            break
        item = items[parent]
        ordered.append(item)
        seen.add(parent)
    # A native re-publication in the same conversation may have no manual parent edge.
    for item in candidates:
        same_thread = root.get("thread_id") and item.get("thread_id") == root["thread_id"]
        if item["version_id"] not in seen and (item["publication"] == "current" or same_thread):
            ordered.append(item)
    return ordered


def proof(scope, root, origin, groups, edition):
    key = origin["version_id"]
    members = (groups.get(origin["result_id"]) or {}).get("members")
    if not members:
        members = [{**{k: origin[k] for k in ("artifact_id", "version_id", "filename", "native_name", "sha256")},
                    "group_id": origin["result_id"]}]
    return dict(edition=edition, target=root["version_id"], origin=key,
                source_id=artifact_mentions._design(scope, origin), revision=origin["base_revision"], members=members)


def earlier_pairs(db, scope, origin):
    source = artifact_mentions._design(scope, origin)
    try:
        documents = gds_sources.select_design_input(db, scope[1], origin["base_revision"], source, scope[0])
    except ProjectError as exc:
        if exc.code != "gds_source_mismatch":
            raise
        return {}
    if documents[0].sha256 != origin["sha256"]:
        return {}
    ref = dict(source_id=source, revision=origin["base_revision"], filename=documents[0].name, sha256=origin["sha256"])
    data = design_portfolio.bound_evidence(db, scope, ref, documents)
    return {p["result_id"]: p for p in data["ux_options"]}


def inherit(db, scope, items, root, groups, choices, pairs, narrative, branch):
    earlier = prior(items, root)
    if not earlier:
        return
    edition = gdd_editions.editions(items)[root["version_id"]][0]
    found = {(k, op["brief"]) for k in ("ux", "narrative") for op in choices[k].values()}
    for origin in earlier:
        key = origin["version_id"]
        sources = [(k, g) for k, g in groups.items() if g["gdd_version_id"] == key]
        if not sources:
            continue
        trace = proof(scope, root, origin, groups, edition)
        if not root["result_id"] and origin["result_id"] and "supporting" not in choices:
            group = groups.get(origin["result_id"], {})
            briefs = [r["version_id"] for r in group.get("sources", []) if r["native_name"] == "brief.md"]
            refs = [dict(m, revision=origin["base_revision"]) for m in trace["members"]
                    if m["native_name"] in ("epics.md", "decision-log.md")]
            if refs and len(briefs) == 1 and briefs[0] in choices["brief"]:
                gid = origin["result_id"]
                choices["supporting"] = {gid: dict(id=gid, files=refs, brief=briefs[0], inheritance=trace)}
        acquired = set()
        old_pairs = None
        for group, lineage in sources:
            workflow = lineage["workflow_id"]
            if workflow not in ("gds-create-narrative", "gds-ux"):
                continue
            kind = "ux" if workflow == "gds-ux" else "narrative"
            if kind == "narrative" and narrative["choice"] != "enabled":
                continue
            option = branch(group, lineage, origin)
            if not option or (kind, option["brief"]) in found:
                continue
            if kind == "ux":
                if old_pairs is None:
                    old_pairs = earlier_pairs(db, scope, origin)
                if group not in old_pairs:
                    continue
                pairs[group] = old_pairs[group]
            choices[kind][group] = dict(option, inheritance=trace)
            acquired.add((kind, option["brief"]))
        found.update(acquired)


def preferred(db, scope, kind, allowed, items, root):
    """Restore the prior explicit group only if it remains a verified option."""
    from .delivery_selection import _read
    if not allowed or not all("inheritance" in op for op in allowed.values()):
        return None
    for ancestor in prior(items, root):
        saved = _read(db, scope, target=ancestor["version_id"])
        if not saved:
            continue
        pin = saved["pins"].get(kind)
        if pin and pin["id"] in allowed and pin["files"] == allowed[pin["id"]]["files"]:
            return allowed[pin["id"]]
        break
    return None
