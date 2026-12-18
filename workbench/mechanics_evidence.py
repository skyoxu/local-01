"""Classify rule-table cells and reject conflicting source claims (AD-4)."""

from collections import defaultdict
import re
from unicodedata import normalize

from .mechanics_impact import SCOPE_KINDS, is_scope_text
from .paths import ProjectError


_SEPARATOR = re.compile(r"(?<!\\)\|")
_ALIGNMENT = re.compile(r"\s*:?-{3,}:?\s*")
_TERM = re.compile(r"[^\W_]+", re.UNICODE)
_NAV_INPUT = re.compile(r"\bRT-NAV`?\s+N[0-9]+\b")
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_HEADING = re.compile(r"\s*(#{1,6})\s+\S")
_BLOCK_PREFIX = re.compile(r"(?:#|>|[-+*]\s|\d+[.)]\s|\x60{3,}|~{3,})")
_MODE_CAPTION = re.compile(
    r"(?:"
    r"(?:mode|模式)\s*[:：]\s*(?P<label>[\w][\w +.-]{0,59})"
    r"|(?P<english>[a-z0-9+_-]+(?:\s+[a-z0-9+_-]+){0,3})\s+mode\s*[:：]?"
    r"|(?P<chinese>[\u3400-\u9fff]{1,16})模式\s*[:：]?"
    r")", re.IGNORECASE,
)
_ADDRESSED = re.compile(r"(?P<id>[A-Za-z0-9][A-Za-z0-9_.-]{0,63})@(?P<line>[0-9]{1,8})")
_CONNECTORS = {"and", "or", "is", "are", "a", "an", "the", "to", "of"}
_ANTECEDENT = frozenset({"trigger", "condition"})
_TRIGGER = frozenset({"trigger"})
_EFFECT = frozenset({"result"})
_FEEDBACK = frozenset({"feedback"})
_ROLES = {
    "condition": _ANTECEDENT, "conditions": _ANTECEDENT, "trigger": _TRIGGER,
    "precondition": _ANTECEDENT, "when": _ANTECEDENT, "if": _ANTECEDENT, "条件": _ANTECEDENT,
    "触发": _TRIGGER, "前提": _ANTECEDENT,
    "effect": _EFFECT, "result": _EFFECT, "results": _EFFECT, "then": _EFFECT,
    "single result": _EFFECT, "outcome": _EFFECT, "结果": _EFFECT, "效果": _EFFECT,
    "feedback": _FEEDBACK, "反馈": _FEEDBACK,
    "constraint": frozenset({"constraint"}), "constraints": frozenset({"constraint"}), "约束": frozenset({"constraint"}),
    "scope": frozenset({"scope"}), "范围": frozenset({"scope"}),
    "exception": frozenset({"exception"}), "例外": frozenset({"exception"}),
}
_ACTION_FACTS = {"trigger", "result"}
_TABLE_FIELDS = _ANTECEDENT | _EFFECT | _FEEDBACK


def focus_selection(lines, focus):
    addressed = _ADDRESSED.fullmatch(focus)
    row_id = addressed["id"] if addressed else focus
    candidates = _row_numbers(lines, row_id)
    if addressed:
        expected = int(addressed["line"])
        if expected not in candidates or _table_row(lines, expected) is None:
            raise ProjectError("mechanics_focus_mismatch", "Select an exact rule row using its ID and current line number.")
        return row_id, _table_row(lines, expected)
    if len(candidates) > 1:
        examples = ", ".join(f"{row_id}@{line}" for line in candidates[:5])
        raise ProjectError("mechanics_focus_ambiguous", f"Choose an exact rule row, such as {examples}.")
    if candidates:
        row = _table_row(lines, candidates[0])
        if row is None:
            raise ProjectError("mechanics_focus_mismatch", "The selected identifier has no supported rule table.")
        return row_id, row
    return None


def _row_numbers(lines, row_id):
    return [n for n, (_, line, _) in enumerate(lines, 1)
            if (cells := _cells(line)) and cells[0][2].strip().strip("`") == row_id]


def refresh_focus(previous, anchors):
    if not previous:
        return None
    identity = previous["row_id"]
    old_line = previous.get("line")
    first = _table_header(anchors.old.lines, old_line) if old_line is not None else None
    line = None
    if first is not None and (current := anchors.retained.get(first)) is not None:
        before, after = _table_signatures(anchors.old), _table_signatures(anchors.new)
        key = before[first]
        if after.get(current) == key and anchors.retained.get(first + 1) == current + 1:
            eligible = [n for n in _row_numbers(anchors.new.lines, identity) if _table_header(anchors.new.lines, n) == current]
            if len(eligible) == 1:
                unique = tuple(before.values()).count(key) == tuple(after.values()).count(key) == 1
                if unique or _retained_unique_row(anchors, old_line, eligible[0]):
                    line = eligible[0]
    return {"row_id": identity, "line": line}


def _retained_unique_row(anchors, old_line, new_line):
    row = anchors.old.text[old_line - 1]
    return (anchors.retained.get(old_line) == new_line
            and anchors.old.text.count(row) == anchors.new.text.count(row) == 1)


