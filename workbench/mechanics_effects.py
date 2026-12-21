"""AD-4. Separate two coordinated effects only with independent numeric authority."""

import re


def _anchor(fact, quote, labels):
    key = fact.get("quantity_id")
    if fact["kind"] != "result" or not key or not labels or key not in labels:
        return None
    others = [r for r in fact["sources"] if r is not quote]
    if len(others) != 1:
        return None
    row, = others
    if row["line"] == quote["line"] or row["source_id"] != quote["source_id"]:
        return None
    cells = [c.strip() for c in row["line_text"].strip().strip("|").split("|")]
    if len(cells) != 6 or not all(cells) or cells[2] != "权威" or cells[0] != labels[key]:
        return None
    if any(c not in row["excerpt"] for c in cells[:5]) or not re.fullmatch(r"\d+(?:\.\d+)?", cells[3]):
        return None
    return (cells[1], cells[5]), cells[0], cells[3]+cells[4]


def independent(left, a, right, b, labels):
    # Do not rewrite the quotes. One must be exactly a complete clause of the other.
    if left["kind"] != "result" or left.get("quantity_id") == right.get("quantity_id"):
        return False
    if len(a["excerpt"]) > len(b["excerpt"]):
        left, a, right, b = right, b, left, a
    parts = re.split(r"[、；;]", b["excerpt"])
    if len(parts) != 2:
        return False
    if a["start"] == b["start"] and a["excerpt"] == parts[0]:
        pass
    elif a["end"] == b["end"] and a["excerpt"] == parts[1]:
        parts.reverse()
    else:
        return False
    x, y = _anchor(left, a, labels), _anchor(right, b, labels)
    if not x or not y or x[0] != y[0] or x[1] == y[1] or x[2] == y[2]:
        return False
    for part, (_, label, amount) in zip(parts, (x, y)):
        clean = re.sub(r"[\s*]", "", part)
        if not clean.endswith(amount):
            return False
        verb = clean[:-len(amount)]
        if not re.fullmatch(r"[\u4e00-\u9fff]{2,}", verb):
            return False
        if not any(verb[i:i+2] in label for i in range(len(verb)-1)):
            return False
    return True
