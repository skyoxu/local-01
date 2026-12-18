"""Offline verification of frozen branch origins. ADR-0032/35/52."""

from . import handoff_reader as reader
from .gds_sources import _source_id
from .handoff_package import PORTFOLIO


def _require(valid, path, message):
    if not valid:
        raise reader._invalid(f"{path}: {message}.", path=path)


def verified(receipt, binding, files):
    """Only the specific signed branch can use historical source descriptors."""
    pins = binding["pins"]
    origins = {}
    edition = None
    for kind in ("ux", "narrative", "supporting"):
        pin = pins.get(kind, {})
        if "inheritance" not in pin and kind != "supporting":
            continue
        if not pin:
            continue
        trace = pin["inheritance"]
        edition = edition or trace["edition"]
        key = trace["origin"]
        refs = {m["version_id"]: m for m in trace["members"]}
        _require(reader._matches(reader._SHA256, edition) and trace["edition"] == edition
                 and trace["target"] == receipt["root_id"] != key and key in refs
                 and trace["source_id"] == _source_id(receipt["project_id"], "generated", key)
                 and refs[key]["native_name"] == "gdd.md" and len(refs) == len(trace["members"])
                 and pin["brief"] == pins["brief"]["id"], PORTFOLIO, "invalid inherited branch")
        _require(all(all(files[k].get(f) == v for f, v in ref.items())
                     for k, ref in refs.items() if k in files), PORTFOLIO, "conflicting historical origin")
        if kind == "supporting":
            expected = [dict(m, revision=trace["revision"]) for m in trace["members"]
                        if m["native_name"] in ("epics.md", "decision-log.md")]
            _require(pin["files"] == expected and expected and all(
                f in binding["members"] and f["group_id"] == pin["id"] and
                files[f["version_id"]]["lineage"]["members"] == trace["members"] and
                files[f["version_id"]]["lineage"]["gdd_version_id"] == key and
                files[f["version_id"]]["workflow_id"] == "gds-gdd" for f in expected),
                PORTFOLIO, "invalid working draft materials")
        else:
            origins[pin["id"]] = refs
    return origins


def branch(receipt, files, pin, workflow, ux, origins):
    trace = pin.get("inheritance", {})
    root = trace.get("origin", receipt["root_id"])
    source = trace.get("source_id", receipt["source"]["id"])
    revision = trace.get("revision", receipt["revision"])
    group = [files[ref["version_id"]] for ref in pin["files"]]
    _require(group and len(group) == len({f["version_id"] for f in group}), PORTFOLIO, "empty or duplicate branch")
    lineage = group[0]["lineage"]
    fields = ("version_id","filename","native_name","artifact_id","sha256","group_id")
    members = [{k:item[k] for k in fields} for item in group]
    _require(lineage["members"] == members and lineage["workflow_id"] == workflow and
             all(f["lineage"] == lineage and f["workflow_id"] == workflow and f["group_id"] == pin["id"]
                 and f["source_id"] == source and f["revision"] == revision
                 for f in group), group[0]["filename"], "wrong branch publication")
    sources = lineage["sources"]
    _require(lineage["gdd_version_id"] == root and sources and sources[0]["version_id"] == root,
             group[0]["filename"], "wrong branch root")
    parent = trace["members"] if trace else files[root]["lineage"]["members"]
    _require(len(sources) == len(parent) and {s["version_id"] for s in sources} == {m["version_id"] for m in parent}
             and all(s.get("source_id") and all(s.get(k) == origins[s["version_id"]][k] for k in fields)
                     for s in sources), group[0]["filename"], "incomplete branch sources")
    if workflow == "gds-ux":
        source_files = [dict(name=s["native_name"], source_id=s["source_id"], sha256=s["sha256"]) for s in sources]
        _require(ux["task_id"] == lineage["task_id"] and ux["source"]["files"] == source_files,
                 PORTFOLIO, "wrong UX source references")
