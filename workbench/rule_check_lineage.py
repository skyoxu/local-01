"""Carry verified rule evidence across an accepted edit by comparing exact dependencies (AD-1, AD-4)."""

from collections import Counter
import json

from .execution_intent import _json
from .gds_sources import current_design_inputs
from .rule_check_documents import reference_target


def _exists(connection, table):
    return connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,)).fetchone()


def check_history(connection, scope, source):
    if not _exists(connection, "local_gdd_check"):
        return []
    return [json.loads(row["payload"]) for row in connection.execute(
        """SELECT payload FROM local_gdd_check WHERE workspace_id=? AND project_id=?
           AND source_id IS ? AND source_revision IS ? ORDER BY sequence DESC""",
        (*scope, source["id"] if source else None, source["revision"] if source else None),
    )]


def current_record(connection, scope, source):
    if _exists(connection, "local_gdd_check"):
        direct = connection.execute(
            """SELECT payload FROM local_gdd_check WHERE workspace_id=? AND project_id=?
               AND source_id IS ? AND source_revision IS ? ORDER BY sequence DESC LIMIT 1""",
            (*scope, source["id"] if source else None, source["revision"] if source else None),
        ).fetchone()
        if direct is not None:
            return json.loads(direct["payload"])
    if source is not None and _exists(connection, "local_gdd_check_edit"):
        carried = connection.execute(
            """SELECT payload FROM local_gdd_check_edit WHERE workspace_id=? AND project_id=?
               AND source_id=? AND source_revision=?""", (*scope, source["id"], source["revision"]),
        ).fetchone()
        if carried is not None:
            return json.loads(carried["payload"])
    return None


def reconcile(connection, scope, project_path, predecessor, project_revision, load_source, evaluate):
    """Bind evidence to the exact accepted successor in the existing intake transaction."""
    if predecessor is None or scope[0] is None:
        return
    previous = current_record(connection, scope, predecessor)
    if previous is None:
        return
    selected = next((item for item in current_design_inputs(connection, scope[1], scope[0])
                     if item["kind"] == "intake" and item["revision"] == project_revision), None)
    if selected is None:
        return
    inputs, successor = load_source(connection, scope, {
        "source_id": selected["id"], "source_revision": selected["revision"],
    })
    fresh = evaluate(project_path, successor, inputs)
    from .save_evidence import layer_rules
    payload = {"rule_versions": layer_rules(), "workspace_id": scope[0], "project_id": scope[1], "project_revision": project_revision,
               "source": successor, "layers": compare(previous, successor, fresh, edited=True)}
    connection.execute(
        """CREATE TABLE IF NOT EXISTS local_gdd_check_edit (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, source_id TEXT NOT NULL,
           source_revision INTEGER NOT NULL, payload TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, source_id, source_revision))"""
    )
    connection.execute("INSERT INTO local_gdd_check_edit VALUES (?, ?, ?, ?, ?)",
                       (*scope, successor["id"], successor["revision"], _json(payload)))


def _semantic(item, primary):
    if isinstance(item, list):
        return [_semantic(value, primary) for value in item]
    if not isinstance(item, dict):
        return item
    if {"source_id", "name", "sha256"} <= item.keys():
        name = "$primary" if item["name"] == primary else item["name"]
        if "excerpt" in item:
            # Preserve the exact quotation and dependency document, remap its locator to the successor.
            return (name, item["excerpt"])
        return (name, None if name == "$primary" else item["sha256"])
    value = {key: _semantic(val, primary) for key, val in item.items()
             if key not in {"evidence_origin", "observed_status", "observed_reason"}}
    for field in ("status", "reason"):
        if "observed_" + field in item:
            value[field] = item["observed_" + field]
    return value


def _key(item, primary):
    return _json(_semantic(item, primary))


def _origin(previous):
    return {"result_id": previous["result_id"], "source": previous["source"],
            "project_revision": previous["project_revision"], "checked_utc": previous["checked_utc"]}


def _stale(item, reason=None):
    result = {**item, "observed_status": item["status"], "status": "stale"}
    if reason:
        result.update(observed_reason=item["reason"], reason=reason)
    return result


def _finding_keys(layer, primary):
    digests = {item["name"].lower(): item["sha256"]
               for item in layer.get("documents", ()) if item["name"] != primary}
    keys = []
    for item in layer["findings"]:
        digest = None
        if digests and item.get("code") == "resolved_reference":
            name, _, _ = reference_target(item["sources"][0]["name"], item["target"])
            if name is not None:
                digest = digests.get(name.lower())
        keys.append((_key(item, primary), digest))
    return keys


def _compare_findings(old, new, old_name, new_name, origin):
    old_keys = _finding_keys(old, old_name)
    new_keys = _finding_keys(new, new_name)
    old_count, new_count = Counter(old_keys), Counter(new_keys)
    by_key = dict(zip(old_keys, old["findings"]))
    result = []
    for key, fresh in zip(new_keys, new["findings"]):
        initial = by_key.get(key)
        if old_count[key] == new_count[key] == 1 and initial["status"] == "pass":
            evidence_origin = initial.get("evidence_origin", origin)
            result.append({**fresh, "evidence_origin": evidence_origin} if evidence_origin else fresh)
        elif fresh["status"] == "pass":
            result.append(_stale(fresh))
        else:
            result.append(fresh)
    return result


def compare(previous, source, fresh, *, edited=False):
    old_name = previous["source"]["filename"] if previous["source"] is not None else None
    name = source["filename"] if source is not None else None
    origin = _origin(previous) if "result_id" in previous else None
    from .save_evidence import layer_rules
    versions = layer_rules()
    reports = {}
    for layer, report in fresh.items():
        if previous.get("rule_versions", {}).get(layer) != versions[layer]:
            applicable = "applicable" if layer == "G1" else "unknown"
            reports[layer] = {**_stale(report, "Rule contract changed. Run this layer again."),
                              "applicability": applicable,
                              "findings": [_stale(f) if f["status"] == "pass" else f for f in report["findings"]]}
            continue
        old = previous["layers"].get(layer)
        if old is None:
            reports[layer] = {**report, "status": "pending", "reason": "Run this layer on the selected GDD.",
                              "findings": [_stale(item) if item["status"] == "pass" else item
                                           for item in report["findings"]]}
            continue
        inherited = old.get("evidence_origin", origin)
        if (not edited and old == report):
            reports[layer] = old
        elif _key(old, old_name) == _key(report, name) and old["status"] != "stale":
            reports[layer] = {**report, **({"evidence_origin": inherited} if inherited and edited else {})}
            if not edited and old.get("evidence_origin"):
                reports[layer]["evidence_origin"] = old["evidence_origin"]
        else:
            applicability = "unknown" if report["applicability"] == "excluded" else report["applicability"]
            reason = "Evidence changed since the last verification. Run this layer again."
            revised = {**_stale(report, reason), "applicability": applicability,
                       "findings": _compare_findings(old, report, old_name, name, inherited)}
            if inherited:
                revised["evidence_origin"] = inherited
            reports[layer] = revised
    return reports
