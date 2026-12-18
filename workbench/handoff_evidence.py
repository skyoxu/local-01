"""Assemble current creator-review evidence (E05.1, AD-1, AD-5, ADR-0032)."""

from collections import deque
import json
import re
from unicodedata import normalize

from . import design_portfolio, mechanics_state, pillar_feedback, pillars_decisions, pillars_state
from .design_projection import _result_id
from .gds_sources import _present
from .mechanics import MECHANICS_ROLE, MechanicSource, _key
from .mechanics_anchors import _DocumentAnchors
from .paths import ProjectError
from .pillar_evidence import substantive_roles
from .pillars import PILLAR_ROLE


RESULT_FIELDS = ("mechanics_result_id", "pillar_result_id", "ux_result_id")
SELECTION_FIELDS = {*RESULT_FIELDS, "mechanic_ids"}
_RESULT_ID = re.compile(r"[a-f0-9]{64}")
_DIRECTION = ("visual", "interaction")
_TASK_TABLES = ("executor_parent_result", "executor_task", "executor_attempt")
_DIRECTION_PLACEHOLDER = re.compile(
    r"tbd|tbc|tba|todo|to be (?:determined|confirmed|added)|placeholder|待定|待补充?|待确认|未定|暂无", re.I,
)
_DIRECTION_LABEL = re.compile(r"^[\w &/-]+:\s*")
_DIRECTION_NOTE = re.compile(r"(?:\s*\([^()]*\))+\s*$")


def selection_fields(body):
    selection = {field: body.get(field) for field in RESULT_FIELDS}
    for value in selection.values():
        if value is not None and (not isinstance(value, str) or not _RESULT_ID.fullmatch(value)):
            raise ProjectError("invalid_review_selection", "Use an exact result ID from the current review choices.")
    mechanics = body.get("mechanic_ids", [])
    try:
        if not isinstance(mechanics, list) or len(mechanics) > 64:
            raise ValueError("Expected a list of up to 64 mechanic IDs.")
        identities = {_key(identity) for identity in mechanics}
    except ValueError as error:
        raise ProjectError("invalid_review_selection", "Send up to 64 mechanic IDs from the selected extraction.") from error
    if len(identities) != len(mechanics):
        raise ProjectError("invalid_review_selection", "Select each mechanic ID only once.")
    if mechanics and selection["mechanics_result_id"] is None:
        raise ProjectError("invalid_review_selection", "Select an extraction before choosing its mechanics.")
    selection["mechanic_ids"] = mechanics
    return selection


def composition(connection, scope, source, documents, body, rules, *, unavailable=None, observe_ux=None):
    selection = selection_fields(body)
    mechanics, pillars, ux_pairs = {}, {}, []
    gdd = {category: [] for category in _DIRECTION}
    blockers = []
    if source is None:
        if unavailable is None and any(selection.values()):
            raise ProjectError("invalid_review_selection", "Select the exact current GDD before selecting evidence.")
        blockers.append({"code": "source_required", "reason": "Select a current GDD and its revision."})
    else:
        mechanics = _mechanics(connection, scope, source)
        pillars = _pillars(connection, scope, source)
        portfolio = design_portfolio.bound_evidence(connection, scope, _pillar_source(source), documents,
                                                   selected_ux=selection["ux_result_id"], observe_ux=observe_ux)
        gdd, ux_pairs = portfolio["gdd"], portfolio["ux_options"]
        blockers.extend(_rule_blockers(rules))

    ux_choices = {pair["result_id"]: pair for pair in ux_pairs}
    if unavailable is not None:
        _recover_selection(selection, unavailable, mechanics, pillars, ux_choices)
    extraction = _choice(mechanics, selection["mechanics_result_id"], "mechanics extraction")
    pillar = _choice(pillars, selection["pillar_result_id"], "pillar review")
    ux = _choice(ux_choices, selection["ux_result_id"], "native UX pair")
    chosen_mechanics = None
    chosen_pillars = None
    if source is not None:
        chosen_mechanics, mechanical_blockers = _selected_mechanics(extraction, selection["mechanic_ids"], source, documents[0])
        chosen_pillars, pillar_blockers = _selected_pillars(pillar, documents[0].text, extraction)
        blockers.extend((*mechanical_blockers, *pillar_blockers, *_direction_blockers(gdd, ux)))
    return {
        "selection": selection,
        "choices": {"mechanics": [_extraction_choice(result) for result in mechanics.values()],
                    "pillars": [{**_identity(result), "mechanics_revision": result["mechanics_revision"]}
                                for result in pillars.values() if not extraction or
                                result["mechanics_revision"]["result_id"] == extraction["result_id"]],
                    "ux": [{**_identity(pair), "source": pair["source"]} for pair in ux_pairs]},
        "mechanics": chosen_mechanics, "pillars": chosen_pillars, "direction": {"gdd": gdd, "ux": ux},
        "ready_for_review": not blockers, "blockers": blockers,
    }


