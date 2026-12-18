"""Keep the native GDS staged skills on the currently approved step (AD-3, AD-4)."""

from pathlib import PurePosixPath
import re

from .gds_research import FINISH_RESEARCH, MAX_RESEARCH_SECTION_BYTES, RESEARCH_ID


_WORKFLOWS = {
    "gds-brainstorm-game": ("init", "context", "ideation", "complete"),
    "gds-create-narrative": ("init", "foundation", "story", "characters", "world", "dialogue",
                             "environmental", "delivery", "integration", "production", "complete"),
    RESEARCH_ID: ("init", "domain-analysis", "competitive-landscape", "regulatory-focus", "technical-trends",
                  "research-synthesis"),
}
_NARRATIVE = "gds-create-narrative"
_CONTINUATION = "steps/step-01b-continue.md"
_IDEATION = "steps/step-03-ideation.md"
_CONTINUE = {"c", "continue", "y", "yes"}
_DECLINE = {"n", "no", "stop", "cancel"}
_KEEP_EXPLORING = {"k", "keep exploring current technique"}
_BRAINSTORM = "gds-brainstorm-game"
_NARRATIVE_REVIEW = ("Story Foundation", "Story Beats", "Characters", "World Building", "Dialogue",
                     "Environmental Storytelling", "Narrative Delivery", "Gameplay Integration",
                     "Production Planning", "Full Document")
_REVIEW_SECTIONS = {
    _BRAINSTORM: {"most promising concepts", "all ideas generated", "session insights"},
    _NARRATIVE: {name.casefold() for name in _NARRATIVE_REVIEW},
}
_ABRIDGED = "[Abridged preview]"
_FINISH = {"exit workflow", "exit", "finish", "完成", "退出工作流"}
_FINAL_HANDOFFS = ("start game brief", "another brainstorm", "architecture workflow")
_NARRATIVE_HANDOFFS = ("technical architecture", "create-architecture", "create script", "review with team")
_UNAVAILABLE = ("advanced elicitation", "advanced-elicitation", "party mode", "party-mode", "workflow-init", "create-gdd")
_STAGE_FRONTMATTER = re.compile(
    r"^stepsCompleted:[ \t]*(?:\[[0-9, \t]*\][ \t]*\n|\n(?:[ \t]*-[ \t]+\d+[ \t]*\n)+)"
    r"|^status:[ \t]*(['\"]?)(?:in-progress|complete)\1[ \t]*\n", re.MULTILINE,
)


def native_steps(workflow_id):
    folder = "domain-steps" if workflow_id == RESEARCH_ID else "steps"
    return tuple(f"{folder}/step-{idx:02d}-{label}.md" for idx, label in enumerate(_WORKFLOWS.get(workflow_id, ()), 1))


def _approved(workflow_id, saved):
    steps = native_steps(workflow_id)
    approved = saved.get("approved_sections", [])
    if [section["step"] for section in approved] != list(steps[:len(approved)]):
        raise ValueError("Saved GDS stages are not a prefix of the pinned sequence.")
    return approved


def current_step(workflow_id, saved):
    steps = native_steps(workflow_id)
    return steps[len(_approved(workflow_id, saved))]


def overview(workflow_id, saved):
    approved = _approved(workflow_id, saved)
    return {"stepsCompleted": list(range(1, len(approved) + 1)),
            "current_step": current_step(workflow_id, saved), "completed_sections": approved}


def instructions_paths(workflow_id, saved, files, resources, continuing):
    current = current_step(workflow_id, saved)
    text = files[current].decode("utf-8")
    paths = [current, *(name for name in resources if PurePosixPath(name).name in text)]
    if workflow_id == _NARRATIVE and continuing and _approved(workflow_id, saved):
        paths.insert(0, _CONTINUATION)
    return paths


def completion_step(workflow_id, saved):
    current = current_step(workflow_id, saved)
    return current if current == native_steps(workflow_id)[-1] else None


def narrative_review_menu(workflow_id, saved, choices):
    if workflow_id != _NARRATIVE or saved["step"] != completion_step(workflow_id, saved):
        return None
    allowed = _REVIEW_SECTIONS[_NARRATIVE]
    actions = {choice.casefold().strip() for choice in choices}
    if len(actions) == len(choices) and actions & allowed and actions <= allowed | _FINISH:
        return [*_NARRATIVE_REVIEW, "Exit workflow"]
    return None


