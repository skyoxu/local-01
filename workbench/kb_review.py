"""ADR-0053. Read-only contrast over saved, verified lines, with no model dependency."""

import re


# Keep conditions and decimal literals intact. Never reconstruct a missing subject
# from a candidate. A short action is still accompanied by its full original line.
_ACTIONS = re.compile(
    r"[；;。\r\n]+|[.](?=\s|$)|(?:[，,]\s*)?(?:并且|并|然后|同时|接着|(?<!不)再)(?="
    r"显示|提示|获得|增加|减少|扣除|支付|消耗|翻|抽|弃|销毁|保留|恢复|触发|移动|播放|重置|清除|结算|丢弃|返回|发放)"
    r"|[，,]\s*(?=显示|提示|播放|触发|获得|扣除|消耗|抽取|翻牌|格挡|销毁|恢复)"
    r"|(?<!\s)\s+(?:and(?:\s+then)?|then)\s+(?=gain|draw|discard|move|destroy|lose|pay|show|add|remove|attack)",
    re.IGNORECASE,
)
_REFUSAL = re.compile(r"背包(?:已)?满时[，,]?(?:多余奖励)?不入包|满包拒收")
_DESTINATION = re.compile(r"销毁|丢弃|掉落|地面|寄存|保留|退回|邮件|邮箱|暂存|转化|返还")
_TIMING = re.compile(r"跨回合|清除|清零|重置|保留|消失|失效|回合(?:开始|结束)|下(?:一)?回合")
# Only literal effects can be reported as absent from the checked citations.
# No inference about semantic completeness or the rest of the document.
_EFFECT = re.compile(r"格挡跨回合保留|格挡在回合结束时清除|背包满时不入包|多余奖励不入包|销毁多余奖励")


_NEGATION = re.compile(
    r"(?:\b(?:cannot|not|never|can't|doesn't|don't|won't|without|no)|"
    r"不(?:可|得|能|允许|会|再)?|禁止|无法|严禁|不得|不能够)\s*$", re.I)
_CONDITION = re.compile(
    r"^(?:(?:if|when|unless|while|only if|only when|except when|until)\b.{1,200}?,|"
    r"(?:当|只有|除非|若|如果|仅在|每当|仅当)[^，,]{1,120}[，,])", re.I)
_SUFFIX = re.compile(r"^\s*(?:only (?:if|when)\b|unless\b|except (?:when|for)\b|仅限|除非)", re.I)


def _coverage(source, text, detail):
    """Identify *literal* uncited boundaries, never infer missing game logic."""
    excerpts = detail.splitlines() if detail else []
    if (not excerpts or any(not part or part not in source for part in excerpts)
            or "?" in source or "？" in source or source.count(text) != 1):
        return []
    start = source.index(text)
    covered = bytearray(len(source))
    unique = []
    for part in excerpts:
        pos = source.index(part)
        if pos == source.rfind(part):
            unique.append(part)
            covered[pos:pos+len(part)] = bytes([1]) * len(part)
    if not unique or all(covered[start:start+len(text)]):
        return []
    for excerpt in unique:
        if excerpt not in text:
            continue
        prefix, _, suffix = text.partition(excerpt)
        negative = _NEGATION.search(prefix)
        if negative and prefix[-1:].isascii() and not prefix[-1:].isspace():
            negative = None
        boundary = negative or _CONDITION.match(prefix)
        offset = 0
        if not boundary:
            boundary = _SUFFIX.match(suffix)
            offset = len(prefix) + len(excerpt)
        if boundary:
            marker = boundary[0].strip().rstrip("，,")
            position = start + offset + boundary.start() + boundary[0].index(marker)
            if not all(covered[position:position+len(marker)]):
                return [dict(kind="conflict" if negative else "omission", basis="source",
                             signal="negation" if negative else "scope", quote=text, excerpt=excerpt,
                             reason="原文的否定词未被同行引文覆盖，请核对动作含义。" if negative else
                                    "同行引文未覆盖原文中的条件，请核对适用范围。")]
    if _EFFECT.fullmatch(text):
        return [dict(kind="omission", basis="source", signal="effect", quote=text,
                     reason="本行已核实的引文未完整覆盖这段原文，请核对提取范围。")]
    return []


