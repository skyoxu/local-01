"""ADR-0053. Bounded, author-only capability candidates for the dependency viewer."""

from pathlib import Path
from tempfile import TemporaryDirectory

from . import kb_capabilities as kb, kb_group, kb_reader_io as io
from .kb_reader_io import require
from . import kb_graph_terms as localized

PACK = "logs/kb/capability-v2.6/author/"
RECEIPT = "57199c9b2551bef1c091c0757c4ed7611e9ab1c3f6720882e2021f5becbc12a4"
SNAPSHOT = "kbc-365d668d7e98551589fe43b8"
VERSION = "2026.12.6"
ENTRY = "reader25.py"
PAGE = 32


def segments(groups, text):
    # Never treat a generated title as a quote. Keep source lines on each query.
    parts = []
    for group in groups:
        if any(f["evidence_status"] == "verified" and f["status"] == "explicit" and f["sources"]
               for f in group["facts"]):
            # Adjacent facts in an extraction need not be adjacent in the GDD.
            # Do not let an unrelated line change polarity or supply context.
            kb_group.verified(dict(group, title=""), text)
            indexed = {}
            for fact in group["facts"]:
                if fact["evidence_status"] == "verified" and fact["status"] == "explicit":
                    for ref in fact["sources"]:
                        key = (ref["line"], ref["excerpt"])
                        indexed.setdefault(key, {})[fact["id"]] = None
            for (line, quote), facts in indexed.items():
                parts.append(dict(text=quote.strip(), lines=[line], group=group["id"], facts=list(facts)))
    return parts


def _map(view, parts, rows, raw):
    supports = {(e["from"], e["to"]) for e in view["edges"] if e["kind"] == "supports"}
    direct = {}
    for ref, key in supports:
        if view.get("nodes", {}).get(key, {}).get("level") == "L1":
            direct.setdefault(ref, set()).add(key)
    edges = []
    for part, row, result in zip(parts, rows, raw, strict=True):
        start = len(edges)
        rejected = {hit["ref"] for hit in row["matches"] if hit["relation"] in ("different_effect", "insufficient")}
        for hit, original in zip(row["matches"], result["matches"], strict=True):
            evidence = original["comparison"]
            if (hit["basis"] == "work" or evidence["strength"] not in ("strong", "reviewed")
                    or hit["relation"] not in ("related", "equivalent")):
                continue
            entry = hit["entry"]
            if localized.ambiguous(entry["title"], hit["matched"], part["text"]):
                continue
            abilities = [dict(ref=a["ref"], title=a["title"]) for a in entry["abilities"]
                         if (hit["ref"], a["ref"]) in supports]
            edges.append(dict(group=part["group"], lines=part["lines"], facts=part["facts"], ref=hit["ref"],
                              title=entry["title"], sha256=entry["sha256"], abilities=abilities,
                              matched=hit["matched"], basis=hit["basis"], relation=hit["relation"],
                              strength=evidence["strength"], candidate_only=evidence.get("candidate_only", True),
                              query_lines=evidence.get("lines", []), signals=evidence.get("signals", []),
                              reason=evidence["reason"]))
        # Complement exact labels with action/object evidence, never projected game instances.
        seen = {e["ref"] for e in edges[start:]}
        for ref, matched in localized.hints(part["text"]):
            node = view.get("nodes", {}).get(ref)
            if ref in seen or ref in rejected or not node or node["level"] != "L2":
                continue
            abilities = [dict(ref=key, title=view["nodes"][key]["title"])
                         for key in sorted(direct.get(ref, ()))]
            if not abilities:
                continue
            seen.add(ref)
            edges.append(dict(group=part["group"], lines=part["lines"], facts=part["facts"], ref=ref,
                              title=node["title"], sha256=node["sha256"], abilities=abilities,
                              matched=matched, basis="localized", relation="related", strength="candidate",
                              candidate_only=True, query_lines=[], signals=["中文动作与对象"],
                              reason="同一条已核实原文中出现相关动作与对象，仅作为候选。"))
    return edges


def _page(parts, offset):
    require(0 <= offset < len(parts), "invalid_request")
    selected = parts[offset:offset + PAGE]
    queries = [dict(command="query", id=str(i), text=part["text"], level="L2", profile="D", limit=10)
               for i, part in enumerate(selected)]
    with TemporaryDirectory() as directory:
        pin, view = kb._prepare(io.root(), Path(directory), pack=PACK, receipt_hash=RECEIPT,
                                snapshot=SNAPSHOT, version=VERSION, readers=(ENTRY, "evidence.py"))
        body = dict(schema="local-capability.request.v2", mode="author", snapshot_id=SNAPSHOT,
                    filter_sha256=pin["filter_sha256"], items=queries)
        result, code = io.call(directory, [ENTRY, "--mode", "author", "--view-sha256", pin["view_sha256"]],
                               body, timeout=22)
        rows = kb._validate(view, queries, result, code)
        edges = _map(view, selected, rows, result["items"])
    return dict(status="ok", snapshot_id=SNAPSHOT, catalog_version=VERSION, edges=edges,
                offset=offset, scanned=len(selected), total=len(parts),
                truncated=any(r["total"] > len(r["matches"]) for r in rows))


def lookup(parts, offset):
    return io.safe(lambda: _page(parts, offset))
