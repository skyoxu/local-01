"""Locate declared rule tables and keep their original evidence (AD-4)."""

from decimal import Decimal
import re
import unicodedata

from .rule_check_applicability import applicability_markers, substantiated_exclusion
from .rule_check_documents import evidence
from .rule_check_table_cells import divider_row, markdown_cells


_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
_NUMBER = re.compile(r"[+-]?[0-9]{1,24}(?:\.[0-9]{1,18})?")
_EXCLUSIONS = re.compile(r"^(G[234])\s*[:：]\s*(?:not applicable|不适用)"
                         r"(?:\s*[:：—-]|\s+because|\s*因为)?\s*(.*)$", re.I)
_UNCLEAR_EXCLUSIONS = {"", "unknown", "pending", "tbd", "to be determined", "none", "待定", "待补充", "不清楚", "未知", "无"}


def unit_text(value):
    return " ".join(unicodedata.normalize("NFKC", value).strip(" \x60*").split())


def normalized(value):
    return unit_text(value).casefold()


def decimal(value):
    text = unicodedata.normalize("NFKC", value).strip()
    if not _NUMBER.fullmatch(text):
        raise ValueError("Expected a finite decimal with an explicit value.")
    return Decimal(text)


def decimal_text(value):
    return format(value, "f")


def layer_result(findings, table, reason):
    statuses = {finding["status"] for finding in findings}
    return {
        "status": "issue" if "issue" in statuses else "pending" if "pending" in statuses else "pass",
        "applicability": "applicable", "reason": reason, "table": table, "findings": findings,
    }


def declared_exclusions(documents, layer):
    exclusions = []
    for document in documents:
        for line, text in document.narrative:
            match = _EXCLUSIONS.fullmatch(text.strip())
            if match and match[1].upper() == layer:
                reason = match[2].strip()
                exclusions.append((reason, evidence(document, line)))
    return exclusions


def exclusion_conflicts(documents, layer, refs):
    exclusions = declared_exclusions(documents, layer)
    if not exclusions:
        return []
    return [finding("conflicting_applicability", "pending", sources=[*(ref for _, ref in exclusions), *refs])]


def empty_layer(documents, layer, table, markers, reason):
    markers = {ref["source_id"] + "/" + str(ref["line"]): ref
               for ref in (*markers, *applicability_markers(documents, layer))}
    if markers:
        refs = list(markers.values())
        unresolved = [finding("missing_rule_rows", "pending", sources=refs),
                      *exclusion_conflicts(documents, layer, refs)]
        return layer_result(unresolved, table, reason)
    exclusions = declared_exclusions(documents, layer)
    if len(exclusions) == 1 and normalized(exclusions[0][0]).rstrip(".。") not in _UNCLEAR_EXCLUSIONS and (
            substantiated_exclusion(layer, exclusions[0][0])):
        reason, source = exclusions[0]
        return {"status": "not_applicable", "applicability": "excluded", "reason": reason,
                "table": table, "findings": [finding("explicit_exclusion", "not_applicable", sources=[source])]}
    unresolved = ([finding("unproven_exclusion", "pending", sources=[source for _, source in exclusions])]
                  if exclusions else [])
    return {"status": "pending", "applicability": "unknown", "reason": reason, "table": table, "findings": unresolved}


def finding(code, status, *, sources=(), **details):
    return {"code": code, "status": status, "sources": list(sources), **details}


def _cells(raw):
    return [item.strip("\x60").replace(r"\|", "|") for item in markdown_cells(raw)]


def _rows(document, sections):
    active = None
    headings = []
    for line, text in document.narrative:
        if match := _HEADING.match(text):
            while headings and headings[-1][0] >= len(match[1]):
                headings.pop()
            label = normalized(match[2])
            headings.append((len(match[1]), label, line))
        section = next((item for item in reversed(headings) if any(
            item[1] == name or item[1].startswith(name + suffix)
            for name in sections for suffix in (" ", ":", "—", "（", "(")
        )), None)
        if match:
            if section is not None and section[2] == line:
                yield section, None, line, None
            active = None
            continue
        cells = _cells(text)
        if not cells or active is not None and line != active[0] + 1:
            active = None
        if not cells:
            continue
        if active is not None:
            _, header, in_table, bare_header = active
            aligned = len(header) == len(cells)
            if not in_table and aligned and divider_row(cells):
                active = (line, header, True, bare_header)
                continue
            bare_row = not text.lstrip().startswith("|")
            plain_table = (section is not None and bare_header and bare_row and aligned and len(header) >= 2
                           and all(header) and any(cells) and cells != header and not divider_row(cells))
            if in_table or plain_table:
                active = (line, header, True, bare_header)
                yield section, header, line, cells
                continue
        active = (line, cells, False, not text.lstrip().startswith("|"))


def declared_rows(documents, sections, prefixes):
    rows, markers = [], []
    for document in documents:
        for section, header, line, cells in _rows(document, sections):
            if header is None:
                markers.append(evidence(document, line))
                continue
            # Row identifier is also a declaration in native material outside a canonical section.
            if section is None and not normalized(cells[0]).startswith(prefixes):
                continue
            rows.append({"columns": header, "cells": cells, "source": evidence(document, line)})
    return rows, markers


def fields(row, aliases):
    result = {}
    columns, cells = row["columns"], row["cells"]
    if len(columns) != len(cells):
        return result
    for column, cell in zip(columns, cells):
        key = aliases.get(normalized(column))
        if key:
            if key in result:
                return {}
            result[key] = cell
    return result


def column_aliases(**columns):
    return {alias: field for field, aliases in columns.items() for alias in (field, *aliases)}
