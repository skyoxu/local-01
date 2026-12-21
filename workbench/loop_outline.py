"""Read the designer's explicit numbered loop separately from runtime witnesses."""

import re

_TITLE = re.compile(r"#{1,6}\s+(?:\d+[.、 ]\s*)?(?:(?:核心玩法|核心|玩法|游戏核心)循环(?:\s*[（(]core (?:gameplay )?loop[）)])?|core (?:gameplay )?loop)\s*#*\s*$", re.I)
_ITEM = re.compile(r"(\d{1,2})[.)、．]\s*(\S.*)")


def outline(text):
    """No ordering guessed from adjacent citations, dependencies or generated names."""
    active = False
    fence = None
    points = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if fence:
            if line.startswith(fence):
                fence = None
            continue
        if line.startswith(("\x60\x60\x60", "~~~")):
            if active:
                return []
            fence = line[:3]
            continue
        if not active:
            active = bool(_TITLE.fullmatch(line))
            continue
        if line.startswith("#"):
            break
        if not line:
            continue
        item = _ITEM.fullmatch(line)
        if not item:
            if points:
                return []
            continue
        if int(item[1]) != len(points)+1 or len(points) >= 8 or len(item[2]) > 600:
            return []
        points.append(dict(line=number, text=item[2]))
    return points if len(points) >= 2 else []
