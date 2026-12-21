"""Conservative explanations for unobserved branches, never an acceptance decision."""
from collections import defaultdict, deque

_SIGNS = (-1, 0, 1)
_MATCH = {"=": (0,), "==": (0,), "!=": (-1, 1), ">": (1,), "<": (-1,),
          ">=": (0, 1), "<=": (-1, 0)}
_MAX_PARTITIONS = 32


def _signs(value, boundary):
    if type(value) is int:
        return ((value > boundary) - (value < boundary),)
    return _SIGNS


def _possible(start, initial, steps, key, boundary):
    """Overapproximate reachable comparisons to one constant at each location.

    Unknown effects admit all three signs. A partially known earlier branch can
    never suppress an ordered fallback. Every location is expanded at most thrice.
    """
    queue = deque((start, sign) for sign in _signs(initial.get(key), boundary))
    seen = defaultdict(set)
    while queue:
        origin, sign = queue.popleft()
        if sign in seen[origin]:
            continue
        seen[origin].add(sign)
        taken = set()
        for event, dest, _, guards, updates, mode, _ in steps.get(origin, ()):
            if event in taken:
                continue
            certain = True
            for name, op, rhs in guards:
                if name != key or rhs != boundary:
                    certain = False
                elif sign not in _MATCH[op]:
                    break
            else:
                if certain and mode == "ordered":
                    taken.add(event)
                signs = (sign,)
                for name, op, rhs in updates:
                    if name == key:
                        signs = _signs(rhs, boundary) if op == "=" else _SIGNS
                queue.extend((dest, s) for s in signs)
    return seen


def explain_missing(start, initial, steps, modes, observed, omitted, limited, uncertain):
    """Only rule out an explicit guard when the full extracted relation supports it."""
    partitions, missing = {}, []
    reliable = not omitted and "unknown" not in modes.values()
    for origin, rows in steps.items():
        for event, _, _, guards, _, _, index in rows:
            if index in observed or index in omitted:
                continue
            reason = "uncertain" if uncertain else "budget" if limited else "unseen"
            item = dict(step=index + 1, origin=origin, event=event, reason=reason)
            missing.append(item)
            if not reliable:
                continue
            for key, op, rhs in guards:
                if type(rhs) is not int:
                    continue
                pair = key, rhs
                if pair not in partitions:
                    if len(partitions) >= _MAX_PARTITIONS:
                        continue
                    partitions[pair] = _possible(start, initial, steps, key, rhs)
                signs = partitions[pair].get(origin)
                if signs and signs.isdisjoint(_MATCH[op]):
                    item.update(reason="guard_excluded", guard=f"{key}{op}{rhs}")
                    break
    return sorted(missing, key=lambda item: item["step"])
