"""Revalidate mechanics evidence along one accepted GDD lineage (AD-1, AD-3, AD-6, INV-5, ADR-0031)."""

from collections import defaultdict, deque
from copy import deepcopy
import json

from . import mechanics_lineage
from .gds_sources import current_design_inputs, design_edit_inputs, select_design_input
from .mechanics import MechanicSource
from .mechanics_anchors import AnchorMap, share_line_context
from .mechanics_evidence import refresh_focus
from .mechanics_impact import connected_impacts, has_connected_review
from .paths import ProjectError


_HISTORY_LIMIT = 64
_WITHDRAWALS = {"source_rules_removed", "source_anchor_removed"}
_IMPACT_EXCERPT_LIMIT = 5


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS mechanics_revision (
           sequence INTEGER PRIMARY KEY,
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, result_id TEXT NOT NULL,
           source_id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL,
           UNIQUE (workspace_id, project_id, result_id, source_id))"""
    )
    connection.execute(
        """CREATE INDEX IF NOT EXISTS mechanics_revision_source
           ON mechanics_revision (workspace_id, project_id, source_id)"""
    )


def predecessor(connection, scope, revision, source_id):
    if source_id is None:
        return None
    accepted, generated = design_edit_inputs(connection, scope[1], scope[0], revision)
    selected = next((item for item in (*accepted, *generated) if item["id"] == source_id), None)
    if selected is None:
        raise ProjectError("gdd_edit_source_mismatch", "Choose a current GDD from this project before accepting an edit.")
    return selected


def reconcile(connection, scope, previous, revision):
    if previous is None or scope[0] is None or not connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='executor_mechanics'"
    ).fetchone():
        return
    selected = next((item for item in current_design_inputs(connection, scope[1], scope[0])
                     if item["kind"] == "intake" and item["revision"] == revision), None)
    if selected is None:
        return
    initialize(connection)
    mechanics_lineage.initialize(connection)
    rows = connection.execute(
        """SELECT result.payload FROM executor_parent_result AS result
           JOIN executor_mechanics AS task USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND task.source_id=?
             AND json_extract(result.payload, '$.current_revision') = 1
           UNION ALL
           SELECT payload FROM mechanics_revision WHERE workspace_id=? AND project_id=? AND source_id=?
             AND json_extract(payload, '$.anchor_contract') = 2""",
        (*scope, previous["id"], *scope, previous["id"]),
    ).fetchall()
    if not rows:
        return
    anchors = AnchorMap(_load(connection, scope, previous), _load(connection, scope, selected))
    for row in rows:
        saved = json.loads(row["payload"])
        if not mechanics_lineage.authoritative(connection, scope, saved):
            continue
        projection = {**_rebase(saved, anchors), "predecessor_source_id": previous["id"]}
        connection.execute(
            """INSERT INTO mechanics_revision (workspace_id, project_id, result_id, source_id, revision, payload)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (*scope, projection["result_id"], selected["id"], revision,
             json.dumps(projection, ensure_ascii=False, separators=(",", ":"))),
        )


def _load(connection, scope, item):
    document, *_ = select_design_input(connection, scope[1], item["revision"], item["id"], scope[0])
    return MechanicSource(item["id"], item["revision"], document)


def _rebase(projection, anchors):
    mechanisms = [{**mechanism, "facts": [_fact(fact, anchors) for fact in mechanism["facts"]]}
                  for mechanism in projection["mechanisms"]]
    remapped = {fact["id"]: [*fact["sources"], *fact.get("review_sources", ())]
                for item in mechanisms for fact in item["facts"]}
    if anchors.no_rule_text:
        for item in mechanisms:
            for fact in item["facts"]:
                fact.update(sources=[], review_reason="source_rules_removed")
                fact.pop("impact_excerpts", None)
        return _revised(projection, anchors, mechanisms, (), ())
    _propagate(mechanisms)
    if anchors.content_changed:
        possible_answers = connected_impacts(projection, mechanisms, anchors)
        _propagate(mechanisms)
        for item in mechanisms:
            for fact in item["facts"]:
                if fact["id"] in possible_answers and not fact.get("review_reason"):
                    fact.update(sources=[], review_reason="possible_answer")
        _propagate(mechanisms)
    needs_review = [fact for item in mechanisms for fact in item["facts"]
                    if fact.get("review_reason") and fact["review_reason"] not in _WITHDRAWALS | {"creator_discarded"}]
    affected_lines = [ref["line"] for fact in needs_review for ref in remapped[fact["id"]]]
    affected_ids = {fact["id"] for fact in needs_review}
    previous_lines = [ref["line"] for item in projection["mechanisms"] for fact in item["facts"]
                      if fact["id"] in affected_ids for ref in fact["sources"]]
    affected_lines.extend(anchors.review_candidates(previous_lines))
    pending = anchors.carry_pending(projection.get("pending_spans", ()))
    review_lines = (anchors.changed | anchors.carry(projection.get("review_lines", []))
                    | anchors.new.expand(affected_lines) | {number for number, _ in pending})
    if not needs_review and not pending:
        review_lines = set()
    return _revised(projection, anchors, mechanisms, review_lines, pending)