def _recover_selection(selection, unavailable, mechanics, pillars, ux):
    """Leave unavailable choices empty for re-review without substituting new candidates."""
    for field, choices in zip(RESULT_FIELDS, (mechanics, pillars, ux)):
        selected = selection[field]
        if selected is not None and selected not in choices:
            unavailable[field] = selected
            selection[field] = None
    extraction = mechanics.get(selection["mechanics_result_id"])
    available = {item["id"] for item in extraction["mechanisms"]} if extraction is not None else set()
    missing = sorted(set(selection["mechanic_ids"]) - available)
    if missing:
        unavailable["mechanic_ids"] = missing
        selection["mechanic_ids"] = [item for item in selection["mechanic_ids"] if item in available]


def _pillar_source(source):
    return {"source_id": source["id"], "revision": source["revision"], "filename": source["filename"],
            "sha256": source["sha256"]}


def _completed_results(connection, scope, source, role, *, carry=False):
    # Only mechanics can be carried across an accepted edit by its verified lineage.
    carried = """OR EXISTS (
        SELECT 1 FROM mechanics_revision AS carried WHERE carried.workspace_id=result.workspace_id
           AND carried.project_id=result.project_id AND carried.result_id=result.result_id
           AND carried.source_id=? AND carried.revision=?)""" if carry else ""
    key = (source["id"], source["revision"])
    rows = connection.execute(
        f"""SELECT task.*, result.result_id, result.payload FROM executor_parent_result AS result
            JOIN executor_task AS task USING (workspace_id, project_id, task_id)
            JOIN executor_attempt AS attempt USING (workspace_id, project_id, task_id, operation_id)
            WHERE workspace_id=? AND project_id=? AND task.role=?
              AND task.status='completed' AND length(task.session_id)>0
              AND ((json_extract(result.payload, '$.source.source_id')=?
                    AND json_extract(result.payload, '$.source.revision')=?) {carried})
            ORDER BY result.sequence""",
        (*scope, role, *key, *(key if carry else ())),
    )
    for row in rows:
        result = json.loads(row["payload"])
        if (result.get("result_id") == row["result_id"] == _result_id(row)
                and result.get("base_revision") == row["base_revision"] and result.get("current_revision") is True):
            yield row["task_id"], result


def _mechanics(connection, scope, source):
    tables = (*_TASK_TABLES, "executor_mechanics", "executor_mechanics_recheck",
              "executor_mechanics_discard", "mechanics_revision", "mechanics_successor")
    if not all(_present(connection, table) for table in tables):
        return {}
    choices = {}
    key = (source["id"], source["revision"])
    for task_id, result in _completed_results(connection, scope, source, MECHANICS_ROLE, carry=True):
        try:
            saved = mechanics_state.load(connection, scope, task_id)
            if result.get("source") != saved.metadata:
                continue
            pillar_feedback.require_publication(connection, scope, task_id, result, saved)
            current = mechanics_state.history(connection, scope, result, key)
        except ProjectError:
            continue
        if (current["current_revision"] and current["source"]["sha256"] == source["sha256"]
                and (current["source"]["source_id"], current["source"]["revision"]) == key):
            choices[result["result_id"]] = {**current, "task_id": task_id}
    return choices


