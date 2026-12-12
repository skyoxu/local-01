"""Replay the declared Supply recovery order in native A2Z MOD-06."""

import re

from .rule_check_documents import evidence
from .rule_check_table_cells import markdown_cells
from .rule_check_tables import decimal, decimal_text, normalized


_MODIFIERS = re.compile(
    r"Delin camp (\d+)/(\d+)/(\d+) replaces CP1 base (\d+); Great Caravan \+(\d+)\b"
)
_FRAME = re.compile(r"For recovery, replace base then add Caravan and clamp (\d+)[–-](\d+)\.")
_WORKED = re.compile(r"Delin rank (\d+) gives (\d+)\s*\+(\d+)\s*=\s*(\d+), clamped (\d+)\.")
_SUPPLY = re.compile(
    r"Supply uses the base values in \x60?DBT-E04\x60? and composes through \x60?MOD-06\x60?\. "
    r"It is an integer clamped (\d+)[–-](\d+)\..*?Camp CP1 restores (\d+) before modifiers\."
)
_SU4 = re.compile(r"Gain would exceed (\d+) or loss would go below (\d+)"
                  r" \| Clamp to (\d+)[–-](\d+)\.")
_SU5 = re.compile(r"Else \| Apply exact delta\.")
_SUPPLY_DBT = re.compile(r"^Supply clamp\s*(\d+)[–-](\d+)\s*;\s*[^;]+;\s*camp base recovery\s*(\d+)\s*(?:;|$)")


def _support(document):
    entries = {}
    references = []
    for line, text in document.narrative:
        cells = markdown_cells(text)
        name = cells[0].strip("\x60") if cells else ""
        if name in {"SU4", "SU5"}:
            key = name
            syntax = _SU4 if key == "SU4" else _SU5
            match = syntax.fullmatch(" | ".join(cells[1:])) if len(cells) == 3 else None
            citation = evidence(document, line)
        elif "SUP-R1" in text and re.match(r"^\s*\*\*Supply\s", text):
            key = "SUP-R1"
            match = _SUPPLY.search(text)
            citation = evidence(document, line, span=match.span() if match is not None else None)
        else:
            continue
        references.append(citation)
        if key in entries or match is None:
            entries[key] = None
        else:
            entries[key] = (line, match.groups(), citation)
    return entries, references


def _authority(rows):
    candidates = [item for item in rows if normalized(item["cells"][0]) == "dbt-e04"]
    if len(candidates) != 1:
        return None, [item["source"] for item in candidates]
    row = candidates[0]
    if (len(row["cells"]) != 2 or len(row["columns"]) != 2
            or [normalized(col) for col in row["columns"]] != ["id", "value"]):
        return None, [row["source"]]
    match = _SUPPLY_DBT.match(row["cells"][1])
    return tuple(map(decimal, match.groups())) if match else None, [row["source"]]


def native_supply(documents, row, dbt_rows):
    """Return the calculation arguments and the evidence for any unresolved dependency."""
    source = row["source"]
    document = next((item for item in documents if item.identity == source["source_id"]), None)
    if document is None or len(row["cells"]) != 4 or normalized(row["cells"][1]) != "supply delta":
        return None, [source]
    control, controls = _support(document)
    authority, authority_refs = _authority(dbt_rows)
    refs = [source, *controls, *authority_refs]
    if authority is None or not all(control.get(key) is not None for key in ("SUP-R1", "SU4", "SU5")):
        return None, refs
    supply, clamp, fallback = (control[key] for key in ("SUP-R1", "SU4", "SU5"))
    if clamp[0] + 1 != fallback[0]:
        return None, refs
    line = source["line"]
    original = document.lines[line][1]
    modifiers = _MODIFIERS.search(row["cells"][2])
    order = _FRAME.search(row["cells"][3])
    worked = _WORKED.search(row["cells"][3])
    if modifiers is None or order is None or worked is None:
        return None, refs
    lower, upper, base = authority
    parsed = tuple(map(decimal, modifiers.groups()))
    rank, stated_base, stated_add, stated_total, claim = map(decimal, worked.groups())
    if (lower > upper or rank not in (1, 2, 3) or tuple(map(decimal, order.groups())) != (lower, upper)
            or tuple(map(decimal, supply[1])) != authority or parsed[3] != base
            or tuple(map(decimal, clamp[1])) != (upper, lower, lower, upper)):
        return None, refs
    replacement, add = parsed[int(rank) - 1], parsed[4]
    total = replacement + add
    if (stated_base, stated_add, stated_total) != (replacement, add, total):
        return None, refs

    def anchor(quote, after):
        offset = original.index(quote, after)
        return evidence(document, line, span=(offset, offset + len(quote)))

    modifier_ref = anchor(modifiers[0], 0)
    order_ref = anchor(order[0], modifier_ref["end"] - document.lines[line][0])
    claim_ref = anchor(worked[0], order_ref["end"] - document.lines[line][0])
    boundary = "SU4" if total > upper or total < lower else "SU5"
    result = min(max(total, lower), upper) if boundary == "SU4" else total
    operation = "clamp" if boundary == "SU4" else "exact"
    steps = [
        _step("replace", base, decimal_text(replacement), replacement, modifier_ref, authority_refs[0]),
        _step("add", replacement, decimal_text(add), total, modifier_ref, order_ref),
        {**_step(operation, total, f"{lower}–{upper}", result, control[boundary][2], authority_refs[0]),
         "branch": boundary},
    ]
    refs = [modifier_ref, order_ref, claim_ref, *controls, *authority_refs]
    return ("MOD-06", decimal_text(base), result, claim, result - claim, "Supply", steps, refs), refs


def _step(operation, before, operand, after, source, input_source):
    return {"operation": operation, "before": decimal_text(before), "operand": operand, "operand_unit": "Supply",
            "after": decimal_text(after), "source": source, "input_source": input_source}
