"""Ground each optional stage interview in an exact project excerpt (AD-6/9, ADR-0031)."""

import re


# The adapter can recommend a choice. It cannot invent questions or access another source.
_DECISIONS = {
    "brief.md": (
        ("玩家|players?|fans", "哪类玩家应优先获得这段体验？", "先服务核心玩家", "优先降低新手门槛", "决定教程难度和初次上手节奏。"),
        ("循环|loop|retry|test", "失败后，什么反馈会让玩家愿意再试一次？", "指出上次失败的原因", "提示下一次可试的操作", "决定循环中失败与重试之间的信息。"),
        ("范围|scope|room", "第一版最小可玩范围保留什么？", "先验证一种完整玩法", "先比较两种变化", "决定原型需要覆盖哪些内容。"),
    ),
    "gdd.md": (
        ("循环|loop", "哪个动作标志一次核心循环结束？", "达成当前目标", "返回下一次选择", "决定何时结算和重置循环。"),
        ("机制|mechanic", "动作受限时，规则如何处理这次输入？", "拒绝并说明原因", "保留至可用时执行", "决定受限状态下的输入处理。"),
        ("体验|experience", "用什么行为验证目标体验？", "观察主动重试", "观察策略改变", "决定试玩时需要记录的行为。"),
    ),
    "narrative-design.md": (
        ("选择|choice", "哪个选择会改变后续情节？", "玩家主动承诺", "玩家放弃机会", "决定故事在哪个节点分支。"),
        ("结果|ending|结局", "后果在哪一刻揭示？", "立即展示变化", "在分支汇合时揭示", "决定玩家何时得知后果。"),
        ("反馈|feedback", "怎样让玩家认出自己的决定影响了结果？", "角色回应", "环境变化", "决定如何传达行动与后果之间的联系。"),
    ),
    "DESIGN.md": (
        ("信息|hierarchy", "当前画面最先要读到什么？", "当前目标", "可执行动作", "决定主信息在画面中的优先级。"),
        ("状态|state", "不可用状态怎样与可用状态区分？", "形状和图标", "文字和对比度", "决定玩家能否区分可用和不可用操作。"),
        ("反馈|feedback", "玩家如何确认状态刚刚变化？", "短暂高亮", "保留变化标记", "决定玩家能否察觉状态变化。"),
    ),
    "EXPERIENCE.md": (
        ("操作|action", "什么输入会触发这项操作？", "直接操作", "先选目标再确认", "决定触发动作所需的操作步骤。"),
        ("状态|state", "操作被阻止时如何解释原因？", "在目标旁解释", "在状态区解释", "决定受阻时解释出现的位置。"),
        ("反馈|feedback", "失败后怎样恢复操作？", "原地重试", "撤销并返回选择", "决定玩家从失败恢复的路径。"),
    ),
}


def _citation(source, text, pattern):
    lines = [match for match in re.finditer(r"[^\r\n]+", text) if match.group().strip()]
    for i, line in enumerate(lines):
        value = line.group().strip()
        if value.startswith("# ") or not (hit := re.search(pattern, line.group(), re.I)):
            continue
        if value.startswith("#"):
            if i + 1 == len(lines) or lines[i + 1].group().lstrip().startswith("#"):
                continue
            line, offset = lines[i + 1], 0
        else:
            offset = max(0, hit.end() - 160)
        start = line.start() + offset
        excerpt = line.group()[offset:offset + 240]
        return {"name": source["filename"], "source_id": source["id"], "source_revision": source["revision"],
                "document_id": source["id"], "sha256": source["sha256"], "line": text.count("\n", 0, start) + 1,
                "start": start, "end": start + len(excerpt), "excerpt": excerpt}


def questions(session, text, candidate, ancestry=()):
    source = session["source"]
    result = []
    ancestry = list(ancestry) or [source["version_id"]]
    subject = source["native_name"] + "/" + ancestry[-1]
    for number, (pattern, decision, first, second, impact) in enumerate(_DECISIONS[source["native_name"]], 1):
        ref = _citation(source, text, pattern)
        if not ref:
            continue
        prompt = f'针对「{ref["excerpt"]}」，{decision}'
        item = candidate("stage_end", f"stage_decision_{number}", subject, [ref], (prompt, impact, first, second))
        item["prerequisites"] = [prior["id"] for prior in result]
        result.append(item)
    if not result and (ref := _citation(source, text, r"\S")):
        prompt = f'「{ref["excerpt"]}」需要明确成可检验的设计约束，还是保留为背景？'
        result.append(candidate("stage_end", "stage_scope", subject, [ref],
                                (prompt, "决定这段文字是否影响后续设计核对。", "补充一个可观察的结果", "只作背景说明")))
    for item in result:
        item["stage_ancestry"] = ancestry
    return result
