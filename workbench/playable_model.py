"""ADR-0046. Finite state checks on source-bound observations. No code evaluation."""
from collections import defaultdict, deque
from .playable_frontier import Frontier
from .playable_terms import advance, normalize_update, parse


_SCHEMA_STRING = {"type": "string"}


def _array(item=_SCHEMA_STRING):
    return {"type": "array", "items": item}


def _obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


_MODES = ("deterministic", "ordered", "random", "choice", "unknown")
SCHEMA = {"anyOf": [{"type": "null"}, _obj(
    initial=_SCHEMA_STRING, initial_fact=_SCHEMA_STRING, complete={"type": "boolean"},
    values=_array(), resources=_array(), targets=_array(_obj(state=_SCHEMA_STRING, fact=_SCHEMA_STRING)),
    exits=_array(_obj(state=_SCHEMA_STRING, fact=_SCHEMA_STRING)),
    steps=_array(_obj(origin=_SCHEMA_STRING, event=_SCHEMA_STRING, destination=_SCHEMA_STRING,
                      facts=_array(), guards=_array(), updates=_array(), mode={"type": "string", "enum": list(_MODES)}))
)]}
PROMPT = (
    " Also include playability, null for focused/partial revisions or if no supported state model is documented. "
    "For a full GDD use {initial,initial_fact,complete,values,resources,targets,exits,steps}. "
    "Use short symbolic names. initial is the entry state and initial_fact its explicit fact ID. "
    "targets and exits are arrays of {state,fact} for required milestones and allowed terminal/recovery states "
    "with explicit fact IDs. Include a required restart as a separate milestone after the restart event. "
    "Never require a win, exit or restart unless specified. values lists initial variable assignments like "
    "coins=1,mode=day,ready=true. resources lists consumable variable names. Each step is "
    "{origin,event,destination,facts,guards,updates,mode}. facts lists supporting explicit fact IDs. "
    "guards are AND strings like coins>=1 or mode=day. updates like coins-=1 or ready=false. "
    "Use empty arrays when unused. Use one mode per (origin,event) group. Use deterministic for "
    "one outcome, ordered for first matching rule (preserve source order and put the fallback last), "
    "random for possible random outcomes, choice for player-selected options. Use unknown if ambiguous. "
    "Set complete true ONLY for exhaustive closed rules including all routes, "
    "starting values and recovery options for the modeled scope. Never invent a default or goal. "
    "Assign each resource before use, at its documented start or reset transition. Supply explicit fact IDs "
    "for those updates. Use each update key once per step. Integer operands may use a variable or one sum or "
    "difference of two variables or integers. All updates read the same pre-event state. "
    "Audit every action against its cited prerequisites. Encode documented ownership, availability, "
    "unlock, phase and cost guards on use. Distinguish possession from current availability. "
    "Trace each prerequisite through initialization, acquisition, consumption, carry-over and reset. "
    "List every documented numeric prerequisite or consumable in resources, including quantities that "
    "gate actions without being spent. Trace each producer to consumers and each restricted action back "
    "to its source. Cite both the availability condition and the effect. Distinguish total stock, currently "
    "usable stock and spent or reserved stock when the source does. Model transfers, exhaustion and "
    "replenishment explicitly. Use separate guards for eligibility and affordability. Never assume all "
    "owned options are usable, nor that a missing quantity is zero. Omit telemetry-only counters. "
    "If a required quantity cannot be tracked, set complete false and flag the affected event as unknown. "
    "Check that changing quantities affect the documented decisions. Do not rely on event names to "
    "enforce conditions. Attach outcome checks to the events that can trigger them, preserving priority. "
    "For unsupported prerequisites or uncertain outcomes mark the model incomplete and use unknown "
    "for ambiguous events. Do not invent a guard or add an unsupported fallback."
)
_CODES = ("B1", "B2", "B3", "B4", "B5", "B6")


def _need(valid):
    if not valid:
        raise ValueError("Incomplete finite model")


def _name(x):
    _need(isinstance(x, str) and 0 < len(x) <= 70 and x.isprintable())
    return x


def _list(value, limit=64):
    _need(isinstance(value, list) and len(value) <= limit)
    return value


def _terms(values, allowed):
    for text in _list(values, 24):
        yield parse(_name(text), allowed)


