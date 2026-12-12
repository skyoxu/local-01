"""Bind a reviewed portfolio and compare persisted confirmations (AD-1, AD-5, ADR-0032)."""

from hashlib import sha256
import json

from .gds_sources import _present
from .paths import ProjectError


# The confirmation writer owns table initialization and inserts. A review only reads.
CONFIRMATION_TABLE_SQL = """CREATE TABLE IF NOT EXISTS handoff_confirmation (
    sequence INTEGER PRIMARY KEY,
    workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    confirmation_id TEXT NOT NULL, review_id TEXT NOT NULL,
    creator TEXT NOT NULL, confirmed_utc TEXT NOT NULL, portfolio TEXT NOT NULL,
    UNIQUE(workspace_id, project_id, confirmation_id),
    UNIQUE(workspace_id, project_id, review_id)
)"""

_VERSION = 1
_SCOPE = ("workspace_id", "project_id")
_DOCUMENT_METADATA = ("name", "kind", "sha256", "encoding", "size_bytes")
_DOCUMENT = ("document_id", *_DOCUMENT_METADATA)
_SECTIONS = ("project_revision", "source", "rule_evidence", "selection", "mechanics", "pillars", "direction", "readiness")
PORTFOLIO_REQUIRED_FIELDS = frozenset({"version", *_SCOPE, "documents", *_SECTIONS})


def review_portfolio(report):
    """Project the selected material and evidence, including their revision and scope."""
    combination = report["combination"]
    selection = combination["selection"]
    mechanics = combination["mechanics"]
    if mechanics is not None:
        mechanics = {**mechanics, "mechanisms": sorted(mechanics["mechanisms"], key=lambda item: item["id"])}
    return {
        "version": _VERSION,
        **({"decisions": report["decisions"]} if report.get("decisions") else {}),
        **{field: report[field] for field in (*_SCOPE, "project_revision", "source", "rule_evidence")},
        "documents": {document["name"]: {field: document[field] for field in _DOCUMENT}
                      for document in report["documents"]},
        "selection": {**selection, "mechanic_ids": sorted(selection["mechanic_ids"])},
        "mechanics": mechanics,
        "pillars": combination["pillars"],
        "direction": combination["direction"],
        "readiness": {"ready_for_review": combination["ready_for_review"],
                      "blockers": sorted(combination["blockers"], key=lambda item: item.get("mechanic_id", ""))},
    }


def canonical_portfolio(portfolio):
    return json.dumps(portfolio, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def review_identity(portfolio):
    return sha256(canonical_portfolio(portfolio).encode("utf-8")).hexdigest()


def portfolio_changes(before, after):
    """Compare two portfolios in the same scope without resolving their document paths."""
    if any(before[field] != after[field] for field in (*_SCOPE, "version")):
        raise ValueError("The compared portfolios must share a project, workspace and format.")
    old, new = before["documents"], after["documents"]
    documents, locator_rebinds = [], []
    for name in sorted(old.keys() | new.keys()):
        earlier, later = old.get(name), new.get(name)
        if earlier is None or later is None or any(earlier[field] != later[field] for field in _DOCUMENT_METADATA):
            documents.append({"name": name, "before": earlier, "after": later})
        elif earlier["document_id"] != later["document_id"]:
            locator_rebinds.append({"name": name, "before_document_id": earlier["document_id"],
                                    "after_document_id": later["document_id"]})
    return {
        "documents": documents,
        "locator_rebinds": locator_rebinds,
        "sections": {field: {"before": before.get(field, []), "after": after.get(field, [])}
                     for field in (*_SECTIONS, "decisions") if before.get(field, []) != after.get(field, [])},
    }


def parse_portfolio(payload, scope, review_id):
    snapshot = json.loads(payload)
    if (not PORTFOLIO_REQUIRED_FIELDS <= snapshot.keys() <= PORTFOLIO_REQUIRED_FIELDS | {"decisions"}
            or snapshot["version"] != _VERSION
            or tuple(snapshot[field] for field in _SCOPE) != scope or review_identity(snapshot) != review_id):
        raise ValueError("The saved portfolio does not match its review.")
    return snapshot


def _latest_confirmation(connection, scope):
    if not _present(connection, "handoff_confirmation"):
        return None, None
    row = connection.execute(
        """SELECT confirmation_id, review_id, creator, confirmed_utc, portfolio
           FROM handoff_confirmation WHERE workspace_id=? AND project_id=?
           ORDER BY sequence DESC LIMIT 1""", scope,
    ).fetchone()
    if row is None:
        return None, None
    try:
        snapshot = parse_portfolio(row["portfolio"], scope, row["review_id"])
        metadata = {field: row[field] for field in ("confirmation_id", "review_id", "creator", "confirmed_utc")}
        metadata.update(project_revision=snapshot["project_revision"], source_revision=snapshot["source"]["revision"])
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ProjectError("invalid_confirmation_snapshot", "The latest saved confirmation could not be verified.") from error
    return metadata, snapshot


def observe_review(connection, scope, report):
    """Identify the selection and look up the baseline inside the caller's transaction."""
    baseline, previous = _latest_confirmation(connection, scope)
    comparison = {"baseline": baseline, "documents": [], "locator_rebinds": [], "sections": {}}
    if report["source"] is None:
        return {"review_id": None, "comparison": {**comparison, "status": "selection_required"}}
    portfolio = review_portfolio(report)
    identity = review_identity(portfolio)
    if previous is None:
        comparison["status"] = "no_confirmation"
    else:
        comparison["status"] = "unchanged" if identity == baseline["review_id"] else "changed"
        comparison.update(portfolio_changes(previous, portfolio))
    return {"review_id": identity, "comparison": comparison}
