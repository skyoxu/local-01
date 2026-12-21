"""ADR-0054. Refine individual checks without changing the signed gate contract."""
from .playable_audit import resource_review
from .playable_depth import cached_explore, static_conflicts


def _open_counter(start, initial, steps):
    # An unconditional unbounded tick at entry cannot yield a finite proof
    # within budget. Keep fast witnesses rather than materializing this chain.
    for _, dest, _, guards, updates, mode, _ in steps[start]:
        if dest != start or guards or len(updates) != 1 or mode != "deterministic":
            continue
        key, op, n = updates[0]
        if op in ("+=", "-=") and type(n) is int and n and type(initial.get(key)) is int:
            return True
    return False


def refine(report, parsed, declared):
    start, targets, exits, initial, resources, steps, modes, _, _, incomplete = parsed
    checks = report["checks"]
    if report.get("omitted"):
        return
    review = resource_review(steps, resources, declared)
    if review and checks["B6"] != "block":
        report["resource_review"] = review
        checks["B6"] = "warning"
    if (report["scope"] == "complete" and checks["B3"] != "block") or "unknown" in modes.values():
        return
    if static_conflicts(steps, modes) and checks["B3"] == "warning":
        checks["B3"] = "scoped"
        report["conflict_method"] = "static"
    if report["scope"] == "limit" and _open_counter(start[0], initial, steps):
        report["depth"] = {"status": "open_counter"}
        return
    proof = cached_explore(start[0], initial, resources, steps, exits, targets)
    report["depth"] = proof
    if proof["status"] != "exhausted":
        return
    # Positive evidence from an open model can never certify the entire game.
    # Keep any prior blocking decision and do not upgrade ambiguous evidence.
    def scoped(code, established):
        if established and checks[code] == "warning":
            checks[code] = "scoped"

    scoped("B2", exits and "exits" not in incomplete and proof["without_exit"] == 0)
    scoped("B3", not proof["conflicts"])
    scoped("B4", targets and "targets" not in incomplete and set(targets) <= set(proof["targets"]))
    scoped("B5", "exits" not in incomplete and not proof["stalls"])
    if report.get("missing_values"):
        # No omitted reads here. A late assignment can be outside the quick frontier.
        report["missing_values"] = proof["unassigned"].copy()
    scoped("B6", resources and not review and not proof["unassigned"] and not proof["shortages"]
           and not report.get("missing_values") and "exits" not in incomplete)
