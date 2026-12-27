"""Identify explicitly situated GDD evidence entries (E03.2, AD-4)."""

import re
from typing import NamedTuple

from .markdown_blocks import narrative_lines


_KINDS = ("pillar", "premise", "mechanic")
_GROUP = {
    "pillar": r"(?:(?:core|game) )?(?:design )?pillars?|(?:核心)?(?:游戏|设计|玩法)?支柱(?:清单)?",
    "premise": (
        r"(?:(?:game |design |core )?(?:premise|vision|concept)|goals and context|(?:project|design) goals|"
        r"(?:游戏|设计)?(?:前提|愿景|概念|目标)|核心(?:体验|概念)|目标与背景|"
        r"(?:游戏|设计)?(?:概要|概述)与目标|(?:game |design )?overview (?:and|&) goals|"
        r"目标(?:玩家)?体验(?:\s*(?:（target (?:player )?experience）|\(target (?:player )?experience\)))?|"
        r"target (?:player )?experience)"
    ),
    "mechanic": (
        r"(?:(?:game(?:play)? |core |primary )?mechanics?|(?:core )?(?:gameplay )?loop|"
        r"win\s*(?:/|and)\s*(?:loss|lose)(?: conditions)?|"
        r"(?:核心|游戏|玩法|主要)?机制|(?:核心)?(?:玩法|游戏)?循环|规则|(?:胜负|胜败|输赢)条件)"
    ),
}
_ENTRY = {
    "pillar": r"^(?:pillar\s+\S|(?:设计)?支柱[\s\d一二三四五六七八九十])",
    "mechanic": r"^(?:mechanic\s+\S|[^。！？!?]{1,45}(?:机制|循环)$|(?:机制|规则)[\s\d一二三四五六七八九十])",
}
_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$")
_LABEL = re.compile(r"^ {0,3}([^:：]{1,75})[：:][ \t]*(.*)$")
_LIST = re.compile(r"^[ \t]*(?:[-+*]|\d+[.)])[ \t]+\S")
_ITEM_PREFIX = re.compile(r"(?:[-+*]|\d+[.)])[ \t]+")
_SETEXT = re.compile(r"^ {0,3}(?:={2,}|-{3,})\s*$")
_UNRELATED = re.compile(
    r"(?:target audience|background and rationale|unique selling points(?: \(usps\))?|controls and input|"
    r"art and audio direction|art style|audio and music|technical specifications|"
    r"difficulty curve|economy and resources|(?:player|level) progression|success metrics|out of scope|"
    r"世界(?:观|设定)|故事(?:背景|设定)|剧情(?:背景|设定)|(?:视觉|美术|音频|交互)(?:方向|风格|设计|反馈)?|"
    r"目标受众|背景与理由|技术规格|经济系统|成长系统|开发范围)", re.I,
)


class SourceEntry(NamedTuple):
    kind: str
    identifier: str
    body_start: int | None


# ADR-0044. Strip section numbering on headings, never infer roles from free prose.
_SECTION_NUMBER = re.compile(
    r"^(?:\d+(?:\.\d+)*[.、．)]?\s+|\d+[、．]|[一二三四五六七八九十]+[、.．]|第[一二三四五六七八九十\d]+[章节])\s*"
)


def _role(title):
    for kind in _KINDS:
        if re.fullmatch(_GROUP[kind], title, re.IGNORECASE):
            return kind, False
        if kind in _ENTRY and re.search(_ENTRY[kind], title, re.IGNORECASE):
            return kind, True
    return None, False


def _section(line, following):
    heading = _HEADING.match(line)
    section_text = heading[2] if heading else line
    label = _LABEL.match(section_text)
    title = (label[1] if label else section_text).strip().strip("*_")
    if heading or label or _SETEXT.fullmatch(following):
        title = _SECTION_NUMBER.sub("", title).strip("*_")
    kind, entry = _role(title) if heading or label or len(title) <= 48 else (None, False)
    unrelated = _UNRELATED.fullmatch(title) is not None
    if heading:
        return len(heading[1]), kind, entry or bool(label and label[2].strip()), unrelated
    if label and (kind or unrelated or not label[2].strip()):
        return 7, kind, bool(label[2].strip()), not kind
    if not label and (kind is not None or unrelated or
                      len(title) <= 75 and _SETEXT.fullmatch(following)):
        return 7, kind, entry, not kind
    return None


