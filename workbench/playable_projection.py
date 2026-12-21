"""ADR-0054. Conservative state projection for bounded, read-only verification."""
from collections import defaultdict, deque

from .playable_audit import reads
from .playable_terms import advance


def _safe_counters(start, initial, steps, resources, candidates, phases):
    """Check all writes on an overapproximation before dropping a single counter.

    Follow only constant phase guards. Every other branch remains possible,
    including ordered fallbacks. This catches missing initialization, overflow
    and unsafe increments. If the abstraction grows too large retain all writes.
    """
    if not candidates:
        return set()
    retain = candidates | phases
    scoped = defaultdict(list)
    for origin, rows in steps.items():
        for _, dest, _, guards, updates, *_ in rows:
            tests = [g for g in guards if g[0] in phases and type(g[2]) is int]
            writes = [u for u in updates if u[0] in retain]
            scoped[origin].append((dest, tests, writes))
    root = start, tuple(sorted((k, v) for k, v in initial.items() if k in retain))
    seen = {root}
    queue = deque([root])
    budget = 16384
    while queue:
        origin, values = queue.popleft()
        before = dict(values)
        for dest, tests, writes in scoped[origin]:
            budget -= 1
            if budget < 0 or len(seen) > 2048:
                return set()
            try:
                after, failed = advance(before, tests, writes, resources)
            except (ValueError, KeyError):
                return set()
            if not failed:
                node = dest, tuple(sorted(after.items()))
                if node not in seen:
                    seen.add(node)
                    queue.append(node)
    return candidates


def project(start, initial, steps, resources):
    """Keep guard/operand dependencies and preserve assignment type checks."""
    names = set(initial)
    needed = set(resources)
    symbolic = {key for key, value in initial.items() if type(value) is not int}
    nonconstant, variable_rhs, tested = set(), set(), set()
    for rows in steps.values():
        for _, _, _, guards, updates, *_ in rows:
            for term in guards:
                tested.add(term[0])
                needed.add(term[0])
                needed.update(reads(term))
            for key, op, value in updates:
                names.add(key)
                # Only the implicit old value in a literal delta is eligible.
                needed.update(reads((key, "=", value)))
                if type(value) is not int:
                    variable_rhs.add(key)
                if op != "=":
                    nonconstant.add(key)
                elif isinstance(value, str):
                    symbolic.add(key)
    if len(names) > 64:
        # Removing a key here might suppress a real runtime size error.
        return None
    phases = tested - symbolic - nonconstant - variable_rhs
    candidates = names - needed - symbolic - variable_rhs
    hidden = _safe_counters(start, initial, steps, resources, candidates, phases)
    reduced, live, links = defaultdict(list), defaultdict(set), []
    for origin, rows in steps.items():
        for event, dest, _, guards, updates, mode, index in rows:
            effects = [t for t in updates if t[0] not in hidden]
            reduced[origin].append((event, dest, guards, effects, mode, index))
            live[origin].update(symbolic)
            for term in guards + effects:
                live[origin].update(reads(term))
            live[origin].update(t[0] for t in guards)
            links.append((origin, dest, {t[0] for t in effects}))
    # Backwards liveness: a numeric value overwritten on every path before
    # use cannot affect subsequent guards, arithmetic or assignment types.
    changed = True
    while changed:
        changed = False
        for origin, dest, writes in links:
            extra = live[dest] - writes - live[origin]
            if extra:
                live[origin].update(extra)
                changed = True
    keys = {loc: tuple(sorted(keys & names)) for loc, keys in live.items()}
    return reduced, keys, sorted(hidden)