def _pillars(connection, scope, source):
    if not all(_present(connection, table) for table in (*_TASK_TABLES, "executor_pillars", "pillar_disposition")):
        return {}
    choices = {}
    exact = _pillar_source(source)
    for task_id, result in _completed_results(connection, scope, source, PILLAR_ROLE):
        if result.get("source") != exact or not result.get("mechanics_revision"):
            continue
        try:
            saved = pillars_state.load(connection, scope, task_id)
        except (ProjectError, TypeError, KeyError, ValueError):
            continue
        if saved.metadata != exact or saved.binding != result["mechanics_revision"]:
            continue
        current = pillars_decisions.history(connection, scope, task_id, result)
        if current["can_dispose"]:
            choices[result["result_id"]] = {**current, "task_id": task_id}
    return choices


def _identity(result):
    return {field: result[field] for field in ("task_id", "result_id")}


def _extraction_choice(result):
    return {**_identity(result), "source": result["source"], "origin_source": result["origin_source"],
            "mechanics": [{field: mechanic[field] for field in ("id", "title")} for mechanic in result["mechanisms"]]}


def _choice(choices, selected, label):
    if selected is None:
        return None
    if selected not in choices:
        raise ProjectError("review_evidence_mismatch", f"Select a current {label} for this exact GDD and project.")
    return choices[selected]


