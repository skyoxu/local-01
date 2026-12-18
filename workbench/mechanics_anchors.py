"""Track complete GDD paragraph and table-row anchors across accepted revisions (AD-1, INV-5)."""

from collections import Counter
from difflib import SequenceMatcher
import re

from .mechanics_evidence import _cells, table_line_headers


_HEADING = re.compile(r"\s*(#{1,6})\s+\S")
_INLINE_LINE_POINTS = 320
_RULE_OPERATORS = frozenset("=<>≤≥≦≧≠≡≈＝＜＞+＋±×÷%％¬∧∨")
_INFIX_OPERATORS = frozenset("-−－*＊/／")
_DECIMAL_PUNCTUATION = frozenset(".,．，٫٬")


def share_line_context(mechanisms, *, lines=None, saved=None, pending=()):
    """Keep long original lines and pending source material once per snapshot."""
    saved = saved or {}
    context = {}
    for mechanism in mechanisms:
        for fact in mechanism["facts"]:
            for citation in (*fact["sources"], *fact.get("review_sources", ())):
                number = str(citation["line"])
                text = citation.get("line_text")
                if text is None:
                    text = lines[citation["line"] - 1][1] if lines is not None else saved[number]
                if len(text) > _INLINE_LINE_POINTS:
                    context[number] = text
                    citation.pop("line_text", None)
    for number, _ in pending:
        key = str(number)
        if lines is not None:
            context[key] = lines[number - 1][1]
        elif key in saved:
            context[key] = saved[key]
    return context


def merge_spans(spans):
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


class _DocumentAnchors:
    def __init__(self, source):
        self.metadata = source.metadata
        self.lines = list(source.lines())
        self.text = [text for _, text, _ in self.lines]
        first = next((n for n, line in enumerate(self.text, 1) if line.strip()), 0)
        self.title = first if first and self.text[first - 1].lstrip().startswith("# ") else 0
        self.keys = {}
        self.blocks = {}
        self.table_headers = table_line_headers(self.lines)
        path = {}
        n = 1
        header = None
        while n <= len(self.lines):
            line = self.text[n - 1]
            if not line.strip():
                header = None
                n += 1
                continue
            match = _HEADING.match(line)
            if match and n != self.title:
                level = len(match[1])
                path = {rank: text for rank, text in path.items() if rank < level}
                path[level] = line
            if n in self.table_headers or line.lstrip().startswith("|"):
                header = self.table_headers.get(n, header)
                if header is None:
                    header = line
                self._block(n, n + 1, (*path.values(), header))
                n += 1
                continue
            header = None
            end = n + 1
            if not match:
                while end <= len(self.lines) and end not in self.table_headers and self._prose(self.text[end - 1]):
                    end += 1
            self._block(n, end, tuple(path.values()))
            n = end
        self.counts = Counter(self.keys.values())
        self.numbers = {key: n for n, key in self.keys.items() if self.counts[key] == 1}

    @staticmethod
    def _prose(line):
        return bool(line.strip() and not line.lstrip().startswith("|") and not _HEADING.match(line))

    def _block(self, first, after, context):
        numbers = range(first, after)
        text = tuple(self.text[first - 1:after - 1])
        for n in numbers:
            self.keys[n] = (context, text, n - first)
            self.blocks[n] = numbers

    def expand(self, numbers):
        return {entry for n in numbers for entry in self.blocks.get(n, ()) if entry != self.title}


class _RevisionAnchors(_DocumentAnchors):
    """ADR-0047. Keep the original handoff passage IDs independent of extraction granularity."""
    def __init__(self, source):
        from .mechanics_blocks import structure
        self.metadata = source.metadata
        self.lines = list(source.lines())
        self.text = [text for _, text, _ in self.lines]
        first = next((n for n, line in enumerate(self.text, 1) if line.strip()), 0)
        self.title = first if first and self.text[first - 1].lstrip().startswith("# ") else 0
        self.table_headers = table_line_headers(self.lines)
        self.keys, self.blocks, self.parents = {}, {}, {}
        for block in structure(self.lines):
            for n in block.numbers:
                self.keys[n] = (block.context, block.key, n - block.numbers.start)
                self.blocks[n] = block.numbers
                self.parents[n] = block.parents
        self.counts = Counter(self.keys.values())
        self.numbers = {key:n for n,key in self.keys.items() if self.counts[key] == 1}


