"""Locate original narrative lines outside Markdown code examples."""

import re


_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LIST = re.compile(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])( +|$)")
_QUOTE = re.compile(r" {0,3}> ?")
_COMMENT = re.compile(r"<!--|-->")


def _quote_body(line):
    depth = offset = 0
    while marker := _QUOTE.match(line, offset):
        offset = marker.end()
        depth += 1
    return depth, line[offset:]


def narrative_lines(lines, *, start=1, visible_fragments=False):
    """Keep original numbers and text, respecting list-relative indentation."""
    containers = []
    fence = None
    comment = False
    for number, line in enumerate(lines, start):
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        if fence is not None:
            opening, column, quote_depth = fence
            depth, body = _quote_body(expanded[column:]) if indent >= column else (0, "")
            if depth >= quote_depth:
                marker = _FENCE.match(body) if depth == quote_depth else None
                if marker is not None and marker[1].startswith(opening) and not marker[2].strip():
                    fence = None
                continue
            # Leaving a blockquote also ends any unclosed fence in it.
            fence = None

        if not comment and line.strip():
            while containers and indent < containers[-1]:
                containers.pop()
            column = containers[-1] if containers else 0
            item = _LIST.match(expanded[column:])
            if item is not None:
                spaces = len(item[1])
                column += item.end() - spaces + (spaces if 1 <= spaces <= 4 else 1)
                containers.append(column)
                indent = len(expanded) - len(expanded[column:].lstrip(" "))
            if indent - column >= 4:
                continue

            depth, body = _quote_body(expanded[column:])
            marker = _FENCE.match(body)
            if marker is not None and (marker[1][0] == "~" or "`" not in marker[2]):
                fence = (marker[1], column, depth)
                continue

        start_at = 0
        fragments = []
        commented = comment
        for marker in _COMMENT.finditer(line):
            if marker[0] == "<!--" and not comment:
                fragments.append(line[start_at:marker.start()])
                commented = comment = True
            elif marker[0] == "-->" and comment:
                start_at = marker.end()
                comment = False
        if not commented:
            yield number, line
        elif visible_fragments:
            if not comment:
                fragments.append(line[start_at:])
            visible = "".join(fragments)
            if visible.strip():
                yield number, visible
