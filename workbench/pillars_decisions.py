"""Save creator dispositions against exact pillar findings (E03.2, AD-1, AD-3, ADR-0031)."""

from datetime import datetime, timezone
from hashlib import sha256
import json

from .paths import ProjectError
from .pillars import PILLAR_EVIDENCE_CONTRACT, _text, source_id
from .pillars_state import effective


DECISION_ROUTE = "/api/projects/execution/dispose-pillar-finding"
DECISION_COMMAND = "dispose-pillar-finding"
CHOICES = ("adopt", "modify", "reject", "retain_tension")
REQUEST_FIELDS = ("task_id", "operation_id", "result_id", "finding_id", "source_id", "source_revision",
                  "source_sha256", "choice", "reason")
OPTIONAL_FIELDS = ("wording", "tension_scope", "option_id")
_OPTION_IDS = ("first_option", "second_option", "proposed_wording")


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS pillar_disposition (
           sequence INTEGER PRIMARY KEY AUTOINCREMENT,
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, result_id TEXT NOT NULL, request TEXT NOT NULL, receipt TEXT NOT NULL,
           UNIQUE (workspace_id, project_id, operation_id))"""
    )
    connection.execute(
        """CREATE INDEX IF NOT EXISTS pillar_disposition_scope
           ON pillar_disposition (workspace_id, project_id, task_id, result_id, sequence)"""
    )


def validate(body):
    try:
        for key in ("source_id", "source_sha256", "result_id"):
            source_id(body[key])
        revision = body["source_revision"]
        if type(revision) is not int or not 0 <= revision < 2**63:
            raise ValueError("Invalid source revision.")
        choice = body["choice"]
        if choice not in CHOICES:
            raise ValueError("Unknown creator choice.")
        option = body.get("option_id")
        if option is not None and (choice != "adopt" or option not in _OPTION_IDS):
            raise ValueError("Invalid adoption option.")
        _text(body["finding_id"], maximum=128)
        _text(body["reason"], maximum=1600)
        for field, required in (("wording", choice == "modify"), ("tension_scope", choice == "retain_tension")):
            value = body.get(field)
            if required:
                _text(value, maximum=1600)
            elif value is not None:
                raise ValueError("Unexpected choice details.")
    except (TypeError, ValueError, ProjectError) as error:
        raise ProjectError("invalid_pillar_disposition", "Select a known finding and provide the creator's choice and reason.") from error


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def record(connection, scope, body):
    request = {field: body.get(field) for field in (*REQUEST_FIELDS, *OPTIONAL_FIELDS)}
    old = connection.execute(
        """SELECT request, receipt FROM pillar_disposition
           WHERE workspace_id=? AND project_id=? AND operation_id=?""", (*scope, body["operation_id"]),
    ).fetchone()
    if old is not None:
        saved = json.loads(old["request"])
        saved.setdefault("option_id", None)
        if saved != request:
            raise ProjectError("operation_conflict", "This operation ID already belongs to another disposition.")
        return json.loads(old["receipt"]), False

    result, aspect, finding = _target(connection, scope, body)
    choice = body["choice"]
    if choice == "retain_tension" and not _tension(result, aspect, finding):
        raise ProjectError("pillar_finding_mismatch", "Select a documented tension before retaining it intentionally.")
    after = {"wording": body.get("wording"), "tension_scope": body.get("tension_scope")}
    if choice == "adopt":
        option_id = body.get("option_id")
        candidates = _candidates(result, finding)
        if option_id not in candidates:
            raise ProjectError("pillar_adoption_required", "Choose a saved proposal or design option for this finding.")
        after.update(option_id=option_id, wording=candidates[option_id])
    receipt_id = sha256(_json([*scope, body["operation_id"]]).encode("utf-8")).hexdigest()
    receipt = {"receipt_id": receipt_id, "workspace_id": scope[0], "project_id": scope[1],
               **{field: body[field] for field in REQUEST_FIELDS},
               "source": result["source"], "origin": "creator", "created_utc": datetime.now(timezone.utc).isoformat(),
               "original_finding": {"aspect": aspect, **finding},
               "before": [reference["excerpt"] for reference in finding["sources"]],
               "after": after}
    connection.execute(
        """INSERT INTO pillar_disposition (workspace_id, project_id, task_id, operation_id, result_id, request, receipt)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (*scope, body["task_id"], body["operation_id"], body["result_id"], _json(request), _json(receipt)),
    )
    return receipt, True