class AnchorMap:
    def __init__(self, old, new):
        self.old = _RevisionAnchors(old)
        self.new = _RevisionAnchors(new)
        self.removed = set()
        self.changed = set()
        self.pending = {}
        self.retained = {}
        self.replaced = {}
        self.change = {"added_lines": 0, "edited_lines": 0, "withdrawn_lines": 0}
        self.content_changed = False
        for tag, start, end, new_start, new_end in SequenceMatcher(a=self.old.text, b=self.new.text).get_opcodes():
            if tag == "equal":
                self.retained.update(zip(range(start + 1, end + 1), range(new_start + 1, new_end + 1)))
                continue
            before = {n for n in range(start + 1, end + 1) if self.old.text[n - 1].strip()}
            after = {n for n in range(new_start + 1, new_end + 1) if self.new.text[n - 1].strip()}
            if tag == "delete":
                self.removed.update(before)
                self.change["withdrawn_lines"] += len(before)
            elif tag == "insert":
                self.change["added_lines"] += len(after)
            else:
                self.change["edited_lines"] += len(after)
                targets = after - {self.new.title}
                for number in before:
                    matched = new_start + number - start
                    if end - start == new_end - new_start:
                        self.replaced[number] = (matched,) if matched in targets else ()
                    else:
                        self.replaced[number] = targets
            if before - {self.old.title} or after - {self.new.title}:
                self.content_changed = True
                self.changed.update(after)
                if not after:
                    self.changed.update((new_start, new_start + 1))
                for number in after - {self.new.title}:
                    old_number = start + number - new_start
                    prior = self.old.text[old_number - 1] if tag == "replace" and end - start == new_end - new_start else ""
                    text = self.new.text[number - 1]
                    cells = _cells(text) if number in self.new.table_headers else ()
                    spans = _changed_spans(prior, text, cells)
                    if spans:
                        self.pending[number] = spans
        self.changed = self.new.expand(self.changed)
        self.no_rule_text = not any(text.strip() and not _HEADING.match(text) for text in self.new.text)

    def review_candidates(self, previous_lines):
        # A changed heading or a duplicated block can invalidate an unchanged physical line.
        # Offer it for explicit recheck only. Never use this alignment to bind a fact.
        keys = {self.old.keys.get(n) for n in previous_lines}
        aligned = {self.retained[n] for n in previous_lines if n in self.retained}
        candidates = self.new.expand(aligned | {n for n,key in self.new.keys.items() if key in keys})
        # ADR-0047. Include intervening parent conditions when the governing scope changed.
        parents = {span for n in candidates for span in self.new.parents[n]
                   if self.new.keys[span.start] not in self.old.counts}
        return candidates | {n for span in parents for n in span}

    def carry(self, previous_lines):
        mapped = set()
        for previous in previous_lines:
            number, _ = self._number(previous)
            number = number if number is not None else self.retained.get(previous)
            mapped.update((number,) if number is not None else self.replaced.get(previous, ()))
        return self.new.expand(mapped)

    def carry_pending(self, earlier):
        pending = {number: set(spans) for number, spans in self.pending.items()}
        for previous, spans in earlier:
            number, _ = self._number(previous)
            number = number if number is not None else self.retained.get(previous)
            if number is not None and number != self.new.title:
                pending.setdefault(number, set()).update(map(tuple, spans))
            elif previous in self.replaced:
                self._carry_edited_spans(pending, previous, spans)
        return [(number, merge_spans(spans)) for number, spans in sorted(pending.items())]

    def _carry_edited_spans(self, pending, previous, spans):
        candidates = {number: self.new.text[number - 1] for number in self.replaced[previous]}
        old = self.old.text[previous - 1]
        for start, end in spans:
            fragment = old[start:end]
            found = [(number, at) for number, line in candidates.items() if (at := line.find(fragment)) >= 0]
            if len(found) == 1:
                number, at = found[0]
                if candidates[number].find(fragment, at + 1) < 0:
                    pending.setdefault(number, set()).add((at, at + len(fragment)))
                    continue
            for number, line in candidates.items():
                if meaningful_span(line, 0, len(line)):
                    pending.setdefault(number, set()).add((0, len(line)))

    def changed_blocks(self):
        blocks = {self.new.blocks[line] for line in self.changed}
        for block in sorted(blocks, key=lambda block: block.start):
            yield self.new.keys[block.start][0], " ".join(self.new.text[block.start - 1:block.stop - 1]), block

    def confirms_withdrawal(self, reference):
        block = self.old.blocks.get(reference["line"])
        return bool(block and all(number in self.removed for number in block)
                    and not any(reference["excerpt"] in line for line in self.new.text))

    def _number(self, old_number):
        key = self.old.keys.get(old_number)
        if key is None:
            return None, "anchor_unverified"
        if self.old.counts[key] != 1 or self.new.counts[key] > 1:
            return None, "anchor_ambiguous"
        number = self.new.numbers.get(key)
        if number is None:
            return None, "anchor_withdrawn" if old_number in self.removed else "anchor_changed"
        return number, None

    def remap(self, source):
        old_number = source["line"]
        if not 1 <= old_number <= len(self.old.lines):
            return None, "anchor_unverified"
        old_start, old_text, _ = self.old.lines[old_number - 1]
        start = source["start"] - old_start
        end = source["end"] - old_start
        saved = self.old.metadata
        if (source["source_id"] != saved["source_id"] or source["sha256"] != saved["sha256"]
                or source["revision"] != saved["revision"]
                or source.get("line_text", old_text) != old_text or not 0 <= start < end <= len(old_text)
                or old_text[start:end] != source["excerpt"]):
            return None, "anchor_unverified"
        number, problem = self._number(old_number)
        if problem:
            return None, problem
        offset, line, paragraph = self.new.lines[number - 1]
        return {**self.new.metadata, "line": number, "paragraph": paragraph, "line_text": line,
                "start": offset + start, "end": offset + end, "excerpt": source["excerpt"]}, None


