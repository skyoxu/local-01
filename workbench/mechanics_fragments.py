"""Scoped, deterministic short citations for model output (ADR-0047)."""
from hashlib import sha256
import json
import re

from .design_projection import gds_reference

GUIDE = (
    " Optional fragments are [line,ref,parts]. Use {line,ref} for the whole trimmed line (max 280 chars), "
    "or {line,ref,part} for a 1-based part in parts (each is [start,end) in Unicode code points). "
    "Use {source_id,line,quote} for other exact excerpts. Never mix these forms or sources."
)


def fragments(source, rows):
    stamp = f"{source.source_id}/{source.revision}/{source.document.sha256}/"
    for number, line in rows:
        key = sha256(f"{stamp}{number}".encode()).hexdigest()[:16]
        parts = []
        for match in re.finditer(r"[^，。；！？、|;!?]+", line):
            quote = match[0].strip()
            if not quote or len(quote) > 280 or quote == line.strip():
                continue
            start = line.find(quote)
            if start == line.rfind(quote):
                parts.append([start, start + len(quote)])
        yield number, key, parts


def encode_prompt(source, instructions, data, limit):
    def encode():
        return instructions + "\n" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))

    basic = instructions.replace(GUIDE, "") + "\n" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(basic.encode()) > limit:
        return basic
    # The optional index must never displace a source line, correction or review context.
    data["fragments"] = list(fragments(source, data["lines"]))
    indexed = encode()
    del data["fragments"]
    return indexed if data["lines"] and len(indexed.encode()) <= limit else basic


class Citations:
    def __init__(self, source, lines, included):
        self.source = source
        self.rows = [(offset, text if n in included else "") for n, (offset, text, _) in enumerate(lines, 1)]
        self.documents = {source.source_id: (source.metadata, self.rows)}
        self.lookup = None

    def resolve(self, ref):
        if isinstance(ref, dict) and ref.keys() in ({"line", "ref"}, {"line", "ref", "part"}):
            if self.lookup is None:
                rows = ((n, text) for n, (_, text) in enumerate(self.rows, 1) if text.strip())
                self.lookup = {}
                for number, key, parts in fragments(self.source, rows):
                    if key in self.lookup:
                        raise ValueError("Ambiguous fragment ID.")
                    self.lookup[key] = (number, parts)
            number, parts = self.lookup[ref["ref"]]
            if type(ref["line"]) is not int or ref["line"] != number:
                raise ValueError("Incorrect citation line.")
            line = self.rows[number-1][1]
            quote = line.strip()
            if "part" in ref:
                part = ref["part"]
                if type(part) is not int or not 1 <= part <= len(parts):
                    raise ValueError("Unknown fragment number.")
                start, end = parts[part-1]
                quote = line[start:end]
            ref = dict(source_id=self.source.source_id, line=number, quote=quote)
        return gds_reference(self.documents, ref)


def response_schema(work):
    """Only the top-level index in the actual source envelope authorizes short references."""
    from . import mechanics, mechanics_patch
    patch = (work.mechanics_feedback or {}).get("patch")
    schema = mechanics_patch.SCHEMA if patch else mechanics.MECHANICS_SCHEMA
    if _issued(work._scoped_prompt()):
        return schema
    return literal_schema(bool(patch))


def literal_schema(patch):
    from copy import deepcopy
    from . import mechanics, mechanics_patch
    literal = deepcopy(mechanics_patch.SCHEMA if patch else mechanics.MECHANICS_SCHEMA)
    fields = literal["properties"]
    if not patch:
        fields = fields["mechanisms"]["items"]["properties"]
    refs = fields["facts"]["items"]["properties"]["source_refs"]
    refs["items"] = refs["items"]["anyOf"][0]
    return literal


def _issued(prompt):
    """Only the current source envelope counts, never examples or earlier repair data."""
    try:
        entries = json.loads(prompt.split("\n", 2)[1]).get("fragments", [])
        index = {}
        for number, key, parts in entries:
            if (type(number) is not int or number < 1 or not isinstance(key, str)
                    or key in index or not isinstance(parts, list)):
                return {}
            index[key] = (number, len(parts))
        return index
    except (ValueError, TypeError, IndexError, AttributeError, RecursionError):
        return {}


def _allowed(ref, index):
    key = ref.get("ref")
    if not isinstance(key, str) or key not in index:
        return False
    line, count = index[key]
    if type(ref.get("line")) is not int or ref["line"] != line:
        return False
    return "part" not in ref or (type(ref["part"]) is int and 1 <= ref["part"] <= count)


def restrict(prompt, text):
    """Reject unissued shorthand per row without losing the remaining evidence."""
    index = _issued(prompt)
    from . import mechanics_patch as patch
    try:
        data = patch._read(text)
        changed = False
        for row in (data["facts"] if "facts" in data else patch._rows(data)):
            refs = row.get("source_refs")
            for ref in refs if isinstance(refs, list) else ():
                if isinstance(ref, dict) and ("ref" in ref or "part" in ref) and not _allowed(ref, index):
                    ref["ref"] = "index_not_supplied"
                    changed = True
        return patch.encode(data) if changed else text
    except patch._INVALID:
        return text


def recover_result(result, receipt):
    """A reconnect must use the signed original envelope, never a newly expanded budget."""
    digest = getattr(receipt, "digest", None)
    prompt = None
    for message in result.get("messages", ()):
        if message.get("type") != "user":
            continue
        body = message.get("content")
        if isinstance(body, list):
            parts = [part.get("text") for part in body if isinstance(part, dict) and part.get("type") == "text"]
            body = "".join(parts) if all(isinstance(t, str) for t in parts) else None
        for candidate in (message.get("text"), body):
            if isinstance(candidate, str) and sha256(candidate.encode()).hexdigest() == digest:
                prompt = candidate
    return dict(result, text=restrict(prompt, result["text"]))