def _revised(projection, anchors, mechanisms, review_lines, pending):
    scope = projection.get("input_scope", {})
    previous_row = projection.get("focused_rule") or (scope if scope.get("kind") == "table_row" else None)
    focus = refresh_focus(previous_row, anchors)
    if focus:
        connected = {line for item in mechanisms for fact in item["facts"]
                     if has_connected_review(fact) for line in fact.get("review_origins", ())}
        allowed = connected | {focus["line"]} if focus["line"] is not None else set()
        review_lines = [line for line in review_lines if line in allowed]
        pending = [item for item in pending if item[0] in allowed]
    return {**projection, "mechanisms": mechanisms, "source": anchors.new.metadata, "current_revision": True,
            "line_context": share_line_context(mechanisms, lines=anchors.new.lines, pending=pending),
            "revision_change": anchors.change, "review_lines": sorted(review_lines),
            "pending_spans": list(pending), "focused_rule": focus,
            "anchor_contract": 2,
            "input_scope_source": projection.get("input_scope_source", projection["source"])}


def _fact(fact, anchors):
    if fact.get("review_reason"):
        updated = {**fact, "sources": []}
        if "review_origins" in fact:
            updated["review_origins"] = sorted(anchors.carry(fact["review_origins"]))
        if fact["review_reason"] == "source_anchor_removed" and anchors.content_changed and any(
            quote in line for quote in fact.get("withdrawn_quotes", ()) for line in anchors.new.text
        ):
            updated["review_reason"] = "anchor_restored"
        candidates = [*fact["sources"], *fact.get("review_sources", ())]
        if candidates:
            survivors, lost, _ = _remap_refs(candidates, anchors)
            updated["review_sources"] = survivors
            _remember_impact(updated, lost)
        return updated
    sources, lost, problems = _remap_refs(fact["sources"], anchors)
    if problems:
        if not sources and all(problem == "anchor_withdrawn" for problem in problems) and all(
            anchors.confirms_withdrawal(reference) for reference in fact["sources"]
        ):
            return {**fact, "sources": [], "review_reason": "source_anchor_removed",
                    "withdrawn_quotes": [reference["excerpt"] for reference in fact["sources"]]}
        updated = {**fact, "sources": [], "review_sources": sources, "review_reason": problems[0]}
        _remember_impact(updated, lost)
        return updated
    return {**fact, "sources": sources}


def _remap_refs(references, anchors):
    sources, lost, problems = [], [], []
    for reference in references:
        current, problem = anchors.remap(reference)
        if problem:
            lost.append(reference)
            problems.append(problem)
        else:
            sources.append(current)
    return sources, lost, problems


def _remember_impact(fact, lost):
    if lost and fact["status"] == "explicit" and fact["review_reason"] not in _WITHDRAWALS | {"creator_discarded"}:
        excerpts = [*fact.get("impact_excerpts", ()), *(ref["excerpt"] for ref in lost)]
        fact["impact_excerpts"] = list(dict.fromkeys(excerpts))[:_IMPACT_EXCERPT_LIMIT]


def dependent_facts(facts):
    """Find dependents by explicit fact ID and authoritative quantity definition."""
    dependents = defaultdict(list)
    quantities = defaultdict(list)
    for fact in facts.values():
        for parent in fact.get("depends_on", ()):
            dependents[parent].append(fact["id"])
        if fact.get("quantity_id") is not None:
            quantities[fact["quantity_id"]].append(fact["id"])

    def affected(identity):
        fact = facts[identity]
        yield from ((item, "dependency_changed") for item in dependents[identity])
        if fact.get("kind") == "constraint" and fact.get("status") == "explicit":
            yield from ((item, "quantity_definition_changed") for item in quantities[fact["quantity_id"]])

    return affected


def _propagate(mechanisms):
    facts = {fact["id"]: fact for mechanism in mechanisms for fact in mechanism["facts"]}
    affected = dependent_facts(facts)
    pending = deque(identity for identity, fact in facts.items() if fact.get("review_reason"))
    while pending:
        identity = pending.popleft()
        for item, reason in affected(identity):
            dependent = facts[item]
            if dependent.get("review_reason"):
                continue
            dependent.update(review_sources=dependent["sources"], sources=[], review_reason=reason, review_dependency=identity)
            pending.append(item)