def actions(quote):
    parts, start = [], 0
    for match in _ACTIONS.finditer(quote):
        if match[0][0] in "，," and _CONDITION.fullmatch(quote[start:match.start()+1].strip()):
            continue
        parts.append(quote[start:match.start()].strip())
        start = match.end()
    parts.append(quote[start:].strip())
    return [part for part in parts if part]


# An adjacent clause may repeat the same object or elide it. Do not take
# timing or destination from a different effect elsewhere on the line.
_BLOCK_FOLLOW = re.compile(r"(?:在?回合(?:开始|结束)时?)?(?:不|不会)?(?:清除|清零|重置|消失|失效|保留(?:到下回合)?|跨回合保留)")
_REWARD_FOLLOW = re.compile(r"(?:改为|不|不会|直接)?(?:销毁|丢弃|寄存|保留|退回|暂存|返还|掉落(?:在地面)?|发送至邮箱)")


def _contrast(source, text, detail, result, following):
    origin = "source"
    question = ""
    difference = ""
    if result["status"] not in ("hit", "multiple", "zero_hit"):
        return dict(findings=[], origin="none", question="", suggestion="", difference="")
    findings = _coverage(source, text, detail)
    clause, *tail = re.split(r"[，,]\s*", text, maxsplit=1)
    next_clause = tail[0] if tail and not _REFUSAL.fullmatch(text) else following
    if _REFUSAL.fullmatch(text) or _REFUSAL.fullmatch(clause):
        if (_REWARD_FOLLOW.fullmatch(next_clause) or
                re.search(r"奖励|物品|溢出物", next_clause) and _DESTINATION.search(next_clause)):
            difference = "不入包只约束背包数量。另有去向描述时，按原稿分别核对。"
        else:
            difference = "拒绝入包不等于销毁。销毁会增加原句没有说明的去向规则。"
            question = "背包已满时，多余奖励的去向需要明确吗？"
    elif "格挡" in text:
        if (_TIMING.search(clause) and "格挡" in clause or _BLOCK_FOLLOW.fullmatch(next_clause)
                or "格挡" in next_clause and _TIMING.search(next_clause)):
            difference = "原句已涉及格挡时效，保留原稿中的时点和例外。"
        else:
            difference = "抵消效果不能确定格挡时效。"
            question = "格挡何时失效，是否跨回合保留？"
    elif result["status"] == "zero_hit":
        difference = "未找到参考，可保留原有表述。"
    elif any(c["comparison"] == "different_effect" for c in result["candidates"]):
        origin = "candidate"
        difference = "候选可能改变行为结果，请逐项回看原句。"
        question = "候选与原稿的效果差异是否符合你的设计？"
    else:
        difference = "匹配顺序不代表效果相同，核对适用范围、结果和例外。"
    # Only a local question may be offered to the draft editor. Never interpolate
    # a reader's body, summary or proposed instructions in the editable text.
    suggestion = "（待确认：" + question + "）" if question else ""
    return dict(findings=findings, origin=origin if question else "none",
                question=question, suggestion=suggestion, difference=difference)


def review_many(pairs, lookup):
    """Review one batch of (original line, cited excerpts on that line) pairs."""
    queries = []
    rows = []
    for row, (source, detail) in enumerate(pairs):
        texts = actions(source)
        if not texts or len(texts) + len(queries) > 32 or any(len(t) > 1024 for t in texts):
            return dict(status="invalid_request")
        for n, text in enumerate(texts):
            queries.append(dict(command="query", id=f"part-{len(queries)}", text=text, kind="all", limit=5))
            rows.append((row, source, detail, texts[n+1] if n+1 < len(texts) else ""))
    if not queries:
        return dict(status="invalid_request")
    batch = lookup(dict(command="batch", id="review", items=queries))
    if batch["status"] != "batch":
        return batch
    if batch["id"] != "review" or [i["id"] for i in batch["items"]] != [q["id"] for q in queries]:
        return dict(status="invalid_result")
    items = []
    for (row, source, detail, following), query, result in zip(rows, queries, batch["items"], strict=True):
        contrast = _contrast(source, query["text"], detail, result, following)
        items.append(dict(result, row=row, text=query["text"], **contrast))
    return dict(batch, items=items)


def review(quote, lookup, detail=""):
    return review_many([(quote, detail)], lookup)
