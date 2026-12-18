"""Structural source coordinates shared by extraction, revision and inspection (ADR-0047)."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from .mechanics_evidence import table_line_headers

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


def structure(lines):
    """Never attach a neighboring heading, table or list item to a prose paragraph."""
    headers = table_line_headers(lines)
    path = {}
    ancestors = []
    title = next((i for i, (_, line, _) in enumerate(lines, 1) if line.strip()), None)
    n, header = 1, None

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

    def introduces_list(line):
        return line.rstrip().rstrip("*_").rstrip().endswith((":", "："))

    def indentation(line):
        return len(line[:len(line)-len(line.lstrip())].expandtabs(4))

    while n <= len(lines):
        kind = classify(n)
        text = lines[n-1][1]
        if kind != "table":
            header = None
        if not kind:
            n += 1
            continue
        after = n + 1
        if kind == "heading" and not (n == title and text.lstrip().startswith("# ")):
            level = len(_HEADING.match(text)[1])
            path = {rank:value for rank,value in path.items() if rank < level}
            path[level] = text
        elif kind == "code":
            marker = _FENCE.match(text)[1]
            end = re.compile(r"\s*" + marker[0] + "{" + str(len(marker)) + r",}\s*")
            while after <= len(lines):
                after += 1
                if end.fullmatch(lines[after-2][1]):
                    break
        elif kind in ("paragraph","list"):
            while after <= len(lines) and classify(after) == "paragraph":
                # A sibling lead-in starts a new scope, even without a blank separator.
                following = lines[after-1][1]
                if kind == "list" and introduces_list(following) and indentation(following) <= indentation(text):
                    break
                after += 1
        elif kind == "table":
            header = headers.get(n,header or text)
        content = [line for _,line,_ in lines[n-1:after-1]]
        context = (*path.values(), *((header,) if header else ()))
        # A list owns indented paragraphs, including those separated by blank lines.
        # A prose lead-in also governs list items at its own indentation.
        indent = indentation(text)
        if kind in ("list", "paragraph"):
            while ancestors:
                level, lead, _, _ = ancestors[-1]
                if level < indent or (level == indent and lead and kind == "list"):
                    break
                ancestors.pop()
        else:
            ancestors.clear()
        context += tuple(entry[2] for entry in ancestors)
        key = sha256(json.dumps([kind,context,content],ensure_ascii=False).encode()).hexdigest()
        numbers = range(n, after)
        yield Block(kind, numbers, context, key, tuple(entry[3] for entry in ancestors))
        if kind == "list":
            ancestors.append((indent, False, tuple(content), numbers))
        elif kind == "paragraph" and introduces_list(content[-1]):
            ancestors.append((indent, True, ("intro", key), numbers))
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