def _table_signatures(document):
    scopes = _section_scopes(document.lines, omit=document.title)
    signatures = {}
    for number in range(1, len(document.lines)):
        if headers := _header_cells(document.lines, number):
            signatures[number] = (scopes[number], _table_caption(document.lines, number),
                                  tuple(_normalized(cell[2]) for cell in headers))
    return signatures


def _table_caption(lines, first):
    before = first - 2
    if before >= 0 and not lines[before][1].strip():
        before -= 1
    if before < 0:
        return ""
    text = lines[before][1].strip()
    if not text or _BLOCK_PREFIX.match(text) or _cells(text):
        return ""
    return _normalized(text)


def _header_cells(lines, first):
    divider = _cells(lines[first][1])
    if divider and all(_ALIGNMENT.fullmatch(cell[2]) for cell in divider):
        headers = _cells(lines[first - 1][1])
        if len(headers) == len(divider):
            return headers
    return None


def table_line_headers(lines):
    headers = {}
    current = None
    width = 0
    for number, (_, text, _) in enumerate(lines, 1):
        cells = _header_cells(lines, number) if number < len(lines) else None
        if cells:
            current = text
            width = len(cells)
        elif current is not None and len(_cells(text)) != width:
            current = None
        if current is not None:
            headers[number] = current
    return headers


def _table_header(lines, number):
    expected = len(_cells(lines[number - 1][1]))
    for candidate in range(number - 2, 0, -1):
        if len(_cells(lines[candidate][1])) != expected:
            break
        if _header_cells(lines, candidate):
            return candidate
    return None


def _table_row(lines, number):
    first = _table_header(lines, number)
    if first is None:
        return None
    columns = _cells(lines[number - 1][1])
    names = _cells(lines[first - 1][1])
    roles = []
    for column, (_, _, header) in zip(columns[1:], names[1:]):
        kinds = _ROLES.get(" ".join(header.strip("`* ").casefold().split()))
        if kinds and _TERM.search(column[2]):
            roles.append((column, kinds))
    lead = (line for line in range(max(1, first - 2), first) if not _cells(lines[line - 1][1]))
    return number, (*lead, first, first + 1, number), roles


def _cells(row):
    pipes = [match.start() for match in _SEPARATOR.finditer(row)]
    if not pipes:
        return []
    boundaries = list(pipes)
    if row[:pipes[0]].strip():
        boundaries.insert(0, -1)
    if row[pipes[-1] + 1:].strip():
        boundaries.append(len(row))
    return [(start + 1, end, row[start + 1:end]) for start, end in zip(boundaries, boundaries[1:])]


def verify_row(facts, lines, number, roles, row_id, *, scope_lines=(), complete=True):
    offset, row, _ = lines[number - 1]
    references = [(fact["kind"], ref["start"] - offset, ref["end"] - offset)
                  for fact in facts if fact["status"] == "explicit" for ref in fact["sources"] if ref["line"] == number]
    if complete and not references:
        raise ValueError("The selected rule needs original evidence in its own row.")
    for (start, end, text), kinds in roles:
        citations = [(left, right) for kind, left, right in references if kind in kinds and start <= left < right <= end]
        terms = [match for match in _TERM.finditer(text) if match[0].casefold() not in _CONNECTORS]
        if complete and (not citations or not _covers(citations, start, terms)):
            raise ValueError("The selected rule omits substantive antecedent, effect, or constraint evidence.")
        event = _NAV_INPUT.search(text) if row_id == "M1" and kinds == _ANTECEDENT else None
        if event is not None:
            _verify_mode_transition(references, start, end, terms, event, complete)
    for fact in facts:
        if fact["status"] != "explicit":
            continue
        own = [(ref["start"] - offset, ref["end"] - offset) for ref in fact["sources"] if ref["line"] == number]
        other = {ref["line"] for ref in fact["sources"] if ref["line"] != number}
        if other and (fact["kind"] not in SCOPE_KINDS or not other.issubset(scope_lines)):
            raise ValueError("Only connected constraints can extend beyond the selected row.")
        if not all(_TERM.search(row[start:end]) for start, end in own):
            raise ValueError("Table headings are context, not explicit rule facts.")
        if not own:
            continue
        applicable = [cell for cell, kinds in roles if fact["kind"] in kinds]
        if roles and not applicable and fact["kind"] in _TABLE_FIELDS:
            raise ValueError("The selected table does not provide that fact role.")
        if applicable and not all(any(left <= start < end <= right for left, right, _ in applicable)
                                  for start, end in own):
            raise ValueError("The selected rule citation does not support its field.")


def _covers(citations, offset, words):
    return all(any(left <= offset + word.start() and offset + word.end() <= right
                   for left, right in citations) for word in words)


