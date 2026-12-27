"""ADR-0053. Reuse only verified citations, never import a reference as project evidence."""

from itertools import zip_longest

from .kb_reader_io import require


def _adjacent(left, right):
    if left is None or right["line"] - left["line"] not in (0, 1):
        return False
    if right.get("start") is None or left.get("end") is None:
        return True
    if left["line"] == right["line"]:
        gap = right["start"] - left["end"]
        return gap == 0 or (gap == 1 and "line_text" in right
                            and right["line_text"][right["start"]-1] in " \t，,。.;；:：、")
    return (("line_text" not in left or left["line_text"].rstrip().endswith(left["excerpt"].rstrip()))
            and ("line_text" not in right or right["line_text"].lstrip().startswith(right["excerpt"].lstrip())))


def _append(part, line, quote):
    same = part["lines"][-1] == line
    part["text"] += (" " if same else "\n") + quote
    if not same:
        part["lines"].append(line)


def _units(rows):
    """Form contiguous units with a shared fact before budgeting an entire segment."""
    previous = unit = None
    connected = False
    owners = set()
    for key in sorted(rows, key=lambda k: (k[0], k[1] or 0)):
        line, _, quote = key
        ref, facts = rows[key]
        adjacent = _adjacent(previous, ref)
        if adjacent and owners & facts and len(unit["text"]) + 1 + len(quote) <= 1024:
            _append(unit, line, quote)
            owners = owners & facts
        else:
            if unit is not None:
                yield connected, unit
            connected, unit = adjacent, dict(text=quote, lines=[line])
            owners = facts
        previous = ref
    if unit is not None:
        yield connected, unit


def chunks(title, citations):
    """ADR-0053. A missing source interval is never a budget-driven line break."""
    spans = []
    for owner, refs in enumerate(citations):
        for ref in refs:
            line = ref["line"]
            text = ref["excerpt"].strip()
            require(type(line) is int and line > 0 and 0 < len(text) <= 1024, "invalid_request")
            scope = tuple(ref.get(k) for k in ("source_id", "revision", "sha256", "paragraph", "scope", "range"))
            key = line, ref.get("start"), text
            bucket = next((rows for identity, rows in spans if identity == scope), None)
            if bucket is None:
                bucket = {}
                spans.append((scope, bucket))
            bucket.setdefault(key, (ref, set()))[1].add(owner)
    require(spans, "invalid_request")
    title = title.strip()
    if any(key[2] == title for _, rows in spans for key in rows):
        title = ""
    output = []
    for _, rows in spans:
        for adjacent, unit in _units(rows):
            if adjacent and len(output[-1]["text"]) + 1 + len(unit["text"]) <= 1024:
                _append(output[-1], unit["lines"][0], unit["text"])
                output[-1]["lines"].extend(unit["lines"][1:])
            else:
                if title and len(title) + 1 + len(unit["text"]) <= 1024:
                    unit["text"] = title + " " + unit["text"]
                output.append(unit)
                title = ""
    return output


def verified(group, text):
    original = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    citations = []
    for fact in group["facts"]:
        if fact["evidence_status"] != "verified" or fact["status"] != "explicit":
            continue
        rows = []
        for ref in fact["sources"]:
            n = ref["line"]
            require(type(n) is int and 1 <= n <= len(original) and ref["excerpt"] in original[n-1],
                    "invalid_request")
            # Do not let a partial quote jump over unquoted text at a line boundary.
            source = original[n-1]
            offset = source.index(ref["excerpt"])
            rows.append(dict(ref, line_text=source, start=offset, end=offset+len(ref["excerpt"])))
        citations.append(rows)
    return chunks(group["title"], citations)


def combine(segments, results, limit=10):
    """One shared display budget. Different segment verdicts remain separate."""
    require(len(segments) == len(results) > 0)
    ordered = {}
    suppressed = 0
    partial = False
    lists = []
    for i, (part, row) in enumerate(zip(segments, results)):
        require(row["text"] == part["text"] and row["id"] == str(i))
        partial |= row["total"] > len(row["matches"])
        entries = []
        for item in row["matches"]:
            if item["basis"] == "work":
                suppressed += 1
                continue
            entries.append((i, item))
        lists.append(entries)
    for rank in zip_longest(*lists):
        for hit in rank:
            if hit is None:
                continue
            i, item = hit
            ref = item["ref"]
            candidate = ordered.setdefault(ref, dict(item["entry"], ref=ref, hits=[]))
            candidate["hits"].append(dict(segment=i, matched=item["matched"], relation=item["relation"],
                                         basis=item["basis"]))
    return dict(status="hit" if len(ordered)==1 else "multiple" if ordered else "zero_hit",
                candidates=list(ordered.values())[:limit], segments=segments, suppressed=suppressed,
                truncated=partial or len(ordered)>limit)