def checkpoint_answer(saved, reply):
    action = reply.strip().casefold()
    choices = saved["choices"]
    if reply in choices:
        return reply
    for choice in choices:
        if choice.strip().casefold() == action:
            return choice
    if action in {"c", "continue"}:
        return next((choice for choice in choices
                     if choice.strip().casefold() in {"c", "continue", "continue to organization"}), reply)
    return reply


def full_review_requested(workflow_id, saved, reply):
    if saved["step"] != completion_step(workflow_id, saved):
        return False
    reply = checkpoint_answer(saved, reply)
    action = reply.casefold().strip()
    if action == "all" and workflow_id == _BRAINSTORM:
        return any(choice.casefold().strip() in {"all", "full document"} for choice in saved["choices"])
    return action == "full document" and reply in saved["choices"]


def review_requested(workflow_id, saved, reply):
    if full_review_requested(workflow_id, saved, reply):
        return True
    reply = checkpoint_answer(saved, reply)
    if saved["step"] != completion_step(workflow_id, saved) or reply not in saved["choices"]:
        return False
    action = reply.casefold().strip()
    return action in _REVIEW_SECTIONS.get(workflow_id, ()) or action == "review" or action.startswith("review ")


def can_complete(workflow_id, saved, reply):
    answer = checkpoint_answer(saved, reply)
    if workflow_id == RESEARCH_ID and (answer.strip().casefold() not in FINISH_RESEARCH or "reviewed_document" not in saved):
        return False
    return (saved["step"] == completion_step(workflow_id, saved) and bool(saved["question"])
            and saved.get("final_answered") is True and saved.get("pending_reply") == reply
            and not review_requested(workflow_id, saved, reply))


def _continue_menu(workflow_id, step, choices):
    actions = {choice.casefold().strip() for choice in choices}
    proceeds, stays = _CONTINUE, _DECLINE
    if workflow_id == "gds-brainstorm-game" and step == _IDEATION:
        proceeds = proceeds | {"continue to organization"}
        stays = stays | _KEEP_EXPLORING
    return bool(actions & proceeds) and actions <= proceeds | stays


def checkpoint_metadata(workflow_id, saved, state, choices, draft, *, creator_input=""):
    final_step = completion_step(workflow_id, saved) is not None
    section_limit = MAX_RESEARCH_SECTION_BYTES if workflow_id == RESEARCH_ID else 8192
    limit = 32768 if final_step else section_limit
    if not isinstance(draft, str) or len(draft.encode("utf-8")) > limit or "\x00" in draft:
        raise ValueError("Invalid GDS draft checkpoint.")
    approved = _approved(workflow_id, saved)
    progress = {"approved_sections": approved}
    if workflow_id == RESEARCH_ID and "confirmed_topic" in saved:
        progress["confirmed_topic"] = saved["confirmed_topic"]
    if "reviewed_document" in saved and not saved.get("revision_feedback"):
        progress["reviewed_document"] = saved["reviewed_document"]
    commands = [choice.casefold().strip() for choice in choices]
    unavailable = _UNAVAILABLE + _FINAL_HANDOFFS if final_step else _UNAVAILABLE
    if workflow_id == _NARRATIVE and final_step:
        unavailable += _NARRATIVE_HANDOFFS
    if any(command in ("a", "p") or any(excluded in command for excluded in unavailable) for command in commands):
        raise ValueError("The native step offered a workflow outside this task's capability.")
    if workflow_id == RESEARCH_ID and state == "awaiting_answer":
        if not approved and not choices and draft == "":
            return progress
        options = FINISH_RESEARCH if final_step else {"c", "continue"}
        if not commands or not set(commands) <= options or not draft.strip():
            raise ValueError("Research requires a stage draft and its pinned confirmation menu.")
        if final_step:
            return {**progress, "review_preview": draft, "reviewed_document": draft}
    if final_step and state == "awaiting_answer":
        opening_narrative_review = (narrative_review_menu(workflow_id, saved, choices) is not None
                                    and creator_input.casefold().strip() not in _REVIEW_SECTIONS[_NARRATIVE])
        if review_requested(workflow_id, saved, creator_input) and not draft.strip() and not opening_narrative_review:
            raise ValueError("The requested final review must include a preview.")
        if draft.strip():
            if _FINISH.isdisjoint(commands):
                raise ValueError("The final review must offer an exit or finish choice.")
            if full_review_requested(workflow_id, saved, creator_input) and draft.splitlines()[0].strip() != _ABRIDGED:
                progress["reviewed_document"] = draft
            return {**progress, "review_preview": draft}
    ready = (state == "awaiting_answer" and not final_step
             and _continue_menu(workflow_id, current_step(workflow_id, saved), choices))
    if ready != bool(draft.strip()):
        raise ValueError("Only a Continue menu may present an approved-step draft for the creator.")
    return {**progress, **({"ready_draft": draft} if ready else {})}


