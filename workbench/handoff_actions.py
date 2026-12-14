"""Store creator review decisions in the pinned project (E05.1, AD-1, AD-5, ADR-0032)."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import re

from . import handoff_evidence, rule_check_lineage
from .handoff_passages import passage_receipts, resolve_passages, review_lineages
from .execution_intent import _json, _operation, _revision
from .gds_sources import _present
from .intake import IntakeContent
from .paths import ProjectError


RETURN_COMMAND = "return-review-item"
RETURN_ROUTE = "/api/projects/handoff/return"
DEFER_COMMAND = "defer-review-observation"
DEFER_ROUTE = "/api/projects/handoff/defer"
ROUTES = {RETURN_ROUTE: "return", DEFER_ROUTE: "defer"}
_FIELDS = {"name", "project_id", "source_id", "source_revision", "review_id", "base_revision",
           "operation_id", "reason"}
_OBSERVATION_FIELDS = {"observation": "an observation", "owner": "an owner",
                       "next_verification": "the next verification action"}
_ID = re.compile(r"[a-f0-9]{64}")
_TABLE = """CREATE TABLE IF NOT EXISTS handoff_decision (
    sequence INTEGER PRIMARY KEY,
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    operation_id TEXT NOT NULL, item_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL, receipt TEXT NOT NULL,
    UNIQUE(workspace_id, project_id, operation_id)
)"""


def _digest(value):
    return sha256(_json(value).encode("utf-8")).hexdigest()


def _item(kind, label, identity):
    return {"kind": kind, "label": label, "item_id": _digest((kind, label, identity))}


def _fact_material(fact):
    item = {key: value for key, value in fact.items()
            if key not in {"sources", "review_sources", "review_origins"}}
    if "depends_on" in item:
        item["depends_on"] = sorted(item["depends_on"])
    for field in ("sources", "review_sources"):
        if field in fact:
            item[field] = sorted((ref["excerpt"], ref.get("line_text", "")) for ref in fact[field])
    return item


def _mechanic_material(mechanic, quantities):
    material = {"title": mechanic["title"]}
    quantity_ids = set()
    for field in ("facts", "pending_facts", "prerequisites"):
        facts = sorted(mechanic[field], key=lambda fact: fact["id"])
        material[field] = [_fact_material(fact) for fact in facts]
        quantity_ids.update(fact.get("quantity_id") for fact in facts)
    scope = mechanic["scope"]
    material["scope"] = {key: value for key, value in scope.items() if key not in {"source", "line", "citations"}}
    material["scope"]["citations"] = sorted(ref["excerpt"] for ref in scope["citations"])
    for field in ("review_lines", "pending_spans"):
        material[field] = sorted(ref["excerpt"] for ref in mechanic[field])
    material["quantities"] = sorted((item["id"], item["label"]) for item in quantities if item["id"] in quantity_ids)
    return material


def _items(report, aliases, pending):
    if report["source"] is None:
        return
    for document in report["documents"]:
        # The location is rebound on a new revision. Exact unchanged bytes still need attention.
        yield _item(document["kind"], document["name"], document["sha256"])
    combination = report["combination"]
    mechanics = combination["mechanics"]
    if mechanics is not None:
        for mechanic in sorted(mechanics["mechanisms"], key=lambda item: item["id"]):
            item = _item("mechanic", mechanic["id"], _mechanic_material(mechanic, mechanics["quantities"]))
            aliases[_item("mechanic", mechanic["id"], mechanic)["item_id"]] = item["item_id"]
            yield item
    pillars = combination["pillars"]
    if pillars is not None:
        yield _item("pillars", "Pillar review", (pillars["evaluation"], pillars["latest_dispositions"]))
    primary = report["source"]["filename"]
    # The first automatic receipt must not silently dismiss a return on unchanged material.
    for layer, evidence in (pending or report["rule_evidence"]["layers"]).items():
        yield _item("rule", layer, (evidence["status"], rule_check_lineage._semantic(evidence, primary)))
    direction = combination["direction"]
    ux = {item["category"]: item for item in direction["ux"]["artifacts"]} if direction["ux"] else {}
    for category, citations in direction["gdd"].items():
        if citations or category in ux:
            artifact = ux.get(category)
            supplement = (artifact["name"], [ref["excerpt"] for ref in artifact["excerpts"]]) if artifact else None
            item = _item("direction", category, ([ref["excerpt"] for ref in citations], supplement))
            aliases[_item("direction", category, (citations, artifact))["item_id"]] = item["item_id"]
            yield item


def _portfolio_target(report):
    selection = report["combination"]["selection"]
    selected = {**selection, "mechanic_ids": sorted(selection["mechanic_ids"])}
    return _item("portfolio", "Selected design", (report["source"]["id"], selected))


def apply_decisions(connection, scope, report, originals, pending):
    """Expose matched decisions without initializing or changing saved state."""
    aliases = {}
    items = list(_items(report, aliases, pending))
    receipts = {}
    source = report["source"]
    portfolio_target = _portfolio_target(report) if source is not None else None
    report["defer_portfolio_target_id"] = portfolio_target["item_id"] if portfolio_target is not None else None
    lineage, returns = review_lineages(connection, scope, source)
    ambiguous = {}
    if items and _present(connection, "handoff_decision"):
        targets = [item["item_id"] for item in (*items, portfolio_target)]
        rows = connection.execute(
            """SELECT receipt FROM handoff_decision WHERE sequence IN (
                   SELECT max(sequence) FROM handoff_decision WHERE workspace_id=? AND project_id=?
                   AND json_extract(receipt, '$.source_id') IN (SELECT value FROM json_each(
                       CASE WHEN json_extract(receipt, '$.decision')='return' THEN ? ELSE ? END))
                   AND coalesce(json_extract(receipt, '$.target.item_id'), item_id)
                       IN (SELECT value FROM json_each(?)) GROUP BY item_id
               ) ORDER BY sequence DESC""",
            (*scope, _json(returns), _json(lineage), _json(targets + list(aliases))),
        )
        for row in rows:
            receipt = json.loads(row["receipt"])
            identity = receipt["item"]["item_id"]
            receipts.setdefault(aliases.get(identity, identity), receipt)
    if lineage:
        passages, active, ambiguous, returned = resolve_passages(
            report, originals, lineage, returns, passage_receipts(connection, scope, returns),
        )
        receipts.update(returned)
        items.extend(passages.items.values())
        passages.impact(report, active, ambiguous)
    report.update(review_items=items, decisions=[receipts[key] for key in sorted(receipts)])
    combination = report["combination"]
    combination["blockers"].extend(
        {"code": "review_passage_ambiguous" if identity in ambiguous else "review_item_returned", "item_id": identity,
         "reason": ("The creator must resolve the changed location of this returned passage." if identity in ambiguous
                    else "A creator returned this unchanged material.")}
        for identity, receipt in sorted(receipts.items()) if receipt["decision"] == "return"
    )
    combination["ready_for_review"] = not combination["blockers"]
    blocked_items = {blocker.get("item_id") for blocker in combination["blockers"]}
    blocker_codes = {blocker["code"] for blocker in combination["blockers"]}
    report["defer_targets"] = [
        item["item_id"] for item in items if item["kind"] == "direction" and item["item_id"] not in blocked_items
        and f'{item["label"]}_evidence_required' not in blocker_codes
    ]


def _required_text(body, field, label):
    try:
        content = IntakeContent.chat(body[field])
        if len(content.original) <= 4096:
            return content.text
    except ProjectError:
        pass
    raise ProjectError("invalid_review_decision", f"Enter {label} as nonempty text up to 4 KiB.")


def _person():
    try:
        person = os.getlogin()
        if person.strip():
            return person
    except OSError:
        pass
    raise ProjectError("review_person_unavailable", "The local process could not determine its Windows user.")


def _target(report, item_id, decision):
    if item_id is None:
        return _portfolio_target(report)
    target = next((item for item in report["review_items"] if item["item_id"] == item_id), None)
    if target is None:
        raise ProjectError("review_item_mismatch", "Select an item from this exact review.")
    if decision == "defer" and item_id not in report["defer_targets"]:
        raise ProjectError("review_item_not_deferrable", "Use an independent non-core observation or an eligible direction item.")
    return target


def request(index, body, project_review, decision):
    required = _FIELDS | ({"item_id"} if decision == "return" else _OBSERVATION_FIELDS.keys())
    if (not required <= body.keys() <= required | handoff_evidence.SELECTION_FIELDS | {"item_id"}
            or any(not isinstance(body[field], str) for field in ("name", "project_id"))):
        raise ProjectError("invalid_request", "Send the initialized project and the review decision fields.")
    operation = _operation(body)
    revision = _revision(body)
    for field, code in (("review_id", "invalid_review_id"), ("item_id", "invalid_review_item")):
        if field in body and (not isinstance(body[field], str) or not _ID.fullmatch(body[field])):
            raise ProjectError(code, f"Use the exact {field} from the observed review.")
    reason = _required_text(body, "reason", "a reason")
    observation = ({field: _required_text(body, field, label) for field, label in _OBSERVATION_FIELDS.items()}
                   if decision == "defer" else {})
    scope = (index.workspace_id, body["project_id"])
    binding = {key: value for key, value in body.items() if key not in {"name", "project_id", "operation_id"}}
    if decision == "defer":
        binding["decision"] = decision
    try:
        legacy_fingerprint = _digest(binding)
        if "mechanic_ids" in binding:
            binding["mechanic_ids"] = sorted(handoff_evidence.selection_fields(body)["mechanic_ids"])
        fingerprint = _digest(binding)
    except UnicodeError as error:
        raise ProjectError("invalid_request", "Use valid Unicode in the review decision.") from error
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, path):
        connection.execute(_TABLE)
        saved = connection.execute(
            "SELECT fingerprint, receipt FROM handoff_decision WHERE workspace_id=? AND project_id=? AND operation_id=?",
            (*scope, operation),
        ).fetchone()
        if saved is not None:
            if saved["fingerprint"] not in {fingerprint, legacy_fingerprint}:
                raise ProjectError("operation_conflict", "This operation ID already recorded a different review decision.")
            return json.loads(saved["receipt"])
        changed = "The project or its review changed. Reopen the review before recording a decision."
        if project["revision"] != revision:
            raise ProjectError("review_changed", changed)
        report, _ = project_review(connection, scope, project, path, body)
        if report["review_id"] != body["review_id"]:
            raise ProjectError("review_changed", changed)
        target = _target(report, body.get("item_id"), decision)
        item = target
        details = {}
        if decision == "defer":
            item = _item("observation", observation.pop("observation"), target["item_id"])
            details = {**observation, "target": target}
        receipt = {
            "decision": decision, "workspace_id": scope[0], "project_id": scope[1], "operation_id": operation,
            "review_id": report["review_id"], "base_revision": revision, "source_id": report["source"]["id"],
            "source_revision": report["source"]["revision"], "item": item, "reason": reason, **details,
            "person": _person(), "recorded_utc": datetime.now(timezone.utc).isoformat(),
        }
        connection.execute(
            """INSERT INTO handoff_decision (workspace_id, project_id, operation_id, item_id, fingerprint, receipt)
               VALUES (?, ?, ?, ?, ?, ?)""", (*scope, operation, item["item_id"], fingerprint, _json(receipt)),
        )
        return receipt
