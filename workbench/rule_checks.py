"""Project-scoped deterministic GDD checks and immutable receipts (AD-1, AD-3, AD-4, ADR-0032)."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re

from .execution_intent import _check_request, _json, _operation, _revision
from .gds_sources import list_design_inputs, select_design_input
from .paths import ProjectError
from . import rule_check_lineage, rule_check_originals
from .rule_check_documents import inspect_structure
from .rule_check_dbt import inspect_dbt
from .rule_check_rt import inspect_rt
from .rule_check_led import inspect_led


CHECK_COMMAND = "local01-check-gdd"
CHECK_ROUTE = "/api/projects/execution/check-gdd"
CHECK_VIEW_ROUTE = "/api/projects/execution/gdd-checks"
CHECK_ORIGINAL_ROUTE = "/api/projects/execution/gdd-check-original"
CHECK_VIEW_COMMAND = "gdd-checks"
_SCOPE = {"name", "project_id", "source_id", "source_revision"}
_LAYERS = ("G1", "G2", "G3", "G4")


def load_source(connection, scope, body, *, current_choices=None):
    source_id, revision = body["source_id"], body["source_revision"]
    if source_id is None and revision is None:
        return (), None
    if (not isinstance(source_id, str) or not re.fullmatch(r"[0-9a-f]{64}", source_id)
            or type(revision) is not int or not 0 <= revision < 2**63):
        raise ProjectError("gds_source_mismatch", "Select an available GDD source and its revision.")
    if current_choices is not None and not any(
            (choice["id"], choice["revision"]) == (source_id, revision) for choice in current_choices):
        raise ProjectError("gds_source_mismatch", "Select a current GDD source from this project and revision.")
    documents = select_design_input(connection, scope[1], revision, source_id, scope[0])
    return documents, {"id": source_id, "revision": revision,
                       "filename": documents[0].name, "sha256": documents[0].sha256}


def _initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS local_gdd_check (
           sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, fingerprint TEXT NOT NULL, source_id TEXT,
           source_revision INTEGER, payload TEXT NOT NULL,
           UNIQUE(workspace_id, project_id, operation_id))"""
    )


def _current(connection, scope, source):
    active = [i for i in list_design_inputs(connection, scope[1], scope[0]) if not i.get('edit_blocked')]
    if source is None:
        return not active
    return any(item["id"] == source["id"] and item["revision"] == source["revision"] for item in active)


def _empty():
    return {layer: {"status": "pending", "applicability": "applicable" if layer == "G1" else "unknown",
                    "reason": "Run a check on the selected GDD.", "findings": []} for layer in _LAYERS}


def _counts(layers, current):
    return {"passed": sum(current and layer["status"] == "pass" and layer["applicability"] == "applicable"
                          for layer in layers.values()),
            "applicable": sum(layer["applicability"] == "applicable" for layer in layers.values()),
            "unknown": sum(layer["applicability"] == "unknown" for layer in layers.values())}


def _evaluate(project_path, source, document_inputs, *, freeze=None, observe_inventory=None, material_pins=None):
    layers = _empty()
    layers["G1"], documents = inspect_structure(
        project_path, source["id"] if source else None, document_inputs, observe_inventory=observe_inventory,
        material_pins=material_pins,
    )
    if freeze is not None:
        freeze(documents)
    layers["G2"] = inspect_dbt(documents)
    layers["G3"] = inspect_rt(documents)
    layers["G4"] = inspect_led(documents, layers["G2"])
    return layers


