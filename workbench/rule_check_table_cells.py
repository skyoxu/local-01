"""Parse table boundaries consistently across the deterministic checks."""

import re


_BOUNDARY = re.compile(r"\\.|(?P<pipe>\|)")
_DIVIDER = re.compile(r":?-{3,}:?")


def markdown_cells(raw):
    text = raw.strip()
    delimiters = [match.start() for match in _BOUNDARY.finditer(text) if match["pipe"]]
    if not delimiters:
        return ()
    edges = [-1, *delimiters, len(text)]
    cells = [text[lo + 1:hi].strip() for lo, hi in zip(edges, edges[1:])]
    start = 1 if delimiters[0] == 0 else 0
    end = -1 if delimiters[-1] == len(text) - 1 else len(cells)
    return tuple(cells[start:end])


def divider_row(cells):
    return bool(cells) and all(_DIVIDER.fullmatch(cell) for cell in cells)
