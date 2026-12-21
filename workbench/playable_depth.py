"""ADR-0054. Independent finite-model checks, separate from raw path witnesses."""
from collections import Counter, OrderedDict, deque
from hashlib import sha256
from threading import Lock

from .playable_projection import project
from .playable_terms import advance

STATE_LIMIT = 262144
RULE_LIMIT = 1048576
CELL_LIMIT = 2400000
_CACHE = OrderedDict()
_LOCK = Lock()


def _disjoint(left, right):
    """Only rule out overlap using literal integer intervals on the same key."""
    intervals = {}
    for k, op, n in left + right:
        if type(n) is not int or op == "!=":
            continue
        lo, hi = intervals.get(k, (float("-inf"), float("inf")))
        if op in (">", ">=", "=", "=="):
            lo = max(lo, n + (op == ">"))
        if op in ("<", "<=", "=", "=="):
            hi = min(hi, n - (op == "<"))
        if lo > hi:
            return True
        intervals[k] = lo, hi
    return False


def static_conflicts(steps, modes):
    """Check event groups without assuming every event is deterministic."""
    if "unknown" in modes.values():
        return False
    for origin, rows in steps.items():
        prior = {}
        for event, _, _, guards, *_ in rows:
            if modes[origin, event] != "deterministic":
                continue
            others = prior.setdefault(event, [])
            if any(not _disjoint(g, guards) for g in others):
                return False
            others.append(guards)
    return True


def _finish(incoming, terminals):
    reached = set(terminals)
    queue = deque(reached)
    while queue:
        for parent in incoming[queue.popleft()]:
            if parent not in reached:
                reached.add(parent)
                queue.append(parent)
    return len(incoming) - len(reached)


def _certain_evidence(incoming, nodes, keys, resources):
    """Only needed on a collision, when projection is already disabled."""
    children = [[] for _ in nodes]
    for child, parents in enumerate(incoming):
        for parent in parents:
            children[parent].append(child)
    reached, queue = {0}, deque([0])
    seen, assigned = set(), set()
    while queue:
        pos = queue.popleft()
        loc, data = nodes[pos]
        seen.add(loc)
        if not resources <= assigned:
            assigned.update(k for k, v in zip(keys[loc], data) if v is not None)
        for child in children[pos]:
            if child not in reached:
                reached.add(child)
                queue.append(child)
    return seen, assigned


def explore(start, initial, resources, steps, exits, targets, *,
            limit=STATE_LIMIT, budget=RULE_LIMIT, compress=True):
    projection = project(start, initial, steps, resources) if compress else None
    if projection is None:
        names = set(initial) | {k for rows in steps.values() for row in rows for k, _, _ in row[4]}
        if len(names) > 64:
            return {"status": "variable_limit"}
        labels = tuple(sorted(names))
        keys = {loc: labels for loc in set(steps) | {r[1] for rows in steps.values() for r in rows}}
        graph = {loc: [(e, d, g, u, mode, i) for e, d, _, g, u, mode, i in rows]
                 for loc, rows in steps.items()}
        hidden = []
    else:
        graph, keys, hidden = projection
    # Preserve distinct outcomes even if the differing writes would be dead.
    if compress and any(n > 1 for n in Counter((loc, row[0]) for loc, rows in steps.items()
                                               for row in rows if row[5] == "deterministic").values()):
        return explore(start, initial, resources, steps, exits, targets,
                       limit=limit, budget=budget, compress=False)
    limit = min(limit, CELL_LIMIT // (1 + max(map(len, keys.values()), default=0)))

    def encode(loc, values):
        return loc, tuple(map(values.get, keys.get(loc, ())))

    root = encode(start, initial)
    ids = {root: 0}
    nodes = [root]
    incoming = [[]]
    terminals, seen, assigned = set(), set(), set(initial)
    tested = stalls = shortages = conflicts = 0
    used = set()

    def summary(status):
        return dict(status=status, states=len(ids), evaluations=tested, hidden=hidden,
                    state_limit=limit, rule_limit=budget, conflicts=conflicts, stalls=stalls,
                    shortages=shortages, targets=sorted(set(targets) & seen),
                    unassigned=sorted(resources - assigned), rules=len(used))

    # Append to the list while iterating: positions are also compact predecessor IDs.
    for pos, (loc, data) in enumerate(nodes):
        seen.add(loc)
        if loc in exits:
            terminals.add(pos)
        values = {k: v for k, v in zip(keys.get(loc, ()), data) if v is not None}
        taken, results, ambiguous, changes = set(), {}, set(), []
        progress = short = False
        for event, dest, guards, updates, mode, index in graph.get(loc, ()):
            if event in taken:
                continue
            if tested >= budget:
                return summary("rule_limit")
            tested += 1
            if mode == "unknown":
                return summary("ambiguous")
            try:
                after, failed = advance(values, guards, updates, resources)
            except (KeyError, ValueError):
                return summary("invalid")
            if failed:
                if all(k in resources and op in (">", ">=", "=", "==") and values[k] < val
                       for k, op, val in failed):
                    short = True
                continue
            used.add(index)
            assigned.update(k for k, _, _ in updates)
            if mode == "ordered":
                taken.add(event)
            child = encode(dest, after)
            if mode == "deterministic" and results.setdefault(event, child) != child:
                ambiguous.add(event)
                conflicts += 1
            idx = ids.get(child)
            if idx is None:
                if len(nodes) >= limit:
                    return summary("state_limit")
                idx = len(nodes)
                ids[child] = idx
                nodes.append(child)
                incoming.append([])
            if pos != idx:
                changes.append((event, idx))
        # Retain possible states for universal checks. Only unambiguous events
        # can prove progress, recovery or reachability, including the first match.
        for event, idx in changes:
            if event not in ambiguous:
                progress = True
                incoming[idx].append(pos)
        if not progress and loc not in exits:
            stalls += 1
            shortages += int(short)
    if conflicts:
        seen, assigned = _certain_evidence(incoming, nodes, keys, resources)
    result = summary("exhausted")
    if exits:
        result["without_exit"] = _finish(incoming, terminals)
    return result


def cached_explore(start, initial, resources, steps, exits, targets):
    """Only cache summary counts for an exact parsed input. Never retain state graphs."""
    signature = repr((start, sorted(initial.items()), sorted(resources), list(steps.items()),
                      sorted(exits), sorted(targets))).encode("utf8")
    key = sha256(signature).digest()
    with _LOCK:
        if key not in _CACHE:
            _CACHE[key] = explore(start, initial, resources, steps, exits, targets)
            if len(_CACHE) > 16:
                _CACHE.popitem(last=False)
        _CACHE.move_to_end(key)
        return {k: list(v) if isinstance(v, list) else v for k, v in _CACHE[key].items()}