def _verify_mode_transition(references, start, end, words, event, complete):
    inputs = [word for word in words if event.start() <= word.start() and word.end() <= event.end()]
    states = [word for word in words if word not in inputs]
    for kind, required, other in (("trigger", inputs, states), ("condition", states, inputs)):
        citations = [(left, right) for actual, left, right in references if actual == kind and start <= left < right <= end]
        if (complete and (not citations or not _covers(citations, start, required))) or any(
            left < start + word.end() and start + word.start() < right for left, right in citations for word in other
        ):
            raise ValueError("The mode transition needs a separate input event and state conditions.")


def verify_distinct_claims(mechanisms, lines, report=None):
    def conflict(left, right, reason):
        if report is None:
            raise ValueError(reason)
        report([left, right], reason)

    ownership = defaultdict(list)
    repeated = {}
    line_words = {}
    scopes = _claim_scopes(lines)
    # ADR-0046. A single input may drive several systems. Results still require exclusive evidence.
    grounded = {m["id"] for m in mechanisms if any(
        f["kind"] == "result" and f["status"] == "explicit" and f["sources"] for f in m["facts"])}
    for mechanism in mechanisms:
        for fact in mechanism["facts"]:
            if fact["status"] != "explicit":
                continue
            for ref in fact["sources"]:
                start, end = ref["start"], ref["end"]
                if fact["kind"] in _ACTION_FACTS:
                    claims = ownership[(fact["kind"], ref["source_id"], ref["line"])]
                    shared = fact["kind"] == "trigger" and mechanism["id"] in grounded
                    for old_start, old_end, owner, other in claims:
                        if (start < old_end and old_start < end and owner != mechanism["id"]
                                and not (shared and owner in grounded)):
                            conflict(other, fact["id"], "Overlapping action evidence belongs to more than one mechanism.")
                    claims.append((start, end, mechanism["id"], fact["id"]))
                    number = ref["line"]
                    if number not in line_words:
                        line_words[number] = _normalized(lines[number - 1][1])
                    key = (fact["kind"], ref["source_id"], scopes[number], line_words[number],
                           _normalized(ref["excerpt"]))
                    owner, line, other = repeated.setdefault(key, (mechanism["id"], number, fact["id"]))
                    if owner != mechanism["id"] and not (shared and owner in grounded and line == number):
                        conflict(other, fact["id"], "The same original operation is repeated under competing mechanism IDs.")


def quantity_warnings(facts, lines):
    """Report conflicting identifiers without changing the model's values or rejecting a citation."""
    authorities = defaultdict(list)
    normalized = {}
    scopes = _claim_scopes(lines)
    affected = {}
    for fact in facts:
        quantity = fact["quantity_id"]
        if fact["kind"] != "constraint" or quantity is None or fact["status"] != "explicit":
            continue
        for ref in fact["sources"]:
            number, start, end = ref["line"], ref["start"], ref["end"]
            claims = authorities[(ref["source_id"], number)]
            for old_start, old_end, old_quantity, other in claims:
                if start < old_end and old_start < end and old_quantity != quantity:
                    affected.setdefault(other, None)
                    affected.setdefault(fact["id"], None)
            claims.append((start, end, quantity, fact["id"]))
            phrase = _authority_phrase(ref["excerpt"])
            if phrase is not None:
                key = (ref["source_id"], scopes[number], phrase)
                old_quantity, other = normalized.setdefault(key, (quantity, fact["id"]))
                if old_quantity != quantity:
                    affected.setdefault(other, None)
                    affected.setdefault(fact["id"], None)
    return list(affected)


def _claim_scopes(lines):
    sections = _section_scopes(lines)
    paragraphs = defaultdict(list)
    modes = {}
    mode = previous = None
    for _, text, paragraph in lines:
        if _HEADING.match(text):
            mode = previous = None
            continue
        if paragraph is None:
            continue
        if paragraph != previous:
            if caption := _MODE_CAPTION.fullmatch(text.strip()):
                mode = _normalized(next(value for value in caption.groups() if value is not None))
            modes[paragraph] = mode
        previous = paragraph
        if is_scope_text(text):
            paragraphs[paragraph].append(_normalized(text))
    return {n: (sections[n], modes.get(paragraph), tuple(paragraphs[paragraph]))
            for n, (_, _, paragraph) in enumerate(lines, 1)}


def _section_scopes(lines, omit=None):
    scopes = {}
    path = []
    for n, (_, line, _) in enumerate(lines, 1):
        if n != omit and (match := _HEADING.match(line)):
            depth = len(match[1])
            path = [(rank, title) for rank, title in path if rank < depth]
            path.append((depth, _normalized(line)))
        scopes[n] = tuple(path)
    return scopes


def _normalized(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def _authority_phrase(excerpt):
    text = normalize("NFKC", excerpt).casefold().strip().rstrip(".。；;")
    numbers = list(_NUMBER.finditer(text))
    if len(numbers) != 1:
        return None
    number = numbers[0]
    first, rest = text[:number.start()], text[number.end():]
    if not any(char.isalpha() for char in first + rest):
        return None
    whole, _, fraction = number[0].partition(".")
    canonical = whole.lstrip("0") or "0"
    if fraction.rstrip("0"):
        canonical += "." + fraction.rstrip("0")
    return "".join((first + canonical + rest).split())
