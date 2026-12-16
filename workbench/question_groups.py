"""Optional drafting questions and explicit stage transitions (ADR-0042)."""

from . import answer_options, brief_progress as brief, gdd_progress as gdd, ux_progress as ux

NEXT = "暂存这组问题，换下一组。"
DRAFT = {"guided": "生成简报预览", "interactive": "生成 GDD 初稿", ux.MODE: "生成视觉与交互稿"}
GROUPS = {"guided": brief.FIELDS, "interactive": gdd.FACILITATION, ux.MODE: ux.STEPS}
ASK = {
    "players": "先换个角度。什么样的玩家最可能愿意再玩一局？",
    "loop": "一局中，玩家会重复做哪个选择？这个选择会改变什么？",
    "scope": "如果这次原型只能验证一件事，你想保留什么？",
    "pillars": "哪种体验最值得保留？可以用一个具体的游戏瞬间说明。",
    "core-loop": "从玩家第一次操作到下一次决策，中间会发生什么？",
    "mechanics": "用哪条最简单的规则，就能让这次选择产生后果？",
    "genre": "玩家会把它当成哪类游戏？也可以只描述一局的节奏。",
    **ux.LABELS,
}
READY = "可以起草："
DEFER = "暂存本组："


def command(mode):
    return DRAFT[mode] + "。未确定的设计标为待定，不代替我确认。"


def drafting(mode, saved):
    return (mode in DRAFT and saved.get("step") in GROUPS[mode] and bool(saved.get("question"))
            and saved.get("pending_reply", "").split("\n", 1)[0] == command(mode))


def remaining(mode, saved):
    if mode == "guided":
        return [key for key in brief.FIELDS if not saved.get("brief", {}).get(key, "").strip()]
    if mode == ux.MODE:
        return [key for key in ux.STEPS if not saved.get("ux_answers", {}).get(key)]
    return [key for key in gdd.FACILITATION if key not in gdd.reviewed(saved) or key in saved.get("deferred_groups", [])]


def plan(mode, saved):
    if mode not in GROUPS or saved.get("step") not in GROUPS[mode] or not saved.get("question"):
        return None
    left = remaining(mode, saved)
    current = saved["step"]
    count = sum(key not in saved.get("asked_groups", []) or key == current for key in left)
    return dict(remaining=max(1, count - saved.get("discussed_count", 0)), sufficient=bool(saved.get("ready_to_draft")),
                label=DRAFT[mode], draft=command(mode), rotate=NEXT)


def guidance(mode, saved):
    if mode not in GROUPS or mode == "interactive" and not saved.get("working_mode"):
        return ""
    if drafting(mode, saved):
        if mode == "guided":
            return ("Explicit preview request. Return awaiting_answer at brief-review with the concept and full "
                    "preview now. For open fields use clearly labeled provisional assumptions, never claimed decisions. ")
        return ("The creator explicitly requests the draft NOW. Return completed with all requested artifacts. "
                "For missing decisions label assumptions and open issues, never claim the creator answered. ")
    return (answer_options.INSTRUCTIONS +
            f"Also supply options by step for any other open groups from {GROUPS[mode]} so deferred questions can "
            "rotate without another model call. For each use this step's actual design focus. "
            "If discussion_context contains an updated question, interpret the new answer against it, not the old "
            "wording. This is tentative context only, never authorization. Questions are optional. If a detail is missing, keep it open, ask the next distinct group, and do not "
            "block drafting. Never invent creator decisions. Keep choices empty. "
            "Where the material suffices to draft, prefix the "
            "question with 可以起草： and offer optional refinement. Use the latest discussion only as tentative data. "
            "For each free-text answer that leaves the current decision unresolved, including uncertainty or "
            "requests to skip, keep the answer tentative. Return awaiting_answer at the next allowed open group "
            "and prefix its question with 暂存本组：. If only one group remains, offer a different angle there. "
            "Do not set an unanswered brief field. An explicit selection among offered answers is a decision, "
            "not a request to defer. Never apply this to a review, adoption, or explicit draft command. ")


def rotate(mode, saved, result, reply, task):
    """Keep actual answers intact when a model asks for the same unresolved field again."""
    if not plan(mode, result):
        return result
    if saved.get("discussed_count"):
        result["discussed_count"] = saved["discussed_count"]
    shown = list(saved.get("asked_groups", []))
    if saved.get("step") in GROUPS[mode] and saved.get("question") and saved["step"] not in shown:
        shown.append(saved["step"])
    if shown:
        result["asked_groups"] = shown
    # ADR-0043. A tentative remark is not a decision, even when the model already moved on.
    prior = saved.get("step")
    tentative = result["question"].startswith(DEFER)
    if tentative:
        result["question"] = result["question"][len(DEFER):].strip() or ASK[result["step"]]
    context = saved.get("discussion_context", {})
    offered = saved.get("answer_options", {}).get("answers", [])
    if context.get("kind") in ("next", "update"):
        offered = [item.strip().removeprefix("【建议】").strip() for item in context["text"].split("｜")[1:]]
    if (saved.get("question") and prior in GROUPS[mode] and reply.strip().casefold() not in brief.ADVANCE
            and (tentative or result["step"] == prior and not result["question"].startswith(READY))
            and reply.strip() not in offered):
        result["deferred_from"] = saved["id"]
        if mode == "guided":
            result["brief"][prior] = saved.get("brief", {}).get(prior, "")
        elif mode == ux.MODE and result["step"] != prior:
            result["ux_answers"][prior] = None
        elif mode == "interactive":
            result["deferred_groups"] = list(dict.fromkeys([*saved.get("deferred_groups", []), prior]))
    if result["question"].startswith(READY):
        result["ready_to_draft"] = True
        result["question"] = result["question"][len(READY):].strip() or ASK[result["step"]]
    step = result["step"]
    if not saved.get("question") or reply.strip().casefold() in brief.ADVANCE:
        return result
    left = remaining(mode, result)
    order = GROUPS[mode]
    unseen = [key for key in left if key not in shown]
    if step != saved["step"] and not (mode == "guided" and step in shown and unseen):
        return result
    if mode == "guided":
        following = order[order.index(step)+1:] + order[:order.index(step)]
        other = next((key for key in following if key in (unseen or left)), None)
    else:
        other = order[order.index(step)+1] if step != order[-1] else None
    if other:
        from .gds_workflow import checkpoint
        result.update(checkpoint(task["task_id"], task["operation_id"], other, ASK[other]))
        if mode == ux.MODE:
            result["ux_answers"] = {**saved.get("ux_answers", {}), step: None}
        if mode == "interactive":
            result.update(gdd.metadata(saved, other))
            result["deferred_groups"] = list(dict.fromkeys([*result.get("deferred_groups", saved.get("deferred_groups", [])), step]))
    elif len(left) <= 1 or step == order[-1]:
        angles = ("首轮问题已看完。最想先验证哪一点？",
                  "可以保留待定项。还想补充哪种例外情况？",
                  "如果只保留一个体验，哪项更重要？")
        index = saved.get("refinement_index", 0) % len(angles)
        result["refinement_index"] = index + 1
        if result["question"] == saved["question"] or reply == NEXT:
            result["question"] = angles[index]
            result["local_refinement"] = True
    elif result["question"] == saved["question"]:
        result["question"] = ASK[step] if saved["question"] != ASK[step] else "可以先保留这项取舍。还有哪些内容想加入初稿？"
    return result