def _review_identity(markdown):
    text = markdown.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return text
    frontmatter, fence, body = text[4:].partition("\n---\n")
    if not fence:
        return text
    remaining = _STAGE_FRONTMATTER.sub("", frontmatter + "\n")
    if remaining.strip():
        return f"---\n{remaining}---\n" + body
    return body.removeprefix("\n")


def verify_reviewed_document(saved, markdown):
    reviewed = saved.get("reviewed_document")
    if reviewed is not None and _review_identity(reviewed) != _review_identity(markdown):
        raise ValueError("The final candidate has changed since the full-document preview.")


def approved_transition(workflow_id, saved, reply):
    steps = native_steps(workflow_id)
    if not steps or reply not in saved["choices"] or not saved.get("ready_draft"):
        return None
    current = current_step(workflow_id, saved)
    if (saved["step"] != current or current == steps[-1]
            or not _continue_menu(workflow_id, current, saved["choices"])
            or reply.casefold().strip() in _DECLINE | _KEEP_EXPLORING):
        return None
    approved = [*_approved(workflow_id, saved), {"step": current, "markdown": saved["ready_draft"]}]
    progress = {"approved_sections": approved, "pending_reply": reply}
    if workflow_id == RESEARCH_ID:
        progress["research_urls"] = saved.get("research_urls", [])
        if saved.get("next_search_focus"):
            progress["search_focus"] = saved["next_search_focus"]
        if current == steps[0]:
            progress["confirmed_topic"] = saved["topic_proposal"]
        elif "confirmed_topic" in saved:
            progress["confirmed_topic"] = saved["confirmed_topic"]
    return steps[len(approved)], progress


def prompt_instructions(workflow_id):
    instructions = (
        "Execute only the current official step. Do not claim work from future steps. "
        "If the pinned 01b continuation reference is present, use the service's committed stepsCompleted "
        "and approved sections to rehydrate the same narrative. Do not reopen, repeat, or skip an approved step. "
        "Relay actual questions and choices to the creator. Leave out options that invoke a different skill, "
        "including A for Advanced Elicitation and P for Party Mode. To finish a non-final step, perform the "
        "current step's work and return an awaiting_answer checkpoint with a permitted Continue, C, Yes, or Y "
        "approval, an optional No or Stop choice, and a substantive stage_output draft of the current section. "
        "Brainstorm ideation can use its Continue to Organization and Keep exploring current technique choices. The creator's "
        "approval is recorded by the service before the next file is loaded. If draft_under_revision is supplied, "
        "use the creator's reply as feedback, revise only that draft, and ask for fresh confirmation at the same step. "
        "Only the actual final step may produce "
        "a final artifact, after the creator answers an actual question from that step. "
        "When a creator requests a final review (for example Full Document or the brainstorm alias all), return awaiting_answer "
        "with the actual review content in stage_output and include Exit workflow or Finish in choices. Show the "
        "full document when requested and it fits within 32768 UTF-8 bytes. Start a shortened full-document review "
        "with the literal line [Abridged preview] if it exceeds that limit. Keep the last full preview's wording and "
        "formatting when finishing. If the creator requests changes, offer a fresh Full Document review before exit. "
        "Omit handoff options into other workflows or new sessions. For other questions and terminal "
        "states return stage_output as an empty string. "
    )
    if workflow_id == _NARRATIVE:
        instructions += ("When opening the final narrative section review, show the official section menu "
                         f"{_NARRATIVE_REVIEW!r} with Exit workflow and empty stage_output. "
                         "When the creator selects a section or Full Document, show the requested text before offering exit. ")
    return instructions
