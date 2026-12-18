"""Select original visual and interaction passages without changing source offsets."""

import re

from .design_projection import gds_reference, gds_source_lines
from .markdown_blocks import narrative_lines


_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$")
_LABEL = re.compile(r"^\s*([^:：]{1,75})[：:]\s*(.*)$")
_SETEXT = re.compile(r"^ {0,3}(?:={2,}|-{3,})\s*$")
_SEPARATOR = re.compile(r"[\s|:*.=_-]+")
_ART_DIRECTION = r"\bart\s+(?:direction|style)\b"
_MIXED_ART_DIRECTION = (
    r"\bart\s+(?:and|&)\s+audio\s+(?:direction|style)\b|"
    r"(?:视觉|美术)(?:与|和|及|、)(?:音频|音效)(?:方向|设计|风格)?"
)
_MIXED_HEADING = re.compile(_MIXED_ART_DIRECTION, re.I)
_AUDIO_BODY = re.compile(
    r"\b(?:audio|sounds?|soundtracks?|music|sfx|chimes?|bells?|volume|reverb|melod(?:y|ies)|pitch)\b|"
    r"音频|音效|声音|音乐|配乐|钟声|铃声|音量|混响", re.I,
)
_VISUAL_BODY = re.compile(
    r"\b(?:lighting|lights?|camera|visible|shapes?|silhouettes?|textures?|glow|sprites?|icons?|render(?:ing)?|"
    r"orange|amber|blue|red|green|contrast)\b|画面|灯光|轮廓|俯视|镜头|材质|亮度|灰雾", re.I,
)
_PLAIN_DIRECTION = re.compile(
    r"(?:视觉(?:方向|设计|表现)?|美术(?:方向|风格)?|画面风格|色彩方案|交互(?:方向|设计|流程|反馈)?|"
    r"界面(?:设计)?|操作反馈|操作与输入|输入方式|用户体验|visual(?: direction| design| identity| style)?|"
    rf"{_ART_DIRECTION}|{_MIXED_ART_DIRECTION}|"
    r"interaction(?: design| flow)?|ui|ux|controls|design direction|colors|layout(?: & spacing)?)", re.I,
)
_OTHER_SECTION = re.compile(
    r"(?:玩法(?:概述|循环|规则)?|机制(?:设计)?|(?:核心|游戏)?规则|(?:游戏)?目标|(?:资源|战斗|经济|成长|叙事)(?:系统|设计|规则)?|"
    r"(?:世界观|剧情|故事|背景)(?:设定|简介|背景)?|技术(?:方案|限制|规格)?|交付(?:范围)?|"
    r"[\w ]{0,16}(?:系统|设定|总览|范围)|(?:gameplay|mechanics|rules|economy|combat|story|lore|progression|"
    r"(?:project |game |feature )?scope|goals|requirements|audio(?: direction| and music)?|sound|narrative|technical(?: design| notes| specifications)?))", re.I,
)
_CATEGORIES = {
    "visual": re.compile(
        r"视觉|美术|画面风格|色彩|配色|颜色|版式|布局|visual|brand\s*(?:&|and)\s*style|"
        rf"{_ART_DIRECTION}|{_MIXED_ART_DIRECTION}|"
        r"\b(?:colors?|typography|layout|spacing|elevation|depth|iconography)\b", re.I,
    ),
    "interaction": re.compile(
        r"交互|操作反馈|界面|输入方式|用户体验|操控|information architecture|component patterns|"
        r"\b(?:interaction|controls?|feedback|input|interface|navigation|ux|ui)\b", re.I,
    ),
}
_NARRATIVE = {
    "visual": re.compile(
        r"^\s*(?:[-*]\s+)?(?:(?:画面|场景|视觉|美术)(?:风格)?|配色|色调|主色调|图标)"
        r"(?:将|会|应|用|采用|使用|以|为|是|呈现|保持|结合|设为|突出|强调|表现|从|整体).+",
    ),
    "interaction": re.compile(
        r"^\s*(?:[-*]\s+)?(?:玩家(?:按|点击|触摸|滑动)|界面|交互|控件|手柄|输入|确认|选择|翻牌|点击|按键|按下)"
        r".*(?:响应|提示|反馈|显示|闪动|振动|震动|播放|弹出|打开|关闭|确认|提交|出现|跳转)",
    ),
}
# ADR-0031/32. These headings in native UX output need an actual response in the body.
_NATIVE_CONTROLS = re.compile(r"^(?:[0-9]+[.、)]\s*)?(?:基础操作|组件行为|战斗反馈|状态与切换|信息架构)$")
_CONTROL_RESPONSE = re.compile(
    r"显示|隐藏|提示|高亮|闪烁|闪动|弹出|跳转|返回|切换到|禁用|置灰|不可用|打开|关闭|"
    r"说明原因|结算后更新|可查看|不可点击|无法选中|取消选中|触发|播放|震动|振动|变为|更新为"
)
_MAX_EXCERPTS = 10


