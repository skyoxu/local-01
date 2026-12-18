"""ADR-0047. Inspect source coverage and questions without changing the signed result."""
from collections import defaultdict

from .mechanics import MechanicSource
from .mechanics_anchors import meaningful_span, merge_spans
from .mechanics_blocks import batch_plan
from .mechanics_evidence import _header_cells


def _spans(lines, source, verified):
    coverage = defaultdict(list)
    for fact in verified.values():
        for ref in fact["sources"]:
            n = ref.get("line")
            if type(n) is not int or not 1 <= n <= len(lines):
                continue
            offset, text, _ = lines[n-1]
            start, end = ref["start"]-offset, ref["end"]-offset
            if (ref["source_id"] == source["id"] and ref["sha256"] == source["sha256"]
                    and ref["revision"] == source["revision"] and 0 <= start < end <= len(text)
                    and ref["excerpt"] == text[start:end]):
                coverage[n].append((start,end))
    return coverage


def _missing(text, spans):
    start = 0
    for left, right in [*merge_spans(spans),(len(text),len(text))]:
        if meaningful_span(text,start,left):
            return text[start:left].strip()
        start = right
    return None


def coverage(source, doc, verified):
    lines = list(MechanicSource(source["id"],source["revision"],doc).lines())
    spans = _spans(lines,source,verified)
    headers = {n for n in range(1,len(lines)) if _header_cells(lines,n)}
    rows = []
    for key,kind,first,last in batch_plan(lines,range(1,len(lines)+1))["blocks"]:
        context = kind == "heading" or kind == "table" and (first in headers or first-1 in headers)
        cited = any(spans[n] for n in range(first,last+1))
        pending = []
        excerpt = ""
        if not context:
            for number in range(first,last+1):
                missing = _missing(lines[number-1][1],spans[number])
                if missing:
                    pending.append(number)
                    excerpt = excerpt or missing
        status = ("partial" if cited else "uncovered") if pending else ("cited" if cited else "context")
        sample = excerpt or lines[first-1][1].strip()
        rows.append(dict(id=key,kind=kind,first=first,last=last,status=status,pending=pending,
                         excerpt=sample[:120]+("…" if len(sample)>120 else "")))
    return rows


def hints(mechanisms):
    # Group verified evidence only. Missing roles prompt questions, never an assumed default.
    result = []
    for mechanism in mechanisms:
        def facts(*kinds):
            return [row["id"] for row in mechanism["facts"] if row["kind"] in kinds]

        result.append(dict(mechanism=mechanism["id"], normal=facts("trigger","result","core_loop"),
                           boundary=facts("condition","constraint","scope","exception"),
                           persistent=facts("result","feedback","core_loop")))
    return result
