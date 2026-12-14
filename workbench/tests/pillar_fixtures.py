"""Shared deterministic GDD and native pillar-review result fixtures."""

PILLAR = "玩家必须在做出承诺前预知代价。"
MECHANIC = "玩家先支付盐币并翻牌，翻牌后才揭示本次代价。"
PREMISE = "玩家在雾港做可衡量的冒险，并通过航线谜题发现秘密。"
CURIOSITY = "每次探索至少留下一个下一航程可用的线索。"
MECHANIC_SUPPORT = "每次完成航线后，玩家会收到一条下次可用的线索。"
GDD = "\r\n".join((
    "# 𠮷雾港", "团队也考虑了内容安排。", "## 设计前提", PREMISE, "## 设计支柱",
    "### 预知代价", PILLAR, "结算之前能看到盐币上限。", "### 好奇心", CURIOSITY,
    "## 翻牌机制", MECHANIC, "## 线索反馈机制", MECHANIC_SUPPORT, "",
))


def insufficient():
    from workbench.pillars import _ASPECTS

    return dict(design_test=None, **{name: dict(outcome="insufficient", reason="No pillar passages.", findings=[])
                                    for name in _ASPECTS})


def fixture_result(*, mechanic_quote=MECHANIC):
    def ref(kind, line, quote):
        return {"kind": kind, "line": line, "quote": quote}

    pillar = ref("pillar", 7, PILLAR)
    premise = ref("premise", 4, PREMISE)
    mechanic = ref("mechanic", 12, mechanic_quote)

    def outcome(status, references=(), candidate=None, direction=None):
        findings = [{"reason": "可核对的判断。", "candidate_wording": candidate, "direction": direction,
                     "references": references}] if references else []
        return {"outcome": status, "reason": "评审结论。", "findings": findings}

    return {
        "individual_validation": outcome("issue", [pillar]),
        "proposed_rewrite": outcome("proposed", [pillar], "玩家先看到盐币上限再承诺支付。"),
        "whole_set_coverage": outcome("gap", [premise]),
        "cross_pillar_conflicts": outcome("none_found"),
        "additional_pillar": outcome("proposed", [premise], "航线探索奖励可重复推理。"),
        "mechanic_fit": outcome("tension", [pillar, mechanic], direction="tension"),
        "design_test": {"finding_index": 0, "first_option": "翻牌前先公开上限", "second_option": "翻牌前先公开精确值",
                        "recommendation": "先公开上限", "observable_question": "翻牌前能否说出最高代价？",
                        "mechanic_reference": {"line": 12, "quote": mechanic_quote}, "observable_term": "翻牌"},
    }