def _parse(model, verified):
    def fact(key):
        _need(_name(key) in verified)
        return key

    start = _name(model["initial"]), fact(model["initial_fact"])
    _need(type(model["complete"]) is bool and model["steps"])
    incomplete = set()

    def endpoints(kind):
        result = {}
        for row in _list(model[kind]):
            try:
                result[_name(row["state"])] = fact(row["fact"])
            except (TypeError, KeyError, ValueError):
                incomplete.add(kind)
        return result

    targets, exits = endpoints("targets"), endpoints("exits")
    values = {k: v for k, _, v in _terms(model["values"], {"="})}
    _need(len(values) == len(model["values"]))
    resources = {_name(k) for k in _list(model["resources"])}
    _need(all(type(v) in (str, int) and (k not in resources or type(v) is int) for k,v in values.items()))
    steps = defaultdict(list)
    modes, invalid = {}, set()
    omitted = {}
    rows = _list(model["steps"], 128)
    for index, row in enumerate(rows):
        group = None
        reason = "invalid_step"
        try:
            origin, event = _name(row["origin"]), _name(row["event"])
            group = origin, event
            reason = "unverified_facts"
            refs = [fact(key) for key in _list(row["facts"], 16)]
            _need(refs)
            reason = "invalid_step"
            mode = row.get("mode", "deterministic" if row.get("alternative") is False else "unknown")
            _need(mode in _MODES)
            guards = list(_terms(row["guards"], {"=", "==", "!=", "<", ">", "<=", ">="}))
            updates = [normalize_update(t) for t in _terms(row["updates"], {"=", "+=", "-="})]
            if len({k for k, _, _ in updates}) != len(updates):
                reason = "duplicate_update"
                raise ValueError("Ambiguous simultaneous writes")
            steps[origin].append((event, _name(row["destination"]), refs, guards, updates, mode, index))
            if modes.setdefault(group, mode) != mode or mode == "unknown":
                modes[group] = "unknown"
        except (TypeError, KeyError, ValueError):
            omitted[index] = reason
            if group:
                invalid.add(group)
    # A rejected earlier branch must never enable a later fallback.
    for origin, items in steps.items():
        for event, *_, index in items:
            if (origin, event) in invalid:
                omitted[index] = "incomplete_event"
        steps[origin] = [row for row in items if row[-1] not in omitted]
    return start, targets, exits, values, resources, steps, modes, omitted, len(rows), incomplete


def _reverse(reached, incoming):
    queue = deque(reached)
    while queue:
        for other in incoming[queue.popleft()]:
            if other not in reached:
                queue.append(other)
                reached.add(other)
    return reached


def _impacts(steps):
    """ADR-0047. Group possible write/read links without materializing a quadratic graph."""
    writers, readers = defaultdict(dict), defaultdict(dict)
    for branches in steps.values():
        for _, _, refs, guards, updates, _, _ in branches:
            for key, _, _ in updates:
                writers[key].update(dict.fromkeys(refs))
            for key, _, _ in guards:
                readers[key].update(dict.fromkeys(refs))
    return [dict(variable=key, writers=list(writers[key]), readers=list(readers[key]))
            for key in sorted(writers.keys() & readers.keys())]


def inspect(model, verified, *, explain=False, witnesses=None):
    """Bound the joint state space. Never treat an unexplored edge as impossible."""
    try:
        parsed = _parse(model, verified)
        result = _check(*parsed, closed=model["complete"], explain=explain, witnesses=witnesses)
        from .playable_judgment import refine
        refine(result, parsed, model["complete"])
        if explain and "unverified_facts" not in parsed[7].values():
            from .playable_audit import untested_counters
            result["impacts"] = _impacts(parsed[5])
            if not result.get("omitted") and (counters := untested_counters(parsed[5])):
                result["untested_counters"] = counters
        return result
    except (TypeError, KeyError, ValueError):
        return dict(scope="unavailable", checks={k: "warning" for k in _CODES}, findings=[])


def _known_paths(root, transitions):
    # A possible shortcut may reach the same node before its certain path.
    paths = {root: None}
    queue = deque([root])
    while queue:
        node = queue.popleft()
        for other, event, refs in transitions[node]:
            if other not in paths:
                paths[other] = (node, event, refs)
                queue.append(other)
    return paths