def _selected_mechanics(extraction, selected_ids, source, document):
    if extraction is None:
        return None, [{"code": "mechanics_result_required", "reason": "Select a current mechanics extraction."}]
    choices = {item["id"]: item for item in extraction["mechanisms"]}
    if not choices.keys() >= set(selected_ids):
        raise ProjectError("review_evidence_mismatch", "Select mechanic IDs from the chosen current extraction.")
    projected, blockers = [], []
    if not selected_ids:
        blockers.append({"code": "mechanics_required", "reason": "Select one or more mechanics from the extraction."})
    facts_by_id = {fact["id"]: (item["id"], fact) for item in choices.values() for fact in item["facts"]}
    anchors = (_DocumentAnchors(MechanicSource(source["id"], source["revision"], document))
               if selected_ids and (extraction.get("review_lines") or extraction.get("pending_spans")) else None)
    used_facts, used_quantities = set(), set()
    for identity in selected_ids:
        item = choices[identity]
        verified = [fact for fact in item["facts"] if _fact_verified(fact)]
        if any(not _valid_citations(fact, source, document) for fact in verified):
            blockers.append({"code": "mechanic_evidence_damaged", "mechanic_id": identity,
                             "reason": "Recheck the mechanic citations against the selected GDD."})
            verified = [fact for fact in verified if _valid_citations(fact, source, document)]
        active = [fact for fact in item["facts"] if fact["evidence_status"] not in {"discarded", "withdrawn"}]
        pending = [_pending_fact(fact) for fact in active if not _fact_verified(fact)]
        if not verified:
            blockers.append({"code": "mechanic_evidence_required", "mechanic_id": identity,
                             "reason": "The selected mechanic has no current verified fact."})
        outcomes = [fact for fact in item["facts"] if fact["kind"] == "result" and fact["status"] == "explicit"]
        if outcomes and not any(_fact_verified(fact) for fact in outcomes):
            blockers.append({"code": "mechanic_outcome_required", "mechanic_id": identity,
                             "fact_ids": [fact["id"] for fact in outcomes],
                             "reason": "The selected mechanic's documented outcome needs current verified evidence."})
        blockers.extend({"code": "mechanic_fact_pending", "mechanic_id": identity, "fact_id": fact["id"],
                         "status": fact["evidence_status"],
                         "reason": fact.get("review_reason") or fact["detail"] or "A current source citation is required."}
                        for fact in pending)
        dependencies = _prerequisites(active, facts_by_id)
        prerequisites = []
        for fact_id, owner, fact in dependencies:
            current = fact is not None and _fact_verified(fact) and _valid_citations(fact, source, document)
            entry = {"mechanic_id": owner, "id": fact_id, "evidence_status": "missing"}
            if fact is not None:
                entry.update(_pending_fact(fact), sources=fact["sources"] if current else [])
                used_quantities.add(fact["quantity_id"])
            prerequisites.append(entry)
            if not current:
                blockers.append({"code": "mechanic_prerequisite_pending", "mechanic_id": identity,
                                 "prerequisite_mechanic_id": owner, "fact_id": fact_id,
                                 "status": entry["evidence_status"], "reason": "Verify the required prerequisite fact."})
        evidence_scope = [*item["facts"], *(fact for _, _, fact in dependencies if fact is not None)]
        review_lines, pending_spans = _scoped_passages(extraction, anchors, evidence_scope)
        unresolved = pending_spans or (review_lines if not extraction.get("pending_spans")
                                       and not extraction.get("review_progress") else [])
        if unresolved:
            blockers.append({"code": "mechanic_passage_pending", "mechanic_id": identity,
                             "lines": sorted({entry["line"] for entry in unresolved}),
                             "reason": "Review these unresolved passages in the selected mechanic's evidence scope."})
        used_facts.update(fact["id"] for fact in evidence_scope)
        used_quantities.update(fact["quantity_id"] for fact in active)
        citations = [ref for fact in verified if fact["kind"] == "scope" for ref in fact["sources"]]
        projected.append({"id": identity, "title": item["title"], "facts": verified, "pending_facts": pending,
                          "prerequisites": prerequisites, "review_lines": review_lines, "pending_spans": pending_spans,
                          "scope": {"source": source, **_mechanic_scope(extraction, citations)}})

    return {**_identity(extraction), "source": extraction["source"], "origin_source": extraction["origin_source"],
            "mechanisms": projected, "quantities": [item for item in extraction["quantities"] if item["id"] in used_quantities],
            "dispositions": [receipt for receipt in extraction["dispositions"] if receipt["fact_id"] in used_facts]}, blockers


def _valid_citations(fact, source, document):
    try:
        return all(ref["source_id"] == source["id"] and ref["sha256"] == document.sha256
                   and 0 <= ref["start"] < ref["end"] <= len(document.text)
                   and document.text[ref["start"]:ref["end"]] == ref["excerpt"] for ref in fact["sources"])
    except (KeyError, TypeError):
        return False


def _fact_verified(fact):
    return fact["evidence_status"] == "verified" and bool(fact["sources"])


def _pending_fact(fact):
    view = {key: fact[key] for key in ("id", "kind", "detail", "evidence_status", "status", "depends_on", "quantity_id")}
    if "review_reason" in fact:
        view["review_reason"] = fact["review_reason"]
    return view


def _prerequisites(facts, by_id):
    """Follow only the exact prerequisite IDs in the bound extraction."""
    pending = deque(identity for fact in facts for identity in fact["depends_on"])
    seen, result = set(), []
    while pending:
        identity = pending.popleft()
        if identity in seen:
            continue
        seen.add(identity)
        owner, fact = by_id.get(identity, (None, None))
        result.append((identity, owner, fact))
        if fact is not None:
            pending.extend(fact["depends_on"])
    return result


