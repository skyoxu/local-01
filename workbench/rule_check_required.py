"""Find actual table material for explicit GDD dependencies."""

import csv
from pathlib import PurePosixPath
import re
import unicodedata

from .rule_check_table_cells import divider_row, markdown_cells


_TABLE_FILE = {".csv", ".tsv", ".md", ".markdown", ".txt"}
_TABLE_DIRECTIVE = re.compile(r"^\s*(?:required table|必需表|需要表)\s*[:：]\s*(.+?)\s*$", re.I)
_TABLE_INTRO = r"(?:按|参见|详见|见|依照)\s*"
_CHINESE_REFERENCE = re.compile(_TABLE_INTRO + r"(附表(?:[ \t]*[0-9一二三四五六七八九十]+)?)")
_LINKED_TABLE_INTRO = re.compile(_TABLE_INTRO + r"$")
_HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
_PLAIN_LABEL = re.compile(r"^\s*(附表(?:[ \t]*[0-9一二三四五六七八九十]+)?)[：:]?\s*$")


def _label(text):
    return " ".join(unicodedata.normalize("NFKC", text).strip(" \x60:：").split()).casefold()


def required_tables(text, visible):
    directive = _TABLE_DIRECTIVE.match(text)
    if directive:
        yield directive[1].strip("\x60"), directive.span(1)
        return
    for mention in _CHINESE_REFERENCE.finditer(visible):
        yield mention[1], mention.span(1)


def linked_table_reference(before, label):
    return bool(_LINKED_TABLE_INTRO.search(before) and _PLAIN_LABEL.fullmatch(label))


def table_file(target):
    return PurePosixPath(target.split("#", 1)[0].replace("\\", "/")).suffix.lower() in _TABLE_FILE


def _data_tables(rows):
    """Yield one first data line per real table, including repeated captions."""
    index = 0
    while index + 1 < len(rows):
        line, header = rows[index]
        following, next_text = rows[index + 1]
        fields = markdown_cells(header)
        separator = markdown_cells(next_text)
        if len(fields) < 2 or not all(fields) or len(separator) != len(fields) or following != line + 1:
            index += 1
            continue
        divider = divider_row(separator)
        if not divider and (header.strip().startswith("|") or next_text.strip().startswith("|")):
            index += 1
            continue
        data_index = index + (2 if divider else 1)
        if data_index >= len(rows):
            break
        data_line, raw = rows[data_index]
        data = markdown_cells(raw)
        if (data_line != line + data_index - index or len(data) != len(fields) or not any(data)
                or data == fields or divider_row(data)):
            index += 1
            continue
        yield data_line
        index = data_index + 1
        while index < len(rows) and rows[index][0] == rows[index - 1][0] + 1:
            if len(markdown_cells(rows[index][1])) != len(fields):
                break
            if index + 1 < len(rows) and divider_row(markdown_cells(rows[index + 1][1])):
                break
            index += 1


def _delimited(document):
    suffix = PurePosixPath(document.input.name).suffix.lower()
    if suffix not in {".csv", ".tsv"}:
        return None
    try:
        reader = csv.reader(document.input.text.splitlines(), delimiter="," if suffix == ".csv" else "\t", strict=True)
        header = next(reader, [])
        data = next(reader, [])
        if len(header) >= 2 and all(header) and len(data) == len(header) and any(data) and data != header:
            return reader.line_num
    except csv.Error:
        return None
    return None


def matching_tables(document, title=None, *, anchor_for=None):
    if title is None:
        line = _delimited(document)
        if line is not None:
            yield line
        else:
            yield from _data_tables(document.narrative)
        return
    label = title if anchor_for is not None else _label(title)
    used = set()
    group = []
    active = False
    text_by_line = dict(document.narrative)
    for number, text in document.narrative:
        heading = _HEADING.match(text)
        plain_label = _PLAIN_LABEL.match(text) if anchor_for is None else None
        if heading or plain_label:
            heading_text = (heading or plain_label)[1]
        elif re.fullmatch(r"\s*(===+|---+)\s*", text_by_line.get(number + 1, "")):
            heading_text = text if text.strip() else None
        else:
            heading_text = None
        if heading_text is not None:
            if active:
                yield from _data_tables(group)
            name = _label(heading_text)
            if anchor_for is not None:
                slug = anchor_for(heading_text)
                name = slug
                suffix = 0
                while name in used:
                    suffix += 1
                    name = f"{slug}-{suffix}"
                used.add(name)
            active = name == label
            group = []
        elif active:
            group.append((number, text))
    if active:
        yield from _data_tables(group)
