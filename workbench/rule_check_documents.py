"""GDD links and heading anchors adapted from check_docs.py (Apache-2.0)."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import PurePosixPath
import re
import stat
import unicodedata
from urllib.parse import unquote

from .gds_sources import DesignInput
from .intake import MAX_INPUT_BYTES, decode_design_text
from .markdown_blocks import narrative_lines
from .paths import ProjectError, attributes, pin_directory, pin_project_file, validate_name
from .rule_check_required import linked_table_reference, matching_tables, required_tables, table_file


# Modified from check_docs.py at 38c4a026: frozen file inventory and Windows path rules.
_LINK_OPEN = re.compile(r"\[((?:[^\]\\]|\\.)*)\]\(\s*")
_LINK_END = re.compile(r"(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
_REF = re.compile(r"\[([^\[\]]+)\]\[([^\[\]]*)\]")
_DEFINITION = re.compile(r"^ {0,3}\[([^\]]+)\]:\s*(<[^>]+>|\S+)")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
_ESCAPED_PAREN = re.compile(r"\\([()])")
_CODE = re.compile(r"(?<!\x60)(\x60+)(?!\x60).*?(?<!\x60)\1(?!\x60)")
_ATX = re.compile(r"^ {0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_SETEXT = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_HTML_ID = re.compile(r"<a\s[^>]*\b(?:id|name)\s*=\s*[\"']([^\"']+)[\"']", re.I)
_REQUIRED = re.compile(r"^(?:required\s+(file|section)|必需(附件|章节))\s*[:：]\s*(.+?)\s*$", re.I)
_STATUS = re.compile(r"^\s*(?:\*\*)?status(?:\*\*)?\s*:(?:\*\*)?\s*(.+?)\s*$", re.I)
_STATUSES = {"idea", "designed", "in progress", "implemented", "changed — code pending", "cut"}
_MARKUP = re.compile(r"[*_~\x60]|<[^>]+>")
_MAX_ATTACHMENTS = 64
_TEXT = {".md", ".markdown", ".txt", ".csv", ".tsv"}


def document_lines(text, *, visible_fragments=False):
    lines = text.splitlines()
    if lines and lines[0] == "---":
        closing = next((i for i, item in enumerate(lines[1:], 1) if item in ("---", "...")), None)
        if closing is not None:
            return list(narrative_lines(lines[closing + 1:], start=closing + 2, visible_fragments=visible_fragments))
    return list(narrative_lines(lines, visible_fragments=visible_fragments))


def evidence(document, line, *, span=None):
    start, text = document.lines[line]
    first, last = span if span else (len(text) - len(text.lstrip()), len(text.rstrip()))
    return {
        "source_id": document.identity, "name": document.input.name, "sha256": document.sha256,
        "line": line, "start": start + first, "end": start + min(last, first + 280),
        "excerpt": text[first:min(last, first + 280)],
    }


class SourceDocument:
    def __init__(self, selected_id, document):
        self.input = document
        self.sha256 = document.sha256
        self.identity = sha256(f"{selected_id}/{document.name}/{self.sha256}".encode()).hexdigest()
        self.lines = {}
        start = 0
        for number, raw in enumerate(document.text.splitlines(keepends=True), 1):
            self.lines[number] = (start, raw.splitlines()[0])
            start += len(raw)
        self.narrative = document_lines(document.text)


def _destination_end(text, start):
    if text.startswith("<", start):
        close = text.find(">", start + 1)
        return close + 1 if close != -1 else start
    depth, pos = 0, start
    while pos < len(text):
        char = text[pos]
        if char == "\\" and pos + 1 < len(text) and text[pos + 1] in "()":
            pos += 2
            continue
        if char.isspace() or char == ")" and depth == 0:
            break
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        pos += 1
    return pos if depth == 0 else start


def _inline_links(text):
    last = 0
    for opening in _LINK_OPEN.finditer(text):
        if opening.start() < last:
            continue
        start = opening.end()
        end = _destination_end(text, start)
        closing = _LINK_END.match(text, end) if end > start else None
        if closing is not None:
            last = closing.end()
            yield opening, (start, end), last


def _heading_slug(heading):
    # Upstream GitHub-style punctuation filtering, including Unicode headings.
    fragments, last = [], 0
    for opening, _, end in _inline_links(heading):
        fragments.extend((heading[last:opening.start()], opening[1]))
        last = end
    heading = "".join((*fragments, heading[last:])).lower()
    heading = _MARKUP.sub(lambda m: "_" if m[0] == "_" else "", heading)
    return "".join("-" if ch.isspace() else ch for ch in heading
                   if ch.isspace() or ch in "_-" or unicodedata.category(ch)[0] in "LMN")


def _anchors(document):
    headings = set()
    used = set()
    previous = None
    for line, text in document.narrative:
        headings.update(unquote(item.lower()) for item in _HTML_ID.findall(text))
        match = _ATX.match(text)
        heading = match[1] if match else None
        if heading is None and previous and previous[0] == line - 1 and _SETEXT.fullmatch(text):
            heading = previous[1]
        if heading:
            slug = _heading_slug(heading)
            key = slug
            suffix = 0
            while key in used:
                suffix += 1
                key = f"{slug}-{suffix}"
            used.add(key)
        previous = (line, text) if text.strip() and not heading else None
    return headings | used


def _blank_inline_code(text):
    return _CODE.sub(lambda match: " " * len(match[0]), text)


def _ref_key(label):
    return " ".join(label.lower().split())


def _references(document):
    definitions = {}
    for line, text in document.narrative:
        if match := _DEFINITION.match(_blank_inline_code(text)):
            key = _ref_key(match[1])
            if key in definitions:
                yield line, match.span(1), match[1], "duplicate_reference"
            definitions[key] = (line, match.span(2), match[2])
            yield line, match.span(2), match[2], "link"
    for line, text in document.narrative:
        visible = _blank_inline_code(text)
        for opening, span, _ in _inline_links(visible):
            kind = "table_link" if linked_table_reference(visible[:opening.start()], opening[1]) else "link"
            yield line, span, text[slice(*span)], kind
        if not _DEFINITION.match(visible):
            for match in _REF.finditer(visible):
                key = _ref_key(match[2] or match[1])
                if key not in definitions:
                    yield line, match.span(), key, "undefined_reference"
        for target, span in required_tables(text, visible):
            yield line, span, target, "table"
        if match := _REQUIRED.match(text):
            kind = (match[1] or match[2]).lower()
            target = match[3].strip("\x60")
            if kind in ("file", "附件"):
                yield line, match.span(3), target, "link"
            else:
                yield line, match.span(3), "#" + _heading_slug(target), "section"


def reference_target(origin, raw):
    """Resolve against the relative inventory key before touching the filesystem."""
    target = raw.strip()[1:-1].strip() if raw.startswith("<") and raw.endswith(">") else raw.strip()
    if target.startswith("//"):
        return None, "", "absolute_reference"
    if _SCHEME.match(target):
        # Drive letters are also URI schemes.
        return None, "", "external_unverified" if target.lower().startswith(("http:", "https:", "mailto:")) else "absolute_reference"
    file_part, _, anchor = target.partition("#")
    try:
        file_part = unquote(_ESCAPED_PAREN.sub(r"\1", file_part.split("?", 1)[0]), errors="strict")
        anchor = unquote(_ESCAPED_PAREN.sub(r"\1", anchor), errors="strict").lower()
    except UnicodeError:
        return None, "", "invalid_reference"
    if not file_part:
        return origin, anchor, None
    if file_part.startswith(("/", "\\")):
        return None, "", "absolute_reference"
    parts = list(PurePosixPath(origin).parts[:-1])
    try:
        for part in file_part.replace("\\", "/").split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if not parts:
                    return None, "", "outside_project"
                parts.pop()
                continue
            validate_name(part)
            if part.startswith("."):
                return None, "", "private_reference"
            parts.append(part)
    except ProjectError:
        return None, "", "invalid_reference"
    return "/".join(parts), anchor, None


def _capture(project, name, *, material_pins=None):
    """Read only an explicitly referenced single-link file beneath pinned directories."""
    path = project
    parts = PurePosixPath(name).parts
    if not parts:
        return None, "missing_file"
    try:
        with ExitStack() as stack:
            for part in parts[:-1]:
                part_path = path / part
                if attributes(part_path) is None:
                    return None, "missing_file"
                path = stack.enter_context(pin_directory(part_path))
                if path.name.startswith(".") or path.parent != part_path.parent:
                    return None, "unsafe_reference"
            path /= parts[-1]
            info = attributes(path)
            if info is None:
                return None, "missing_file"
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return None, "unsafe_reference"
            actual = stack.enter_context(pin_project_file(path, protect_contents=True))
            if actual.name.startswith(".") or actual.parent != path.parent:
                return None, "unsafe_reference"
            with actual.open("rb") as stream:
                raw = stream.read(MAX_INPUT_BYTES + 1)
            if len(raw) > MAX_INPUT_BYTES:
                return None, "attachment_too_large"
            text, encoding = decode_design_text(raw) if path.suffix.lower() in _TEXT else ("", "binary")
            if material_pins is not None:
                material_pins.enter_context(stack.pop_all())
        return DesignInput(name, raw, encoding, text), None
    except ProjectError:
        return None, "unsafe_reference"
    except (OSError, UnicodeError):
        return None, "unreadable_file"


def _entry(document):
    return {"name": document.input.name, "source_id": document.identity, "sha256": document.sha256}


def inspect_structure(project, selected_id, inputs, *, observe_inventory=None, material_pins=None):
    if not inputs:
        if observe_inventory is not None:
            observe_inventory(())
        return {"status": "pending", "applicability": "applicable", "reason": "Select a GDD or import its TXT.",
                "findings": [], "documents": []}, []
    documents = [SourceDocument(selected_id, item) for item in inputs]
    known = {item.input.name.lower(): (item, None) for item in documents}
    anchor_cache = {}
    findings = []
    table_dependencies = []
    attachments = 0
    if not any(text.strip() and not _ATX.fullmatch(text) for _, text in documents[0].narrative):
        findings.append({"code": "missing_design_body", "target": inputs[0].name, "status": "issue", "sources": []})
    for document in documents:
        for line, text in document.narrative:
            match = _STATUS.match(text)
            if match and match[1].strip().lower() not in _STATUSES:
                findings.append({"code": "unknown_document_status", "target": match[1], "status": "pending",
                                 "sources": [evidence(document, line)]})
        for line, span, target, kind in _references(document):
            if kind == "table" and not (table_file(target) or target.startswith("#")):
                table_dependencies.append((document, line, target, None, None))
                continue
            name, anchor, problem = reference_target(document.input.name, target)
            if kind not in {"link", "section", "table", "table_link"}:
                problem = kind
            if problem is None:
                key = name.lower()
                if key not in known:
                    attachments += 1
                    original, error = (None, "attachment_limit")
                    if attachments <= _MAX_ATTACHMENTS:
                        original, error = _capture(project, name, material_pins=material_pins)
                    entry = SourceDocument(selected_id, original) if original is not None else None
                    known[key] = (entry, error)
                    if entry is not None and original.encoding != "binary":
                        documents.append(entry)
                entry, problem = known[key]
                if entry is not None and anchor:
                    if entry.input.encoding == "binary":
                        problem = "unverified_anchor"
                    else:
                        if key not in anchor_cache:
                            anchor_cache[key] = _anchors(entry)
                        if anchor not in anchor_cache[key]:
                            problem = "missing_anchor"
            if problem is None and kind in {"table", "table_link"}:
                table_dependencies.append((document, line, target, entry, anchor or None))
                continue
            uncertain = {"undefined_reference", "unverified_anchor", "external_unverified", "attachment_limit",
                         "attachment_too_large", "unreadable_file"}
            status = "pending" if problem in uncertain else "issue" if problem else "pass"
            findings.append({"code": problem or "resolved_reference", "target": target, "status": status,
                             "sources": [evidence(document, line, span=span)]})
    for document, line, target, entry, anchor in table_dependencies:
        eligible = [(entry, anchor)] if entry is not None else [(item, target) for item in documents]
        located = [(item, number) for item, title in eligible
                   for number in matching_tables(item, title, anchor_for=_heading_slug if anchor else None)]
        findings.append({
            "code": "resolved_table" if len(located) == 1 else "ambiguous_table" if located else "missing_table",
            "target": target, "status": "pass" if len(located) == 1 else "pending" if located else "issue",
            "sources": [evidence(document, line), *(evidence(item, match) for item, match in located)],
        })
    statuses = {item["status"] for item in findings}
    status = "issue" if "issue" in statuses else "pending" if "pending" in statuses else "pass"
    inventory = tuple(item for item, _ in known.values() if item is not None)
    if observe_inventory is not None:
        observe_inventory(inventory)
    report = {"status": status, "applicability": "applicable",
              "reason": "G1 checks the design body and declared references in this project.",
              "findings": findings, "documents": [_entry(item) for item in inventory]}
    return report, documents