def _cycle(paths, transitions, trapped):
    # Only consider a cycle if even the possible graph has no recovery from it.
    region = trapped.intersection(paths)
    incoming = defaultdict(set)
    edges = {}
    for node in region:
        edges[node] = [(dest, refs) for dest, _, refs in transitions[node] if dest in region]
        for dest, _ in edges[node]:
            incoming[dest].add(node)
    degrees = {node: len({v for v, _ in items}) for node, items in edges.items()}
    leaves = deque(node for node in region if not degrees[node])
    while leaves:
        node = leaves.popleft()
        region.remove(node)
        for parent in incoming[node] & region:
            degrees[parent] -= 1
            if degrees[parent] == 0:
                leaves.append(parent)
    if not region:
        return None
    node = next(n for n in paths if n in region)
    seen = {}
    trail, facts = [], []
    while node not in seen:
        seen[node] = len(trail)
        node, refs = next((v, r) for v, r in edges[node] if v in region)
        trail.append(node[0])
        facts.append(refs)
    start = seen[node]
    return node, trail[start:], [ref for group in facts[start:] for ref in group]


def _check(start, targets, exits, initial, resources, steps, modes, rejected, total, incomplete, closed, explain, witnesses=None):
    omitted = dict(rejected)
    missing_values = set()
    limited = False
    root = (start[0], tuple(sorted(initial.items())))
    prior = {root: None}
    queue = Frontier(root, steps)
    edges, incoming = defaultdict(list), defaultdict(set)
    known = defaultdict(list)
    observed = []
    missing, conflicts = {}, []
    uncertain = False
    budget = 16384
    while queue and not limited:
        node = queue.popleft()
        values, events = dict(node[1]), {}
        matched, ambiguous, candidates = set(), set(), []
        rows = steps[node[0]]
        for offset, (event, dest, refs, guards, updates, _, index) in enumerate(rows):
            mode = modes[node[0], event]
            if event in matched:
                continue
            budget -= 1
            if budget < 0 or len(prior) >= 2048:
                limited = True
                ambiguous.update(row[0] for row in rows[offset:] if row[5] == "deterministic")
                break
            try:
                new, failed = advance(values, guards, updates, resources)
            except (ValueError, KeyError) as error:
                if isinstance(error, KeyError):
                    missing_values.add(error.args[0])
                omitted[index] = "missing_value" if isinstance(error, KeyError) else "invalid_value"
                if mode == "deterministic":
                    ambiguous.add(event)
                if mode in ("ordered", "unknown"):
                    matched.add(event)
                continue
            if failed:
                if all(k in resources and op in {">", ">=", "=", "=="} and values[k] < val
                       for k, op, val in failed):
                    missing[node] = refs
                continue
            if mode == "ordered":
                matched.add(event)
            other = dest, tuple(sorted(new.items()))
            if mode == "deterministic":
                if event in events and events[event][0] != other:
                    ambiguous.add(event)
                    conflicts.append((node, event, events[event][1] + refs))
                events[event] = other, refs
            edge = (other, event, refs)
            edges[node].append(edge)
            if mode == "unknown":
                uncertain = True
            else:
                candidates.append((index, edge))
            incoming[other].add(node)
            if other not in prior:
                prior[other] = (node, event, refs)
                queue.append(other)
        # ADR-0054. Keep all possible edges for negative checks, but wait for the
        # entire event group before publishing any outcome as a path witness.
        for index, edge in candidates:
            if edge[1] in ambiguous:
                continue
            known[node].append(edge)
            observed.append((index, node, edge[0]))
    certain = _known_paths(root, known) if uncertain or conflicts or limited or omitted else prior
    traversed = {index for index, node, other in observed
                 if node in certain and other in certain and index not in omitted}
    if witnesses is not None:
        # States include all variable values. Emit only reachable, unambiguous transitions.
        ids = {node: i for i, node in enumerate(certain)}
        witnesses.extend((index + 1, ids[node], ids[other]) for index, node, other in observed
                         if node in ids and other in ids and index not in omitted)
    # Missing declarations that are never assigned on any explored path are not verified.
    untouched = resources.difference(initial)
    if untouched:
        for _, entries in certain:
            untouched.difference_update(k for k,_ in entries)
            if not untouched:
                break
        missing_values.update(untouched)
    declared_complete = closed
    closed = closed and not omitted and not limited and not incomplete
    # An exhaustive search can prove a collision without proving either outcome.
    exhaustive = closed and not uncertain
    complete = exhaustive and not conflicts
    findings = []
    checks = {k: "pass" if complete else "warning" for k in _CODES}

    def add(code, node, reason, extra=(), suffix=(), *, proven=True):
        paths = certain if node in certain else prior
        trail, facts = [node[0]], list(extra)
        cursor = node
        while paths[cursor]:
            cursor, event, refs = paths[cursor]
            trail.extend([event, cursor[0]])
            facts.extend(refs)
        trail.reverse()
        facts.append(start[1])
        status = "block" if closed and node in certain and proven else "warning"
        checks[code] = status
        findings.append(dict(code=code, status=status, reason=reason, path=trail[:33] + list(suffix),
                             truncated=len(trail)>33, facts=list(dict.fromkeys(facts))[:32],
                             values=dict(node[1])))
    if closed and not edges[root] and (root[0] not in exits or steps[root[0]]):
        add("B1", root, "no_start", [r for step in steps[root[0]] for r in step[2]])
    if conflicts:
        node, event, refs = next((c for c in conflicts if c[0] in certain), conflicts[0])
        add("B3", node, "conflict", refs, [event])
    visited = {n[0] for n in prior}
    for target, ref in targets.items():
        if closed and target not in visited:
            add("B4", root, "unreachable", [ref], [target])
    if not targets:
        checks["B4"] = "not_applicable" if closed else "warning"
    if untouched:
        checks["B6"] = "warning"
    if not resources:
        checks["B6"] = "not_applicable" if closed else "warning"
    endpoints = {n for n in prior if n[0] in exits}
    for node in sorted(prior, key=lambda n: n not in certain):
        if not closed or node in endpoints or any(dst != node for dst, _, _ in edges[node]):
            continue
        # ADR-0054. An unchanged state is not progress, even without declared exits.
        # Preserve the initial idle-state caution; a reachable resource trap remains
        # a dead end even when an inspection or idempotent update is available.
        if edges[node] and (node == root or node not in missing or not complete):
            if checks["B5"] == "pass":
                checks["B5"] = "warning"
            if node in missing and checks["B6"] == "pass":
                checks["B6"] = "warning"
            continue
        if node in missing and not any(f["code"]=="B6" for f in findings):
            add("B6", node, "starved", missing[node])
        if node != root and not any(f["code"]=="B5" for f in findings):
            add("B5", node, "stuck", [r for step in steps[node[0]] for r in step[2]])
    trapped = set()
    if not exits:
        checks["B2"] = "not_applicable" if closed else "warning"
    else:
        trapped = set(prior) - _reverse(endpoints, incoming)
        proof = _cycle(certain, known, trapped)
        cycle = proof or (_cycle(prior, edges, trapped) if uncertain else None)
        if closed and cycle:
            node, trail, refs = cycle
            add("B2", node, "no_recovery", refs, trail[:16], proven=bool(proof))
            findings[-1]["truncated"] |= len(trail) > 16
    reached = {n[0] for n in certain}
    if not complete:
        # A witnessed path is useful even when absence of a path cannot be proved.
        if known[root]:
            checks["B1"] = "observed"
        if targets and "targets" not in incomplete and reached.issuperset(targets):
            checks["B4"] = "observed"
    result = dict(scope="limit" if limited else "complete" if exhaustive else "partial",
                  checks=checks, findings=findings)
    if not complete or untouched:
        result.update(steps_total=total, steps_traversed=len(traversed),
                      omitted=[dict(step=i + 1, reason=r) for i,r in sorted(omitted.items())],
                      missing_values=sorted(missing_values), targets_reached=len(reached.intersection(targets)),
                      targets_total=len(targets), states=len(prior), incomplete=sorted(incomplete),
                      declared_complete=declared_complete)
    if explain and not complete and len(traversed) + len(omitted) < total:
        from .playable_guards import explain_missing
        result["unwitnessed"] = explain_missing(start[0], initial, steps, modes, traversed,
                                                omitted, limited, uncertain or bool(conflicts))
    if explain and not limited:
        from .playable_cycles import explain_cycles
        result["cycles"] = explain_cycles(prior,edges,certain,known,exits,closed,trapped,_reverse)
    return result
