"""Structural source coordinates shared by extraction, revision and inspection (ADR-0047)."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from .mechanics_evidence import _header_cells, table_line_headers

_HEADING = re.compile(r"\s*(#{1,6})\s+\S")
_LIST = re.compile(r"\s*(?:[-*+]|\d+[.)、])\s+\S")
_FENCE = re.compile(r"\s*([\x60]{3,}|~{3,})")
GUIDE = (
    " Blocks are [stable id,type,first line,last line]. Batches are [first block,last block,"
    "previous context,next context] by 1-based block number, inclusive. Review each primary block once "
    "in this single request. Neighbors are context only in that batch. Combine all evidence into one result."
)


@dataclass(frozen=True)
class Block:
    kind: str
    numbers: range
    context: tuple
    key: str
    parents: tuple[range, ...]


def _indent(text):
    return len(text[:len(text)-len(text.lstrip())].expandtabs(4))


def _lead(text):
    return text.rstrip().rstrip("*_").rstrip().endswith((":", "："))


@dataclass(frozen=True)
class _Scope:
    """A container's source span and stable identity are kept together."""
    indent: int
    role: str
    token: tuple
    numbers: range
    rank: int = 0

    def contains(self, indent, role, rank, table_start):
        if self.role == "table":
            return table_start == self.numbers.start
        if indent != self.indent:
            return indent > self.indent
        if self.role == "heading":
            return not rank or rank > self.rank
        # Captions can also introduce unindented content, until a peer or section boundary.
        return self.role == "caption" and role not in ("caption", "heading")


def _end(lines, n, kind, classify, captioned):
    """Keep fences opaque and soft-wrapped conditions together."""
    text = lines[n-1][1]
    after = n + 1
    if kind == "code":
        marker = _FENCE.match(text)[1]
        end = re.compile(r"\s*" + marker[0] + "{" + str(len(marker)) + r",}\s*")
        while after <= len(lines):
            after += 1
            if end.fullmatch(lines[after-2][1]):
                break
    elif kind in ("paragraph", "list"):
        indent = _indent(text)
        while after <= len(lines) and classify(after) == "paragraph":
            following = lines[after-1][1]
            depth = _indent(following)
            if depth < indent or _lead(lines[after-2][1]):
                break
            # Within an existing caption, a peer caption starts the next group.
            if _lead(following) and (kind == "list" or captioned or depth > indent):
                break
            after += 1
    return after


def structure(lines):
    """Resolve every block against one stack, including section and table boundaries."""
    scopes = []
    title = next((i for i, (_, line, _) in enumerate(lines, 1) if line.strip()), None)
    headers = table_line_headers(lines)

    def classify(i):
        text = lines[i-1][1]
        if not text.strip():
            return None
        if _FENCE.match(text):
            return "code"
        if _HEADING.match(text):
            return "heading"
        if i in headers or text.lstrip().startswith("|"):
            return "table"
        return "list" if _LIST.match(text) else "paragraph"

    n, table_start = 1, None
    while n <= len(lines):
        kind = classify(n)
        if kind != "table":
            table_start = None
        if not kind:
            n += 1
            continue
        text = lines[n-1][1]
        indent = _indent(text)
        if kind == "table" and (table_start is None or indent != _indent(lines[table_start-1][1])
                                or (n < len(lines) and _header_cells(lines, n))):
            table_start = n
        captioned = any(s.indent == indent and s.role == "caption" for s in scopes)
        after = _end(lines, n, kind, classify, captioned)
        numbers = range(n, after)
        content = [lines[i-1][1] for i in numbers]
        rank = len(_HEADING.match(text)[1]) if kind == "heading" else 0
        role = "caption" if kind == "paragraph" and _lead(content[-1]) else kind
        while scopes and not scopes[-1].contains(indent, role, rank, table_start):
            scopes.pop()
        context = tuple(scope.token for scope in scopes)
        key = sha256(json.dumps([kind,context,content],ensure_ascii=False).encode()).hexdigest()
        yield Block(kind, numbers, context, key, tuple(scope.numbers for scope in scopes))

        is_title = n == title and text.lstrip().startswith("# ")
        if not is_title and (role in ("heading", "caption", "list") or n == table_start):
            scopes.append(_Scope(indent, role, (role, key), numbers, rank))
        n = after


def batch_plan(lines, included, target=8192):
    # A single large block stays intact. The hard 128 KiB limit applies to the whole request.
    available = set(included)
    scoped = [(offset, text if n in available else "", para)
              for n,(offset,text,para) in enumerate(lines,1)]
    blocks, spans = [], []
    seen = Counter()
    start, used = 1, 0
    for block in structure(scoped):
        cost = sum(len(json.dumps([n,scoped[n-1][1]],ensure_ascii=False).encode()) for n in block.numbers)
        if used and used + cost > target:
            spans.append((start,len(blocks)))
            start, used = len(blocks)+1, 0
        used += cost
        key = block.key[:16]
        seen[key] += 1
        name = key if seen[key] == 1 else f"{key}.{seen[key]}"
        blocks.append([name,block.kind,block.numbers.start,block.numbers.stop-1])
    if used:
        spans.append((start,len(blocks)))
    batches = [[a,b,a-1 if a>1 else None,b+1 if b<len(blocks) else None] for a,b in spans]
    return dict(blocks=blocks,batches=batches)


def line_batches(plan):
    """Offer just physical ranges under pressure. Keep all primary rows in the original request."""
    blocks = plan["blocks"]
    return [[blocks[a-1][2],blocks[b-1][3],
             blocks[left-1][2:] if left else None,blocks[right-1][2:] if right else None]
            for a,b,left,right in plan["batches"]]