def _target(connection, scope, body):
    row = connection.execute(
        """SELECT payload FROM executor_parent_result WHERE workspace_id=? AND project_id=? AND task_id=?
             AND result_id=?""", (*scope, body["task_id"], body["result_id"]),
    ).fetchone()
    result = json.loads(row["payload"]) if row is not None else {}
    source = result.get("source", {})
    if (source.get("source_id"), source.get("revision"), source.get("sha256")) != (
        body["source_id"], body["source_revision"], body["source_sha256"],
    ) or not effective(connection, scope, result)["current_revision"]:
        raise ProjectError("pillar_finding_mismatch", "Open the current pillar review for this exact source.")
    if not _has_current_contract(result):
        raise ProjectError("pillar_review_recheck_required", "Run a new pillar review before recording a new decision.")
    for aspect, report in result["pillar_review"]["aspects"].items():
        for finding in report["findings"]:
            if finding["id"] == body["finding_id"]:
                return result, aspect, finding
    raise ProjectError("pillar_finding_mismatch", "The selected finding does not belong to this review.")


def _has_current_contract(result):
    return result["pillar_review"].get("evidence_contract") == PILLAR_EVIDENCE_CONTRACT


def _tension(result, aspect, finding):
    if aspect == "mechanic_fit":
        return finding.get("direction") == "tension"
    if aspect != "cross_pillar_conflicts" or result["pillar_review"]["aspects"][aspect]["outcome"] != "tension":
        return False
    entries = {ref.get("entry_id") for ref in finding["sources"] if ref["evidence_kind"] == "pillar"}
    return len(entries - {None}) >= 2


def _candidates(result, finding):
    test = result["pillar_review"]["design_test"]
    if test is not None and test["finding_id"] == finding["id"]:
        return {key: test[key] for key in ("first_option", "second_option")}
    if finding["candidate_wording"] is not None:
        return {"proposed_wording": finding["candidate_wording"]}
    return {}


def count(connection, scope, task_id):
    return connection.execute(
        """SELECT count(*) FROM pillar_disposition
           WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, task_id),
    ).fetchone()[0]


def history(connection, scope, task_id, projection):
    rows = connection.execute(
        """SELECT receipt FROM pillar_disposition WHERE workspace_id=? AND project_id=? AND task_id=?
           AND result_id=? ORDER BY sequence""", (*scope, task_id, projection["result_id"]),
    )
    current = effective(connection, scope, projection)
    return {**current, "can_dispose": current["current_revision"] and _has_current_contract(projection),
            "dispositions": [json.loads(row["receipt"]) for row in rows]}


def resolves_finding(result, aspect, finding, receipt):
    """Interpret a saved creator receipt according to the current disposition contract."""
    if (receipt.get("origin") != "creator" or receipt.get("source") != result["source"]
            or receipt.get("task_id") != result["task_id"] or receipt.get("result_id") != result["result_id"]
            or receipt.get("original_finding") != {"aspect": aspect, **finding}):
        return False
    try:
        _text(receipt.get("reason"), maximum=1600)
        choice = receipt.get("choice")
        after = receipt["after"]
        if not isinstance(after, dict):
            return False
        if choice == "retain_tension":
            return _tension(result, aspect, finding) and bool(_text(after.get("tension_scope"), maximum=1600))
        if choice == "modify":
            return bool(_text(after.get("wording"), maximum=1600))
        if choice == "adopt":
            wording = _candidates(result, finding).get(after.get("option_id"))
            return wording is not None and wording == after.get("wording")
        return choice == "reject"
    except (KeyError, ValueError):
        return False
