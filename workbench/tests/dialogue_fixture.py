"""Synthetic structured replies for the guided interview contract (ADR-0048)."""

import json


def response(work, *, answers=None, recommended=1, finish=False, question=None):
    assert work.interview["dialogue"]
    if finish:
        payload = dict(action="finish", reason="已明确本次原型的适用范围。", question="", citation=0,
                       answers=[], recommended=0)
    else:
        n = work.interview["round"]
        payload = dict(action="ask", question=question or ["哪类玩家优先？", "失败后提示什么？", "范围如何限定？"][n-1],
                       reason="影响教程的操作顺序。", citation=1, answers=answers or ["先提示操作", "先让玩家尝试"],
                       recommended=recommended)
    return {"text": json.dumps(payload)}
