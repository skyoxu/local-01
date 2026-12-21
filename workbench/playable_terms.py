"""ADR-0046. Bounded integer expressions. Read every operand from the pre-event state."""
import re

_NAME = r"[A-Za-z]\w{0,39}"
_ATOM = rf"(?:{_NAME}|-?\d{{1,8}})"
_TERM = re.compile(rf"({_NAME})(==|!=|>=|<=|=|\+=|-=|>|<)({_ATOM})(?:([+-])({_ATOM}))?")
_LIMIT = (1 << 53) - 1


def atom(value):
    return int(value) if value.lstrip("-").isdigit() else value


def parse(text, allowed):
    match = _TERM.fullmatch(text)
    if not match or match[2] not in allowed:
        raise ValueError("Unsupported term")
    key, op, left, sign, right = match.groups()
    value = atom(left)
    if sign:
        value = value, sign, atom(right)
    return key, op, value


def normalize_update(term):
    """ADR-0054. Canonicalize only additive updates using the pre-event balance."""
    key, op, rhs = term
    if op == "=" and isinstance(rhs, tuple):
        left, sign, right = rhs
        if left == key:
            return key, sign + "=", right
        if sign == "+" and right == key:
            return key, "+=", left
    return term


def _number(values, value):
    if isinstance(value, str):
        value = values[value]
    if type(value) is not int or abs(value) > _LIMIT:
        raise ValueError("Expected a bounded integer")
    return value


def operand(values, term, resources):
    key, op, value = term
    if isinstance(value, tuple):
        left, sign, right = value
        a, b = _number(values, left), _number(values, right)
        return _number(values, a + b if sign == "+" else a - b)
    # Symbolic labels (mode=day) are literals. Numeric comparisons and deltas read variables.
    if key in resources or type(values.get(key)) is int or op not in ("=", "==", "!="):
        return _number(values, value)
    return value


def resource_shortage(failed, resources):
    """ADR-0054. Every failed guard must require more of a declared balance."""
    if not failed or not resources:
        return False
    for (key, op, rhs), left, right in failed:
        if type(left) is not int or op == "!=":
            return False
        # Normalize the failed comparison to available >= required (or >).
        # Strict equality at the boundary is already a failure for > and <.
        available, required = (key,), (rhs,)
        if isinstance(rhs, tuple):
            first, sign, second = rhs
            if sign == "+":
                required = (first, second)
            else:
                available, required = (key, second), (first,)
        if op in ("<", "<=") or (op in ("=", "==") and left > right):
            available, required = required, available
        # A balance appearing on both sides helps only with a net positive coefficient.
        if not any(k in resources and available.count(k) > required.count(k) for k in available):
            return False
    return True


def advance(values, guards, updates, resources):
    failed = []
    for term in guards:
        key, op, _ = term
        v, x = values[key], operand(values, term, resources)
        if type(v) is not type(x):
            raise ValueError("Inconsistent guard type")
        if not {"=": v == x, "==": v == x, "!=": v != x, "<": v < x, ">": v > x,
                "<=": v <= x, ">=": v >= x}[op]:
            failed.append((term, v, x))
    if failed:
        return None, failed
    new = values.copy()
    for term in updates:
        key, op, _ = term
        x = operand(values, term, resources)
        if op != "=":
            old = _number(values, values[key])
            x = _number(values, old + x if op == "+=" else old - x)
        if key in values and type(values[key]) is not type(x):
            raise ValueError("Inconsistent assignment type")
        new[key] = x
    if len(new) > 64:
        raise ValueError("Too many variables")
    return new, []
