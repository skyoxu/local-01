"""Read the exact selected GDD and its review evidence (E05.1, AD-1, AD-5, ADR-0032)."""

from . import handoff_actions, handoff_evidence, handoff_snapshot, rule_check_lineage, rule_checks
from .gds_sources import current_design_inputs
from .paths import ProjectError


COMMAND = "review"
ROUTE = "/api/projects/handoff/review"
_FIELDS = {"name", "source_id", "source_revision"}


def _document(document, *, primary):
    original = document.input
    item = {"document_id": document.identity, "name": original.name, "sha256": document.sha256,
            "encoding": original.encoding, "size_bytes": len(original.original),
            "kind": "gdd" if primary else "attachment"}
    if original.encoding != "binary":
        item["text"] = original.text
    return item


def _receipt(prior):
    if prior is None:
        return None
    direct = "result_id" in prior
    return {"kind": "stored" if direct else "carried", "source": prior["source"],
            "project_revision": prior["project_revision"], "operation_id": prior.get("operation_id"),
            "result_id": prior.get("result_id"), "checked_utc": prior.get("checked_utc")}


def project_review(connection, scope, project, project_path, selection, *,
                   unavailable=None, observe_ux=None, material_pins=None):
    """Return the public projection and private original bytes from the same observation."""
    choices = current_design_inputs(connection, scope[1], scope[0])
    if unavailable is not None and not any(
        (choice["id"], choice["revision"]) == (selection["source_id"], selection["source_revision"])
        for choice in choices
    ):
        unavailable["source"] = {"id": selection["source_id"], "revision": selection["source_revision"]}
        selection = {**selection, "source_id": None, "source_revision": None}
    inputs, source = rule_checks.load_source(connection, scope, selection, current_choices=choices)
    prior = rule_check_lineage.current_record(connection, scope, source) if source is not None else None
    originals, pending = [], {}
    evidence = rule_checks.evidence_view(
        project_path, inputs, source, prior, current=True, observe_inventory=originals.extend,
        material_pins=material_pins, observe_pending=pending.update,
    )
    rule_evidence = {**evidence, "receipt": _receipt(prior)}
    report = {
        "workspace_id": scope[0], "project_id": scope[1], "project_name": project_path.name,
        "project_revision": project["revision"], "source": source, "source_choices": choices,
        "selection_status": "selected" if source is not None else "selection_required",
        "documents": [_document(document, primary=offset == 0) for offset, document in enumerate(originals)],
        "rule_evidence": rule_evidence,
        "combination": handoff_evidence.composition(connection, scope, source, inputs, selection, rule_evidence,
                                                   unavailable=unavailable, observe_ux=observe_ux),
    }
    handoff_actions.apply_decisions(connection, scope, report, originals, pending)
    report.update(handoff_snapshot.observe_review(connection, scope, report))
    return report, tuple(originals)


def request(index, body):
    if (not _FIELDS <= body.keys() <= _FIELDS | {"project_id"} | handoff_evidence.SELECTION_FIELDS
            or not isinstance(body["name"], str)
            or ("project_id" in body and not isinstance(body["project_id"], str))):
        raise ProjectError("invalid_request", "Send the project name and a GDD selection or two null values.")
    with index.project_observation(body["name"], body.get("project_id")) as (connection, project, path, identity):
        report, _ = project_review(connection, (index.workspace_id, identity), project, path, body)
        return report
