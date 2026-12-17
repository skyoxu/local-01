"""ADR-0044. Stable project keys alongside immutable, line-specific SPINE citations."""

from collections import Counter
from hashlib import sha256
import json
import re
from unicodedata import normalize

from .pillar_evidence import source_entries


def _key(*parts):
    data = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return sha256(data.encode("utf-8")).hexdigest()


def _clean(text):
    text = re.sub(r"^\s*(?:#{1,6}|[-*+]|\d+[.)])\s+", "", text)
    return " ".join(normalize("NFKC", text).strip("*_# ").split())


def catalog(project_id, text, entries=None):
    lines = text.splitlines()
    grouped = {}
    for line, entry in (source_entries(lines) if entries is None else entries).items():
        if entry.kind == "pillar":
            grouped.setdefault(entry.identifier, []).append(line)
    items = {}
    for anchor, numbers in grouped.items():
        first = numbers[0]
        body = [_clean(lines[i-1]) for i in numbers]
        title = body[0].split(":", 1)[0].strip("*_ ")
        if not title or title in ("支柱", "设计支柱", "游戏支柱"):
            title = body[0].split(":", 1)[-1].strip()
        if not title or not any(ch.isalnum() for ch in title):
            continue
        items[anchor] = (title, first, _key(body))
    counts = Counter(t.casefold() for t, _, _ in items.values())
    repeats = Counter()
    output = {}
    for anchor, (title, line, fingerprint) in items.items():
        # Never infer one-to-one continuity from a shared title. Order only breaks exact ties.
        name = title.casefold()
        identity = _key("pillar-v1", project_id, name, fingerprint if counts[name] > 1 else None)
        repeats[identity] += 1
        if repeats[identity] > 1:
            identity = _key(identity, repeats[identity])
        output[anchor] = dict(pillar_id=identity, title=title[:96], line=line, content_hash=fingerprint)
    return output


def annotate(project_id, text, entries, aspects):
    index = catalog(project_id, text, entries)
    for report in aspects.values():
        for finding in report["findings"]:
            for ref in finding["sources"]:
                row = index.get(ref["entry_id"])
                if row:
                    ref["pillar_id"] = row["pillar_id"]
    return index