def _scoped_passages(extraction, anchors, facts):
    if anchors is None:
        return [], []
    lines = {ref["line"] for fact in facts for ref in (*fact["sources"], *fact.get("review_sources", ()))}
    lines.update(line for fact in facts for line in fact.get("review_origins", ()))
    if row := extraction.get("focused_rule"):
        lines.add(row["line"])
    scoped = anchors.expand(lines)
    metadata = anchors.metadata
    source = {key: metadata[key] for key in ("source_id", "revision", "name", "sha256", "offset_unit")}

    def passage(line, start, end):
        offset, text, _ = anchors.lines[line - 1]
        return {**source, "line": line, "start": offset + start, "end": offset + end, "excerpt": text[start:end]}

    review = [passage(line, 0, len(anchors.text[line - 1])) for line in extraction.get("review_lines", ()) if line in scoped]
    pending = [passage(line, start, end) for line, spans in extraction.get("pending_spans", ()) if line in scoped
               for start, end in spans]
    return review, pending


def _mechanic_scope(extraction, citations):
    if row := extraction.get("focused_rule"):
        return {"kind": "table_row", **row, "citations": citations}
    return {"kind": "documented" if citations else "selected_gdd", "citations": citations}


def _selected_pillars(result, text, extraction):
    if result is None:
        return None, [{"code": "pillar_review_required", "reason": "Select a current pillar evaluation."}]
    binding = result["mechanics_revision"]
    if not extraction or _identity(extraction) != _identity(binding):
        return None, [{"code": "pillar_revision_mismatch",
                       "reason": "Select the completed review for this exact mechanics revision."}]
    review = result["pillar_review"]
    history = result["dispositions"]
    latest = {receipt["finding_id"]: receipt for receipt in history}
    blockers = [{"code": "pillar_source_insufficient", "evidence_kind": kind,
                 "reason": f"The selected GDD has no substantive {kind} passage for SPINE."}
                for kind in sorted({"pillar", "premise", "mechanic"} - substantive_roles(text))]
    # AD-10: the review is required. The creator may leave every opinion unresolved.
    return {**_identity(result), "source": result["source"], "evaluation": review, "mechanics_revision": binding,
            "dispositions": history, "latest_dispositions": latest}, blockers


def _direction_blockers(gdd, ux):
    supplement = {item["category"]: item["excerpts"] for item in ux["artifacts"]} if ux else {}
    return [{"code": f"{category}_evidence_required",
             "reason": f"Provide cited {category} evidence in the GDD or an explicitly selected native UX pair."}
            for category in _DIRECTION
            if not any(_substantive_direction(ref["excerpt"]) for ref in (*gdd[category], *supplement.get(category, ())))]


def _substantive_direction(excerpt):
    text = normalize("NFKC", excerpt).strip()
    text = re.sub(r"^(?:#{1,6}|[-+*]|\d+[.)])\s+", "", text)
    text = re.sub(r"[*_\x60]", "", text)
    text = _DIRECTION_LABEL.sub("", text, count=1).strip(" .!?;:。…")
    if _DIRECTION_PLACEHOLDER.fullmatch(_DIRECTION_NOTE.sub("", text).strip()):
        return False
    text = text.strip(" .!?;:。…[](){}<>")
    return any(character.isalnum() for character in text) and _DIRECTION_PLACEHOLDER.fullmatch(text) is None


def _rule_blockers(rules):
    from .prototype_gate import numeric_only
    blockers = []
    for layer, evidence in rules["layers"].items():
        state = evidence["applicability"], evidence["status"]
        clean = state == ("applicable", "pass") and all(finding["status"] == "pass" for finding in evidence["findings"])
        excluded = (layer != "G1" and state == ("excluded", "not_applicable") and evidence["reason"].strip()
                    and any(finding["code"] == "explicit_exclusion" and finding["status"] == "not_applicable"
                            and finding["sources"] for finding in evidence["findings"]))
        if not rules["receipt"] or not (clean or excluded or numeric_only(layer, evidence)):
            blockers.append({"code": "rule_evidence_required", "layer": layer, "status": evidence["status"],
                             "applicability": evidence["applicability"], "reason": evidence["reason"]})
    return blockers