def meaningful_span(text, start, end):
    return any(text[index].isalnum() or _rule_punctuation(text, index) for index in range(start, end))


def _rule_punctuation(text, index):
    char = text[index]
    if char in _RULE_OPERATORS:
        return True
    if char in "!！":
        return text[index + 1:index + 2] in ("=", "＝")
    if char in _DECIMAL_PUNCTUATION:
        return 0 < index < len(text) - 1 and text[index - 1].isdecimal() and text[index + 1].isdecimal()
    if char not in _INFIX_OPERATORS:
        return False
    left = index - 1
    right = index + 1
    while left >= 0 and text[left].isspace():
        left -= 1
    while right < len(text) and text[right].isspace():
        right += 1
    if char in "-−－" and right == index + 1 and right < len(text) and text[right].isdecimal():
        if left < 0 or text[left] in _RULE_OPERATORS or text[left] in "([":
            return True
    return left >= 0 and right < len(text) and (text[left].isalnum() or text[left] in ")]") and (
        text[right].isalnum() or text[right] in "([")


def _surviving_operator(text, boundary):
    left = right = boundary
    while left > 0 and _rule_punctuation(text, left - 1):
        left -= 1
    while right < len(text) and _rule_punctuation(text, right):
        right += 1
    return (left, right) if left != right else (0, len(text))


def _changed_spans(old, new, cells=()):
    if not old or max(len(old), len(new)) > 4096:
        return [(0, len(new))] if meaningful_span(new, 0, len(new)) else []
    spans = []
    for tag, before, after, start, end in SequenceMatcher(a=old, b=new).get_opcodes():
        if tag == "delete" and meaningful_span(old, before, after):
            if any(char.isalnum() for char in old[before:after]):
                start, end = next(((left, right) for left, right, _ in cells if left <= start <= right), (0, len(new)))
            else:
                start, end = _surviving_operator(new, start)
        if tag != "equal" and meaningful_span(new, start, end):
            spans.append((start, end))
    return merge_spans(spans)
