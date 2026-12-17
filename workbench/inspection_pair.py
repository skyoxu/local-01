"""ADR-0046. Offer a reversible migration of a single legacy DBT pair without a model."""
import re

from .inspection_preview import verify
from .rule_check_table_cells import divider_row, markdown_cells
from .rule_check_tables import decimal

_LEGACY = re.compile(r"(DBT-?\d+)\s+([^()（）|]+?)[（(]([^()（）|]+)[）)]", re.I)


def proposal(markdown, line):
    lines = re.split(r"\r\n?|\n", markdown)
    # Only a standalone, adjacent authority and consumer. Never resolve ambiguity by row proximity.
    if not 4 <= line <= len(lines) or line < len(lines) and markdown_cells(lines[line]):
        return None
    header, divider, *rows = map(markdown_cells, lines[line-4:line])
    if (header != ("参数","作用域","类型","数值","单位") or len(divider)!=5 or not divider_row(divider)
            or any(len(row)!=5 or not all(row) for row in rows)
            or [row[2] for row in rows] != ["权威","消费"]
            or rows[0][1] != rows[1][1] or rows[0][3:] != rows[1][3:]):
        return None
    try:
        decimal(rows[0][3])
    except ValueError:
        return None
    a, b = (_LEGACY.fullmatch(row[0]) for row in rows)
    if not a or not b or a[2].strip() != b[2].strip() or not a[2].strip() or a[1] == b[1]:
        return None
    outside = "\n".join(lines[:line-4]+lines[line:])
    if any(m[1].casefold() in outside.casefold() for m in (a, b)):
        return None
    table = ["| ID | 作用域 | 类型 | 数值 | 单位 | 出处 |", "|---|---|---|---|---|---|"]
    for row, match in zip(rows, (a,b)):
        table.append("| " + " | ".join([match[2].strip(), *row[1:], match[1]+" "+match[3]]) + " |")
    return "\n".join(table)


def preview(db, scope, path, item, line):
    candidate = proposal(item["markdown"], line)
    if not candidate:
        return dict(phase="unmatched")
    start = line - 3
    check = verify(db, scope, path, item, start, candidate, "G2", span=4)
    return dict(phase="ready", replacement=candidate, start=start, check=check)