def _kinds(title):
    return tuple(key for key, pattern in _CATEGORIES.items() if pattern.search(title))


def _body(lines):
    first = next((index for index, (_, line) in enumerate(lines) if line.strip()), len(lines))
    if first < len(lines) and lines[first][1].strip() == "---":
        end = next((index for index in range(first + 1, len(lines))
                    if lines[index][1].rstrip() in ("---", "...")), None)
        if end is not None:
            key = next((line for _, line in lines[first + 1:end]
                        if line.strip() and not line.lstrip().startswith("#")), "")
            if re.match(r"^[A-Za-z_][\w-]*:(?:[ \t]|$)", key):
                first = end + 1
    for number, line in narrative_lines((line for _, line in lines[first:]), start=first + 1):
        if line.strip() and not _SEPARATOR.fullmatch(line):
            yield number, line


def _heading(line, following):
    markdown = _HEADING.match(line)
    section = markdown[2] if markdown else line
    label = _LABEL.match(section)
    title = (label[1] if label else section).strip().strip("*_")
    body = label[2].strip() if label else ""
    other = _OTHER_SECTION.fullmatch(title) is not None
    if markdown:
        return len(markdown[1]), title, body if not other and _kinds(title) else ""
    relevant = _PLAIN_DIRECTION.fullmatch(title) is not None
    known = relevant or other
    if label:
        return (7, title, body if relevant else "") if known or not body else None
    setext = bool(_SETEXT.fullmatch(following)) and len(title) <= 75
    return (7, title, "") if known or setext else None


def _reference(documents, source, number, line):
    quote = line.strip()[:280].rstrip()
    if not quote:
        return None
    try:
        ref = gds_reference(documents, {"source_id": source["source_id"], "line": number, "quote": quote})
    except ValueError:
        return None
    return {**ref, "revision": source["revision"], "offset_unit": "unicode_code_point"}


def direction(source, *, artifact_category=None):
    excerpts = {category: [] for category in _CATEGORIES}
    sections = []
    documents = gds_source_lines((source,))
    lines = documents[source["source_id"]][1]
    for number, line in _body(lines):
        following = lines[number][1] if number < len(lines) else ""
        heading = _heading(line, following)
        passage = line
        if heading:
            level, title, passage = heading
            while sections and sections[-1][0] >= level:
                sections.pop()
            active = _kinds(title)
            if not active and (title == "操作与输入" or (
                    artifact_category == "interaction" and _NATIVE_CONTROLS.fullmatch(title))):
                active = ("native_controls",)
            mixed = _MIXED_HEADING.search(title) is not None
            if not active and sections and level < 7 and not _OTHER_SECTION.fullmatch(title):
                active, mixed = sections[-1][1:]
            sections.append((level, active, mixed))
            if not passage:
                continue
        label = _LABEL.match(line)
        explicit = _kinds(label[1]) if label else ()
        inherited = sections[-1][1] if sections else ()
        if inherited == ("native_controls",):
            inherited = ("interaction",) if _CONTROL_RESPONSE.search(passage) else ()
        unstructured = not sections or sections[-1][0] == 1
        narrative = tuple(key for key, pattern in _NARRATIVE.items() if unstructured and pattern.search(line))
        categories = dict.fromkeys((*explicit, *inherited, *narrative))
        if label and _OTHER_SECTION.fullmatch(label[1].strip()):
            categories = {}
        if (sections and sections[-1][2] and "visual" in categories and _AUDIO_BODY.search(passage)
                and not (_VISUAL_BODY.search(passage) or _CATEGORIES["visual"].search(passage))):
            categories.pop("visual")
        if not categories:
            continue
        ref = _reference(documents, source, number, line)
        if ref is None:
            continue
        for category in categories:
            if len(excerpts[category]) < _MAX_EXCERPTS:
                excerpts[category].append(ref)
    if artifact_category is not None:
        return excerpts[artifact_category]
    return excerpts
