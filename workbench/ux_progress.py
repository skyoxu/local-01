"""Guide the native UX workflow through four decisions (AD-6, AD-8, AD-9, ADR-0031)."""

from hashlib import sha256
import json

from .brief_progress import ADVANCE


MODE = "guided-ux"
STEPS = ("actions", "hierarchy", "states", "feedback")
FALLBACK = {
    "actions": "核心操作：玩家先做什么？例如，推不动箱子时，玩家怎么知道原因？",
    "hierarchy": "信息层级：哪些信息必须先看见，哪些可以稍后显示？",
    "states": "状态：操作前、进行中、成功和失败时，界面各有什么变化？",
    "feedback": "反馈：操作生效或受阻时，怎样说明结果和下一步？",
}
LABELS = {key: value.split("：")[0] + " ·" for key, value in FALLBACK.items()}


def pending(saved):
    value = saved.get("pending_reply", "").strip()
    return bool(saved["question"] and value and value.casefold() not in ADVANCE)


def steps(saved):
    index = STEPS.index(saved["step"])
    return STEPS[index:index + (2 if pending(saved) else 1)]


def can_finish(saved):
    from .question_groups import NEXT
    return saved["step"] == STEPS[-1] and pending(saved) and saved["pending_reply"] != NEXT


def instructions(saved):
    phase = saved["step"]
    return (
        "Run only gds-ux. Use the selected GDD, not any files outside this request. "
        "Guide in the creator's language using a concrete interaction from this GDD. Explore a consequential "
        "edge case at this step or advance when the interaction is clear. Reuse prior answers. "
        "Return choices=[] always. Use awaiting_answer with an empty artifacts array and records array. "
        "On an unclear or deferred answer ask about the next open decision. Treat null entries as unresolved. "
        "After the final answer put decisions and explicitly identified gaps into DESIGN.md and EXPERIENCE.md together. "
        f"Current decision: {phase}. Allowed questions: {steps(saved)}. "
    )


def decisions(saved, next_step):
    answers = dict(saved.get("ux_answers", {}))
    step = saved["step"]
    if list(answers) != list(STEPS[:STEPS.index(step)]):
        raise ValueError("Invalid UX checkpoint sequence.")
    if next_step != step:
        if not pending(saved):
            raise ValueError("A decision must be answered first.")
        from .question_groups import NEXT, drafting
        answers[step] = None if saved["pending_reply"] == NEXT or drafting(MODE, saved) else saved["pending_reply"]
    return answers


def progress(saved, step, state, question, choices):
    if choices or (state == "blocked" and step != saved["step"]):
        raise ValueError("UX decisions require one open question at the saved step.")
    if state == "awaiting_answer":
        from .question_groups import READY, DEFER
        marker = next((m for m in (READY, DEFER) if question.startswith(m)), "")
        body = question.removeprefix(marker).strip().removeprefix(LABELS[step]).strip()
        question = marker + LABELS[step] + " " + body
    return question, {"ux_answers": decisions(saved, step)}


def history(saved, result=None):
    """ADR-0051. Keep the answer to each actual question, even before moving to a new group."""
    from .question_groups import NEXT, drafting
    groups = dict(saved.get("ux_history", {}))
    if (not pending(saved) or saved["pending_reply"].strip() == NEXT or drafting(MODE, saved)
            or (result is not None and result.get("deferred_from") == saved["id"])):
        return groups
    context = saved.get("discussion_context", {})
    question = saved["question"]
    if context.get("kind") in ("next", "update"):
        question = context["text"].split("｜", 1)[0]
    step = saved["step"]
    groups[step] = [*groups.get(step, ()), dict(question=question, answer=saved["pending_reply"])]
    return groups


def receipt(saved):
    answers = decisions(saved, None)
    from .question_groups import drafting
    if set(answers) != set(STEPS) and not drafting(MODE, saved):
        raise ValueError("Complete all four UX decisions before saving.")
    # Older checkpoints only retain one answer for an already completed group.
    groups = history(saved)
    result = {}
    for key in STEPS:
        value = answers.get(key)
        if groups.get(key):
            value = json.dumps(groups[key], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        result[key] = sha256(value.encode("utf-8")).hexdigest() if value else None
    return result
