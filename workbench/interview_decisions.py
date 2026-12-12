"""Recognize only explicitly scoped other decisions recorded with an author's answer (AD-1, AD-4)."""

from .paths import ProjectError


def selection(candidate, choice):
    return {"candidate_id": candidate["id"], "scope": candidate["topic"], "entity": candidate["subject"],
            "conditions": [source["excerpt"] for source in candidate["sources"]], "choice": choice}


def _matches(candidate, supplied):
    if not isinstance(supplied, dict):
        return False
    option = supplied.get("choice")
    return isinstance(option, str) and option in candidate["choices"] and supplied == selection(candidate, option)


def validate_related(submitted, candidates, prerequisite):
    if not isinstance(submitted, list):
        raise ProjectError("invalid_request", "Select related decisions from the current interview.")
    allowed = {item["id"]: item for item in candidates if prerequisite in item["prerequisites"]}
    seen = set()
    for supplied in submitted:
        key = supplied.get("candidate_id") if isinstance(supplied, dict) else None
        if not isinstance(key, str) or key in seen or key not in allowed or not _matches(allowed[key], supplied):
            raise ProjectError("interview_changed", "Review the current scope, original conditions and option before confirming.")
        seen.add(key)
    return submitted


def confirmed(candidate, previous):
    """Match the creator-selected option, entity, scope and exact current conditions."""
    matches = {}
    for key in candidate["prerequisites"]:
        prior = previous.get(key)
        if not prior:
            continue
        for supplied in prior.get("related_decisions", ()):
            if _matches(candidate, supplied):
                matches[supplied["choice"]] = key
    if len(matches) != 1:
        return None
    answer, prior_key = next(iter(matches.items()))
    return {"prior_candidate_id": prior_key, "answer": answer}