def _anchor(section, headings, number):
    level, declared, named, unrelated = section
    while headings and headings[-1][0] >= level:
        headings.pop()
    inherited, fixed = headings[-1][1:] if headings else (None, None)
    kind = None if unrelated else declared or inherited
    if kind is None:
        fixed = None
    elif inherited == "pillar" and fixed is not None and kind == inherited:
        # Named subheadings of a pillar describe that same pillar.
        pass
    elif declared:
        fixed = number if named else None
    else:
        fixed = fixed or number
    headings.append((level, kind, fixed))
    return kind, fixed


def _mechanic_body_start(line):
    start = len(line) - len(line.lstrip(" \t"))
    item = _ITEM_PREFIX.match(line, start)
    if item is not None:
        start = item.end()
    heading = _HEADING.match(line[start:])
    if heading is not None:
        start += heading.start(2)
    text = line[start:]
    label = _LABEL.match(text)
    label_kind = _role(label[1].strip().strip("*_"))[0] if label else None
    if label:
        body = label[2].lstrip("*_ \t")
        if not body:
            return None
        if heading is not None or item is not None or label_kind == "mechanic" or text.startswith(("*", "_")):
            return start + label.end(2) - len(body)
    if heading is not None or _role(text.strip().strip("*_"))[0] == "mechanic":
        return None
    return start


def _store_entry(evidence, number, line, kind, entry_id, *, section=False):
    if kind == "mechanic":
        start = _mechanic_body_start(line)
        if start is None:
            return
    else:
        start = None if section else 0
    evidence[number] = SourceEntry(kind, f"{kind}:{entry_id}", start)


def source_entries(lines):
    """Identify documented sections and keep list children with their owning entry."""
    headings = []
    evidence = {}
    paragraph = None
    list_item = None
    list_indent = None
    after_blank = False
    for number, line in narrative_lines(lines):
        if _SETEXT.fullmatch(line):
            continue
        expanded = line.expandtabs(4)
        indent = len(expanded) - len(expanded.lstrip(" "))
        following = lines[number] if number < len(lines) else ""
        nested_item = list_indent is not None and indent > list_indent
        item = _LIST.match(line)
        section = None if nested_item or item else _section(line, following)
        if section is not None:
            kind, fixed = _anchor(section, headings, number)
            paragraph = list_item = list_indent = None
            after_blank = False
            if kind and fixed is not None:
                _store_entry(evidence, number, line, kind, fixed, section=True)
            continue
        if not line.strip():
            paragraph = None
            after_blank = True
            continue
        if not headings or headings[-1][1] is None:
            continue
        _, kind, fixed = headings[-1]
        if fixed is None:
            if item:
                if list_indent is None or indent <= list_indent:
                    list_item, list_indent = number, indent
            elif list_item is not None and indent <= list_indent and after_blank:
                # Prose after a list is outside its entries.
                continue
            if paragraph is None:
                paragraph = number
            fixed = list_item or paragraph
        after_blank = False
        _store_entry(evidence, number, line, kind, fixed)
    return evidence


def substantive_roles(text):
    """Find roles supported by document body text, including inline labels."""
    lines = text.splitlines()
    roles = set()
    for number, entry in source_entries(lines).items():
        line = lines[number - 1]
        if entry.body_start is not None:
            body = line[entry.body_start:]
        else:
            heading = _HEADING.match(line)
            label = _LABEL.match(heading[2] if heading else line)
            body = label[2] if label else ""
        if any(character.isalnum() for character in body):
            roles.add(entry.kind)
    return roles
