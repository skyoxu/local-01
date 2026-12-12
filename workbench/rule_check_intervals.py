"""Prove coverage of numeric guards without sampling or inventing a domain."""

from decimal import Decimal


_LOW = (Decimal("-Infinity"), True)
_HIGH = (Decimal("Infinity"), False)
UNBOUNDED = ({}, {})


def axes(box):
    return box[0].keys() | box[1].keys()


def intersect(left, right):
    low = {name: max(left[0].get(name, _LOW), right[0].get(name, _LOW))
           for name in left[0].keys() | right[0].keys()}
    high = {name: min(left[1].get(name, _HIGH), right[1].get(name, _HIGH))
            for name in left[1].keys() | right[1].keys()}
    if any(low[name][0] > high[name][0] or
           low[name][0] == high[name][0] and (low[name][1] or not high[name][1])
           for name in low.keys() & high.keys()):
        return None
    return low, high


def _contains(earlier, later):
    low, high = earlier
    later_low, later_high = later
    return (all(name in later_low and later_low[name] >= bound for name, bound in low.items())
            and all(name in later_high and later_high[name] <= bound for name, bound in high.items()))


def _axis_cover(field, target, previous):
    target_low = target[0].get(field, _LOW)
    target_high = target[1].get(field, _HIGH)
    spans = sorted((box[0].get(field, _LOW), box[1].get(field, _HIGH), index)
                   for index, box in enumerate(previous) if axes(box) == {field})
    proof = []
    start = end = None
    for lower, upper, index in spans:
        joined = (end is not None and
                  (lower[0] < end[0] or lower[0] == end[0] and (end[1] or not lower[1])))
        if not joined:
            start, end, proof = lower, upper, [index]
        elif upper > end:
            end = upper
            proof.append(index)
        if start <= target_low and end >= target_high:
            return sorted(proof)
    return []


def covering_indices(target, previous):
    """Return earlier guards that prove complete coverage, else an empty list."""
    for index, earlier in enumerate(previous):
        if _contains(earlier, target):
            return [index]
    dimensions = axes(target)
    if len(dimensions) > 1:
        return []
    # A single complete axis also proves a default unreachable over the whole space.
    fields = dimensions or {next(iter(axes(box))) for box in previous if len(axes(box)) == 1}
    for field in sorted(fields):
        proof = _axis_cover(field, target, previous)
        if proof:
            return proof
    return []