def history(connection, scope, original, discarded, selection=None, *, include_impact=False):
    rows = connection.execute(
        """SELECT source_id, revision, json_extract(payload, '$.revision_change') AS changes FROM mechanics_revision
           WHERE workspace_id=? AND project_id=? AND result_id=? ORDER BY sequence DESC LIMIT ?""",
        (*scope, original["result_id"], _HISTORY_LIMIT + 1),
    ).fetchall()
    origin = original["source"]
    original_key = (origin["source_id"], origin["revision"])
    latest = (rows[0]["source_id"], rows[0]["revision"]) if rows else original_key
    selected = selection or latest
    effective = deepcopy(original)
    if selected != original_key:
        saved = connection.execute(
            """SELECT payload FROM mechanics_revision
               WHERE workspace_id=? AND project_id=? AND result_id=? AND source_id=? AND revision=?""",
            (*scope, original["result_id"], *selected),
        ).fetchone()
        if saved is None:
            raise ProjectError("mechanics_history_mismatch", "This saved GDD revision does not belong to the extraction.")
        effective = json.loads(saved["payload"])
    successor = mechanics_lineage.successor(connection, scope, original["result_id"])
    focus = effective.get("focused_rule")
    from .save_evidence import compatible_mechanics
    current = (compatible_mechanics(original.get("rule_hash")) and selected == latest and effective["current_revision"] and mechanics_lineage.authoritative(connection, scope, original)
               and (selected == original_key or effective.get("anchor_contract") == 2)
               and (not focus or focus["line"] is not None)
               and any(item["id"] == selected[0] for item in current_design_inputs(connection, scope[1], scope[0])))
    dispositions = _visible_dispositions(
        connection, scope, original, discarded, selected[1],
    )
    facts = {fact["id"]: fact for mechanism in effective["mechanisms"] for fact in mechanism["facts"]}
    dispositions = [decision for decision in dispositions if decision["fact_id"] in facts]
    for decision in dispositions:
        fact = facts[decision["fact_id"]]
        fact.update(sources=[], review_reason="creator_discarded")
    _propagate(effective["mechanisms"])
    for fact in facts.values():
        if fact.get("review_reason") == "creator_discarded":
            state = "discarded"
        elif current and fact.get("review_reason") in _WITHDRAWALS:
            state = "withdrawn"
        elif not current:
            state = "historical"
        elif fact.get("review_reason"):
            state = "needs_review"
            if fact["sources"]:
                fact["review_sources"] = fact["sources"]
            fact["sources"] = []
        else:
            state = "verified" if fact["status"] == "explicit" else fact["status"]
        fact["evidence_status"] = state
        if not include_impact or state != "needs_review":
            fact.pop("impact_excerpts", None)
    archived = None
    if (selection is None and rows) or dispositions:
        originals = deepcopy(original["mechanisms"])
        for mechanism in originals:
            for fact in mechanism["facts"]:
                fact.pop("impact_excerpts", None)
        archived = {"source": origin, "mechanisms": originals,
                    "line_context": share_line_context(originals, saved=original.get("line_context"))}
    return {**effective, "source_contract": 2, "current_revision": current,
            "line_context": share_line_context(effective["mechanisms"], saved=effective.get("line_context"),
                                               pending=effective.get("pending_spans", ())),
            "evidence_status": "current" if current else "historical",
            "origin_source": origin, "dispositions": dispositions,
            "successor_task_id": successor["child_task_id"] if successor is not None else None,
            "original": archived,
            "revision_history_truncated": len(rows) > _HISTORY_LIMIT,
            "revision_history": [{"source_id": row["source_id"], "revision": row["revision"],
                                  "changes": json.loads(row["changes"]) if row["changes"] is not None else None}
                                 for row in reversed(rows[:_HISTORY_LIMIT])],
            "verified_fact_count": sum(fact["evidence_status"] == "verified" for fact in facts.values())}


def _visible_dispositions(connection, scope, original, discarded, revision):
    inherited = {decision["fact_id"]: decision for decision in original.get("inherited_dispositions", ())}
    if not discarded:
        return list(inherited.values())
    key = original["result_id"]
    source = original["source"]
    revisions = {source["source_id"]: source["revision"]}
    sources = json.dumps(sorted({decision["source_id"] for decision in discarded}))
    rows = connection.execute(
        """SELECT source_id, revision FROM mechanics_revision
           WHERE workspace_id=? AND project_id=? AND result_id=? AND source_id IN (SELECT value FROM json_each(?))""",
        (*scope, key, sources),
    ).fetchall()
    revisions.update((row["source_id"], row["revision"]) for row in rows)
    for decision in discarded:
        if revisions.get(decision["source_id"], 2**63) <= revision:
            inherited.setdefault(decision["fact_id"], decision)
    return list(inherited.values())
