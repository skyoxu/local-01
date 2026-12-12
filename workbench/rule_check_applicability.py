"""Recognize explicit rule dependencies and substantiated exclusions (INV-5)."""

import re

from .rule_check_documents import evidence


_DECLARATION = re.compile(r"^\s*(G[234])\s*[:：]\s*", re.I)
_APPLICABLE = re.compile(r"^(?:applicable|required|适用|需要|必需)(?:\s*[:：—-].*)?$", re.I)
_CLAUSE = re.compile(r"[^，。；！？!?;\n]+")
_CONJUNCTION = re.compile(r"(?:\b(?:but|and)\b|但(?:是)?|不过|然而|同时|并且|而且|且)", re.I)

_SHARED = re.compile(
    r"(?:共享|共用|跨(?:系统|场景)|共同使用|沿用|引用|权威).{0,38}(?:数值|参数|价格|成本|常量|上限|阈值|取值)|"
    r"(?:数值|参数|价格|成本|常量|上限|阈值|取值).{0,38}(?:共享|共用|由.+?权威|以.+?为准|跨系统使用)|"
    r"\b(?:shared|reused|authoritative|global|cross.system)\b.{0,48}"
    r"\b(?:values?|parameters?|costs?|prices?|thresholds?|limits?|constants?)\b|"
    r"\b(?:use|uses|follow|follows|reference|references)\b.{0,25}\bDBT\b", re.I,
)
_ORDERED = re.compile(
    r"有序分支|条件分支|状态转移|(?:前提|条件|状态).{0,30}(?:分支|路由|兜底|首匹配|转移)|"
    r"(?:分支|路由|兜底).{0,24}(?:优先级|覆盖|待补|基于条件)|若.{1,42}(?:否则|优先)|"
    r"\b(?:ordered|conditional|state.dependent)\s+(?:branches?|routes?|transitions?|outcomes?)\b|"
    r"\b(?:branches?|routes?|fallback)\b.{0,36}\b(?:precedence|priority|conditions?|state|pending)\b|"
    r"\bif\b.{2,70}\b(?:otherwise|else)\b", re.I,
)
_SHARED_EXCLUSION = re.compile(
    r"(?:不(?:使用|涉及|包含|引用|存在|共享|共用)|没有|无)\s*(?:任何|跨系统的?|重复使用的?)?\s*"
    r"(?:(?:共享|共用|权威|统一)\s*)?(?:数值|参数|价格|成本|常量|阈值|数据来源)|"
    r"\b(?:(?:no|without)\s+(?:any\s+)?(?:shared|reused|common|authoritative|cross.system)\s+"
    r"(?:values?|parameters?|costs?|prices?|constants?|thresholds?)|"
    r"(?:does|do) not (?:reuse|share) (?:any\s+)?(?:numeric\s+)?(?:values?|parameters?|prices?|constants?))\b", re.I,
)
_ORDERED_EXCLUSION = re.compile(
    r"(?:不(?:使用|涉及|包含|存在|需要)|没有|无)\s*(?:任何)?\s*(?:有序分支|顺序分支|条件分支|状态转移|条件路由)|"
    r"\b(?:(?:no|without)|(?:does|do) not (?:use|have|involve|include))\s+(?:any\s+)?"
    r"(?:ordered\s+|conditional\s+|state.dependent\s+)?(?:branches?|routing|state transitions?)\b", re.I,
)

_ZH_DOMAIN = r"(?:数值|伤害|奖励|加成|收益|倍率|乘数|上限|容量|资源|积分|护盾|补给|分数|分值|增益|经验|折扣|产出|金币)"
_ZH_OP = r"(?:叠加|累加|叠算|相加|相乘|乘以|乘算|翻倍|加算|共同结算|联合结算|取整|截断|封顶|裁剪)"
_EN_DOMAIN = r"\b(?:numeric|damage|rewards?|bonuses?|multipliers?|resources?|scores?|limits?|capacity|supply|gains?)\b"
_EN_OP = r"\b(?:stack(?:s|ing)?|compound(?:s|ed|ing)?|multipl(?:y|ies|ied)|doubl(?:e|es|ed)|clamp(?:s|ed)?|round(?:s|ed)?|cap(?:s|ped)?|add(?:s|ed)? together)\b"
_COMPOSITION = re.compile(
    rf"组合(?:数值|结算|计算)|{_ZH_DOMAIN}.{{0,42}}{_ZH_OP}|{_ZH_OP}.{{0,32}}{_ZH_DOMAIN}|"
    rf"compound numeric(?:al)? (?:values?|rules?|calculations?)|{_EN_DOMAIN}.{{0,55}}{_EN_OP}|"
    rf"{_EN_OP}.{{0,45}}{_EN_DOMAIN}", re.I,
)
_ZH_EXCLUSION = re.compile(
    r"(?:不(?:使用|涉及|包含|存在|进行|需要|计算|含有)|没有|无)\s*(?:任何|相关|此类)?\s*"
    r"(?:组合(?:数值|结算|计算)|数值(?:组合|叠加|规则|计算|运算|系统)|叠加(?:奖励|数值|加成)|数字(?:运算|计算)|分数(?:计算|叠加))"
)
_EN_EXCLUSION = re.compile(
    r"\b(?:no|without|(?:does|do) not (?:use|have|involve|include|combine|calculate))\s+"
    r"(?:any\s+)?(?:(?:compound(?:ed)?|combin(?:ed|ing)|stacked|numerical)\s+"
    r"(?:numerical\s+|numeric\s+)?(?:rules?|inputs?|values?|calculations?|arithmetic|results?|systems?)|"
    r"arithmetic|numeric(?:al)? state)\b", re.I,
)
_NEGATED = re.compile(r"不(?:会|能|可)?\s*(?:叠加|累加|叠算|相加|相乘|乘以|乘算|翻倍|加算|取整|截断|封顶)|"
                      r"\b(?:never|not)\s+(?:stack|compound|multiply|double|clamp|round|cap)\b", re.I)
_RULES = {
    "G2": (_SHARED, (_SHARED_EXCLUSION,)),
    "G3": (_ORDERED, (_ORDERED_EXCLUSION,)),
    "G4": (_COMPOSITION, (_ZH_EXCLUSION, _EN_EXCLUSION)),
}


def _positive(text, layer):
    rule, negative = _RULES[layer]
    for candidate in _CLAUSE.finditer(text):
        for part in _CONJUNCTION.split(candidate[0]):
            if any(pattern.search(part) for pattern in negative) or layer == "G4" and _NEGATED.search(part):
                continue
            if rule.search(part):
                return True
    return False


def substantiated_exclusion(layer, reason):
    _, explanations = _RULES[layer]
    return any(pattern.search(reason) for pattern in explanations) and not _positive(reason, layer)


def applicability_markers(documents, layer):
    markers = []
    for document in documents:
        for line, text in document.narrative:
            declared = _DECLARATION.match(text)
            if declared:
                statement = text[declared.end():].strip()
                applies = declared[1].upper() == layer and (
                    _APPLICABLE.fullmatch(statement) or _positive(statement, layer))
            else:
                applies = _positive(text, layer)
            if applies:
                markers.append(evidence(document, line))
    return markers
