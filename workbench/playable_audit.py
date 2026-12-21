"""Diagnostics for extracted rules. No names or unproven preconditions are inferred."""


def reads(term):
    key, op, rhs = term
    if op != "=":
        yield key
    if isinstance(rhs, tuple):
        for item in rhs[::2]:
            if isinstance(item, str):
                yield item
    elif isinstance(rhs, str):
        # A symbol can also be a label. Overestimate possible uses conservatively.
        yield rhs


def untested_counters(steps):
    """Counters updated over time without a data path to any decision."""
    needed, counters, assignments = set(), set(), []
    for branches in steps.values():
        for _, _, _, guards, updates, _, _ in branches:
            for term in guards:
                needed.add(term[0])
                needed.update(reads(term))
            for term in updates:
                key, op, _ = term
                if op in ("+=", "-="):
                    counters.add(key)
                assignments.append((key, set(reads(term))))
    while True:
        before = len(needed)
        for key, inputs in assignments:
            if key in needed:
                needed.update(inputs)
        if len(needed) == before:
            return sorted(counters - needed)


def resource_review(steps, resources, declared):
    """ADR-0054. Separate an unused counter from a proven missing prerequisite."""
    counters = set(untested_counters(steps))
    # A closed description may include telemetry. On an open description
    # we cannot tell which independent balances were meant to gate actions.
    return sorted(counters & resources if declared else counters)
