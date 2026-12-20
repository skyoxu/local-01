"""ADR-0053. Reuse only verified citations, never import a reference as project evidence."""

from itertools import zip_longest

from .kb_reader_io import require


def chunks(title, citations):
    """Round-robin citation order. Repeated quotes keep all their original line numbers."""
    sources = {}
    for batch in zip_longest(*citations):
        for ref in batch:
            if ref is None:
                continue
            text = ref["excerpt"].strip()
            require(0 < len(text) <= 1024, "invalid_request")
            sources.setdefault(text, set()).add(ref["line"])
    require(sources, "invalid_request")
    title = title.strip()
    # Never look up a generated title without at least one verbatim passage.
    prefix = title if title and title not in sources and len(title)+1+len(next(iter(sources))) <= 1024 else ""
    output = []
    pending = [title] + [s for s in sources if s != title] if title in sources else list(sources)
    while pending:
        parts = [prefix] if prefix else []
        size = len(prefix)
        lines, rest = set(), []
        separators = []
        previous = set()
        for quote in pending:
            length = size + bool(parts) + len(quote)
            if length > 1024:
                rest.append(quote)
                continue
            if parts:
                separators.append("\n" if previous and previous.isdisjoint(sources[quote]) else " ")
            previous = sources[quote]
            parts.append(quote)
            size = length
            lines.update(sources[quote])
        query = parts[0] + "".join(sep+part for sep,part in zip(separators,parts[1:],strict=True))
        output.append(dict(text=query, lines=sorted(lines)))
        pending, prefix = rest, ""
    return output


def verified(group, text):
    original = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    citations = []
    for fact in group["facts"]:
        if fact["evidence_status"] != "verified" or fact["status"] != "explicit":
            continue
        for ref in fact["sources"]:
            n = ref["line"]
            require(type(n) is int and 1 <= n <= len(original) and ref["excerpt"] in original[n-1],
                    "invalid_request")
        citations.append(fact["sources"])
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