def run(index, scope, body, *, event=None, on_evaluate=None, replay_only=False):
    _check_request(body, _SCOPE | {"operation_id", "base_revision"})
    operation, base = _operation(body), _revision(body)
    fingerprint = sha256(_json((CHECK_COMMAND, base, body["source_id"], body["source_revision"])).encode()).hexdigest()
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, project_path):
        from .edition_scope import require_source
        require_source(connection, scope, body["source_id"])
        _initialize(connection)
        earlier = connection.execute(
            """SELECT fingerprint, payload FROM local_gdd_check
               WHERE workspace_id=? AND project_id=? AND operation_id=?""", (*scope, operation),
        ).fetchone()
        if earlier is not None:
            if earlier["fingerprint"] != fingerprint:
                raise ProjectError("operation_conflict", "This operation ID already belongs to another check request.")
            return json.loads(earlier["payload"])
        if replay_only:
            raise ProjectError("evidence_busy", "本会话正在提取机制、核验 GDD 或刷新三问，请等待完成。")
        if project["revision"] != base:
            raise ProjectError("invalid_revision", "Reopen the project and use its current revision.")
        document_inputs, source = load_source(connection, scope, body)
        if not _current(connection, scope, source):
            raise ProjectError("gds_source_mismatch", "Select a current GDD. Existing checks remain available in history.")
        if on_evaluate:
            on_evaluate()
        layers = _evaluate(project_path, source, document_inputs,
                           freeze=lambda docs: rule_check_originals.save(connection, scope, source, docs))
        result_id = sha256(_json((*scope, operation, fingerprint)).encode()).hexdigest()
        from . import save_evidence, evidence_report
        receipt = {"rule_versions": save_evidence.layer_rules(), "workspace_id": scope[0], "project_id": scope[1], "operation_id": operation, "result_id": result_id,
                   "project_revision": base, "source": source, "checked_utc": datetime.now(timezone.utc).isoformat(),
                   "layers": layers, "counts": _counts(layers, True)}
        if event:
            comparison = evidence_report.compare_layers(connection, scope, event, source, layers)
            receipt["comparison"] = comparison
            if comparison.get("parent_source"):
                inputs = list_design_inputs(connection, scope[1], scope[0])
                if any(item["id"] == source["id"] and item["kind"] == "intake" for item in inputs):
                    parent = next((item for item in inputs if item["id"] == comparison["parent_source"]), None)
                    rule_check_lineage.reconcile(connection, scope, project_path, parent, source["revision"],
                                                 load_source, lambda *_: layers)
        connection.execute(
            """INSERT INTO local_gdd_check(workspace_id, project_id, operation_id, fingerprint, source_id,
                                            source_revision, payload) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (*scope, operation, fingerprint, body["source_id"], body["source_revision"], _json(receipt)),
        )
        if event:
            changed = connection.execute("""UPDATE save_evidence SET state='completed', diagnostic=NULL,
                dispatches=dispatches+1, attempt=attempt+1, operation_id=?, result_id=?
                WHERE workspace_id=? AND project_id=? AND event_id=? AND kind='layers' AND source_id=?
                AND state IN ('pending','failed')""", (operation, result_id, *scope, event, source["id"]))
            if not changed.rowcount:
                raise ProjectError("operation_conflict", "This save already has a layer receipt.")
        return receipt


def reconcile_edit(connection, scope, project_path, predecessor, revision):
    def capture(path, source, documents):
        return _evaluate(path, source, documents,
                         freeze=lambda docs: rule_check_originals.save(connection, scope, source, docs))

    rule_check_lineage.reconcile(connection, scope, project_path, predecessor, revision, load_source, capture)


def read_original(index, scope, body):
    _check_request(body, _SCOPE | rule_check_originals._FIELDS)
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, _, project_path):
        from .edition_scope import require_source
        require_source(connection, scope, body["source_id"])
        documents, source = load_source(connection, scope, body)

        def current_documents():
            if not _current(connection, scope, source):
                return ()
            return inspect_structure(project_path, source["id"], documents)[1]

        return rule_check_originals.original_context(connection, scope, source, documents, body,
                                                    live_documents=current_documents)


def evidence_view(project_path, document_inputs, source, prior, *, current, observe_inventory=None,
                  material_pins=None, observe_pending=None):
    """Project applicable evidence without qualifying fresh observations as passing checks."""
    layers = prior["layers"] if prior is not None else _empty()
    if current and prior is not None:
        fresh = _evaluate(project_path, source, document_inputs, observe_inventory=observe_inventory,
                          material_pins=material_pins)
        layers = rule_check_lineage.compare(prior, source, fresh)
    elif current and source is not None and observe_inventory is not None:
        # ADR-0032. A return targets observed material even before the first check receipt.
        fresh = _evaluate(project_path, source, document_inputs, observe_inventory=observe_inventory,
                          material_pins=material_pins)
        if observe_pending:
            observe_pending(fresh)
        preview = fresh["G1"]
        layers["G1"].update(
            status="issue" if preview["status"] == "issue" else "pending",
            findings=[finding for finding in preview["findings"] if finding["status"] != "pass"],
        )
    counts = _counts(layers, current)
    next_action = ("select_current_source" if not current else "select_gdd" if source is None else
                   "run_checks" if prior is None or counts["unknown"] or counts["passed"] != counts["applicable"]
                   else "review_checks")
    return {"layers": layers, "counts": counts, "next_action": next_action}


def observe(connection, scope, project_path, body):
    """Use the same current material and return flags for the UI and its optional model task."""
    from .handoff_passages import passage_receipts, resolve_passages, review_lineages

    from .edition_scope import require_source
    require_source(connection, scope, body["source_id"])
    document_inputs, source = load_source(connection, scope, body)
    current = _current(connection, scope, source)
    history = rule_check_lineage.check_history(connection, scope, source)
    prior = history[0] if history else rule_check_lineage.current_record(connection, scope, source)
    lineage, returns = review_lineages(connection, scope, source if current else None)
    returned = passage_receipts(connection, scope, returns)
    originals = []
    evidence = evidence_view(project_path, document_inputs, source, prior, current=current,
                             observe_inventory=originals.extend if returned and prior is not None else None)
    if originals:
        passages, active, ambiguous, _ = resolve_passages(
            {"source": source, "rule_evidence": evidence}, originals, lineage, returns, returned,
        )
        passages.rule_impact(evidence, active, ambiguous)
    return document_inputs, source, current, history, prior, evidence


def view(index, scope, body, *, worker=None, interrupted=()):
    from . import gdd_focus
    from .evidence_report import project as saved_report

    _check_request(body, _SCOPE)
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, project_path):
        observation = observe(connection, scope, project_path, body)
        document_inputs, source, current, history, prior, evidence = observation
        if gdd_focus.eligible(source, current, history, evidence):
            evidence["prototype_focus"] = gdd_focus.summary(connection, scope, history[0]["result_id"], worker)
        from .prototype_gate import describe
        saved = saved_report(connection, scope, source, document_inputs, current, prior, worker, interrupted)
        # ADR-0055. Copy/edit/restore deliberately queue no automatic jobs. An explicit
        # receipt still belongs to the exact current GDD checked by observe() in this transaction.
        if not saved and current and history and history[0]["source"] == source:
            from . import edition_scope
            if edition_scope.scoped():
                saved = {"version_id": edition_scope.current(connection, scope)["gdd"], "jobs": []}
        if saved and current:
            saved["prototype"] = describe(evidence["layers"], prior, saved.pop("analysis", None))
        return {"workspace_id": scope[0], "project_id": scope[1], "project_revision": project["revision"],
                "source": source, "source_status": "current" if current else "historical",
                "save_evidence": saved,
                "phase": "layer_checks", "last_h1": None, "history": history, **evidence}
