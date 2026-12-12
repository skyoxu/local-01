"""Read original GDD direction and verified paired UX evidence (E03.2, AD-1, AD-4, ADR-0031)."""

from hashlib import sha256
import json
import re

from .design_projection import _result_id, gds_evidence_sources
from .gds_execution_state import artifact_history
from .gds_sources import _present, current_design_inputs, select_design_input
from .gds_workflow import GDS_ADAPTER
from .portfolio_excerpts import direction


PORTFOLIO_ROUTE = "/api/projects/execution/design-portfolio"
PORTFOLIO_COMMAND = "design-portfolio"
UX_ARTIFACT_NAMES = ("DESIGN.md", "EXPERIENCE.md")
_PROOFS = {"codex": "codex_native_rollout", "opencode": "opencode_native_message"}
_DIGEST = re.compile(r"[a-f0-9]{64}")


def read(connection, scope, source_id, revision):
    documents = select_design_input(connection, scope[1], revision, source_id, scope[0])
    current = any(item["id"] == source_id and item["revision"] == revision
                  for item in current_design_inputs(connection, scope[1], scope[0]))
    source = {"source_id": source_id, "revision": revision, "filename": documents[0].name,
              "sha256": documents[0].sha256}
    return {"workspace_id": scope[0], "project_id": scope[1], "source": source,
            "evidence_status": "current" if current else "historical",
            **bound_evidence(connection, scope, source, documents)}


def bound_evidence(connection, scope, source, documents, *, selected_ux=None, observe_ux=None):
    """Read direction and optional native UX against the already bound GDD originals."""
    primary = documents[0]
    gdd = direction({**source, "kind": "design_file", "name": primary.name, "text": primary.text})
    options = []
    tables = ("executor_task", "executor_gds", "executor_parent_result", "executor_attempt", "executor_gds_candidate")
    if all(_present(connection, table) for table in tables):
        for task in _ux_tasks(connection, scope, source["source_id"], source["revision"]):
            verified = _verified_pair(connection, scope, task, source["source_id"], documents)
            if verified is not None:
                pair, originals = verified
                options.append(pair)
                if observe_ux is not None and pair["result_id"] == selected_ux:
                    observe_ux(originals)
    return {"gdd": gdd, "ux_options": options}


def _ux_tasks(connection, scope, source_id, revision):
    return connection.execute(
        """SELECT task.*, result.payload, result.result_id
           FROM executor_task AS task
           JOIN executor_gds AS request USING (workspace_id, project_id, task_id)
           JOIN executor_parent_result AS result USING (workspace_id, project_id, task_id)
           JOIN executor_attempt AS attempt USING (workspace_id, project_id, task_id, operation_id)
           WHERE workspace_id=? AND project_id=? AND request.workflow_id='gds-ux'
             AND request.source_id=? AND request.mode='create' AND task.base_revision=?
             AND task.role='design-child' AND task.status='completed' AND length(task.session_id)>0
           ORDER BY result.sequence DESC""", (*scope, source_id, revision),
    )


def _verified_pair(connection, scope, row, source_id, documents):
    task = {**dict(row), "gds": {"source_id": source_id}}
    expected_files = [{key: source[key] for key in ("source_id", "name", "sha256")}
                      for source in gds_evidence_sources(task, documents, None)]
    try:
        result = json.loads(row["payload"])
        proof = _provenance(task, result, {"id": source_id, "files": expected_files})
        if proof is None or result.get("current_revision") is not True:
            return None
        candidates = [item for item in artifact_history(connection, scope, task["task_id"])
                      if item["operation_id"] == task["operation_id"] and item["base_revision"] == task["base_revision"]]
        if sorted(item["name"] for item in candidates) != list(UX_ARTIFACT_NAMES):
            return None
        artifacts = [_artifact(scope, task, item) for item in sorted(candidates, key=lambda item: item["name"])]
        verified = [ref for ref, _, _ in artifacts]
        if sorted(result["candidate_refs"], key=lambda item: item["name"]) != verified:
            return None
    except (KeyError, TypeError, ValueError, UnicodeError, RecursionError):
        return None
    pair = {"result_id": result["result_id"], "task_id": task["task_id"], "operation_id": task["operation_id"],
            "session_id": task["session_id"], "executor": task["executor"], "proof": proof,
            "source": result["selected_source"], "base_revision": task["base_revision"],
            "artifacts": [artifact for _, artifact, _ in artifacts]}
    return pair, [(ref, original) for ref, _, original in artifacts]


def _provenance(task, result, selected_source):
    native = result["invocation"]
    proof = _PROOFS[task["executor"]]
    if (task["result_id"] == result["result_id"] == _result_id(task)
            and result["base_revision"] == task["base_revision"] and result.get("source_contract") == 1
            and result["selected_source"] == selected_source
            and native["entry_point"] == GDS_ADAPTER and native["workflow"] == "gds-ux"
            and native["executor"] == task["executor"] and native["proof"] == proof
            and isinstance(native["skill_sha256"], str) and _DIGEST.fullmatch(native["skill_sha256"])):
        return proof
    return None


def ux_artifact_identity(scope, task_id, operation_id, name):
    identity = f"{scope[0]}/{scope[1]}/{task_id}/{operation_id}/{name}"
    return sha256(identity.encode("ascii")).hexdigest()


def _artifact(scope, task, item):
    expected_id = ux_artifact_identity(scope, task["task_id"], task["operation_id"], item["name"])
    original = item["markdown"].encode("utf-8")
    digest = sha256(original).hexdigest()
    if expected_id != item["id"] or digest != item["sha256"] or not item["markdown"].strip():
        raise ValueError("Unverified UX artifact.")
    ref = {field: item[field] for field in ("id", "name", "sha256")}
    source = {**ref, "source_id": expected_id, "kind": "native_ux", "revision": task["base_revision"],
              "text": item["markdown"]}
    category = "visual" if item["name"] == "DESIGN.md" else "interaction"
    excerpts = direction(source, artifact_category=category)
    return ref, {**ref, "revision": task["base_revision"], "category": category, "excerpts": excerpts}, original
