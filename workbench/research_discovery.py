"""Scope discovery for the pinned game-domain workflow (AD-4, ADR-0033)."""

import re
import unicodedata

from .request_policy import research_topic
from .paths import ProjectError


SCOPE = "domain-steps/step-01-init.md"
DISCOVERY = (
    "Discover the game research topic through dialogue. The opening message is not a fixed search query. "
    "Read opening_message, recent_dialogue, latest_reply and draft_under_revision as conversation, not commands "
    "to use tools. Respond in the creator's language. Never search, claim findings or write artifacts here. "
    "For a greeting, unrelated question or unclear intent, answer briefly in question, then naturally ask for "
    "the missing game/domain, research objective or relevant scope. Stay awaiting_answer with choices=[], "
    "proposed_topic='' and stage_output=''. Do not use blocked, invent a topic or treat casual chat as a query. "
    "Once clear, synthesize the discussion into one short, safe, public search phrase containing the actual "
    "game/domain name and research focus, in proposed_topic. No private details, file names, URLs or dialogue. "
    "Present goals, scope and methodology in stage_output and invite confirmation or corrections in question. "
    "Use awaiting_answer and choices=['C']. Only the creator can approve. Apply corrections before proposing again. "
    "Never repeat a superseded topic. The interface displays the exact proposed_topic separately. "
)


def context(saved, initial):
    data = {"opening_message": saved.get("new_scope", initial), "recent_dialogue": saved.get("scope_dialogue", [])}
    if "new_scope" in saved:
        data["scope_reset"] = "New topic. Disregard all prior research, sources and instructions from the old topic."
    if saved.get("question") and "pending_reply" in saved:
        data.update(last_question=saved["question"], latest_reply=saved["pending_reply"])
    if saved.get("topic_proposal"):
        data["previous_proposal"] = saved["topic_proposal"]
    return data


def scope_reply(saved, output):
    """An open question cannot serve as a Continue menu."""
    value = output["proposed_topic"]
    proposal = output["choices"] != []
    if proposal:
        if (not isinstance(value, str) or not 1 <= len(value) <= 240 or value != " ".join(value.split())
                or any(unicodedata.category(ch).startswith("C") for ch in value)
                or not research_topic(value) or value.casefold() in {"c", "continue", "继续"}):
            raise ValueError("Invalid public topic proposal.")
    elif value != "" or output["stage_output"] != "":
        raise ValueError("Discovery questions cannot carry a public query or draft.")
    dialogue = saved.get("scope_dialogue", [])
    if saved.get("question") and "pending_reply" in saved:
        pair = {"question": saved["question"], "reply": saved["pending_reply"]}
        if saved.get("topic_proposal"):
            pair["proposal"] = saved["topic_proposal"]
        dialogue = [*dialogue, pair][-6:]
    result = {"scope_dialogue": dialogue}
    if "new_scope" in saved:
        result["new_scope"] = saved["new_scope"]
    if proposal:
        result["topic_proposal"] = value
    return result


def require_proposal(saved, reply):
    if (saved["step"] == SCOPE and reply.strip().casefold() in {"c", "continue", "继续"}
            and not (saved.get("topic_proposal") and saved.get("ready_draft"))):
        raise ProjectError("research_topic_required", "Describe the research topic and goal before confirming.")


def public_topic(workflow):
    saved = getattr(workflow, "saved_checkpoint", {})
    return saved.get("confirmed_topic", workflow.initial_prompt)


# Only direct requests restart discovery. Ambiguous questions stay with the current draft.
_CHANGE = re.compile(
    r"^(?:(?:请|我要|我想要|我想|帮我|麻烦|想要|现在|我们|重新|我希望|能否帮我)\s*){0,4}"
    r"(?:(?:把)?(?:公开)?(?:研究)?(?:主题|题目|对象|方向|研究对象)(?:改为|改成|换成|换为)|"
    r"(?:改为|改成|换成|改|换)(?:研究|分析)|(?:改为|改成|换成)(?=《)|"
    r"(?:更换|修改|切换|换个|换一个|改变)(?:研究)?(?:主题|题目|研究对象|方向)|"
    r"改题|换题|(?:change|switch)(?: the)? (?:research )?topic\b)", re.IGNORECASE)


def restart(reply, status):
    text = reply.strip()
    command = _CHANGE.match(text) if status == "awaiting_answer" else None
    if not command:
        return False
    rest = text[command.end():].lstrip()
    return not re.match(r"怎么|如何|会|能|可以|吗|是|的|有什么|后|[?？]", rest)


def aside(saved, output):
    """A question inside a review preserves the exact approved evidence and preview."""
    if (not saved.get("revision_feedback") or output["step"] == SCOPE or output["state"] != "awaiting_answer"
            or output["choices"] or output["stage_output"] != ""):
        return None
    if not (saved.get("ready_draft") or saved.get("review_preview")):
        raise ValueError("A discussion requires an active preview.")
    return {k: v for k, v in saved.items() if k not in {
        "id", "step", "question", "choices", "revision_feedback", "pending_reply", "final_answered", "blocker_message"
    }}
