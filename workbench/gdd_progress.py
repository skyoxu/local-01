"""Keep native GDD working-mode and facilitation states ordered (AD-3, AD-4)."""

import re

from .paths import ProjectError


DISCOVERY = "discovery"
FINALIZE = "finalize"
WORKING_MODES = ("Express", "Facilitative")
FACILITATION = ("pillars", "core-loop", "mechanics", "genre")
_MODE_CHOICE = re.compile(r"\A(express|facilitative)(?:\Z|[\s:—–-])", re.IGNORECASE)


def _mode_choice(answer):
    match = _MODE_CHOICE.match(answer)
    return match.group(1).lower() if match is not None else None


def select_mode(saved, answer):
    if saved["step"] != DISCOVERY:
        return saved
    choices = saved["choices"]
    if answer in choices and {_mode_choice(choice) for choice in choices} == {"express", "facilitative"}:
        selected = _mode_choice(answer)
        current = saved.get("working_mode")
        if current is not None:
            if current != selected:
                raise ProjectError("gds_choice_mismatch", "The existing GDD working mode cannot be changed on retry.")
            return saved
        return {**saved, "working_mode": selected, "reviewed_steps": []}
    return saved


def reviewed(saved):
    value = saved.get("reviewed_steps")
    if isinstance(value, list) and value == list(FACILITATION[:len(value)]):
        return tuple(value)
    return ()


def questions(saved):
    if saved.get("working_mode") != "facilitative":
        return (DISCOVERY,)
    done = reviewed(saved)
    index = min(len(done), len(FACILITATION) - 1)
    current, *next_section = FACILITATION[index:index + 2]
    if saved["step"] == current and saved["question"] and next_section:
        return current, next_section[0]
    return (current,)


def completion(saved):
    from .question_groups import NEXT
    if saved.get("pending_reply") == NEXT:
        return None
    if saved.get("working_mode") == "express":
        return FINALIZE
    if (saved.get("working_mode") == "facilitative" and saved["step"] == FACILITATION[-1]
            and saved["question"] and reviewed(saved) == FACILITATION[:-1]):
        return FINALIZE
    return None


def metadata(saved, next_step):
    mode = saved.get("working_mode")
    if mode not in ("express", "facilitative"):
        return {}
    done = reviewed(saved) if mode == "facilitative" else ()
    if mode == "facilitative" and len(done) < len(FACILITATION):
        current = FACILITATION[len(done)]
        if saved["step"] == current and saved["question"] and next_step != current:
            done += (current,)
    from .question_groups import NEXT, drafting
    deferred = list(saved.get("deferred_groups", []))
    if drafting("interactive", saved):
        done = reviewed(saved)
        deferred.extend(key for key in FACILITATION if key not in reviewed(saved))
    elif saved.get("pending_reply") == NEXT and saved["step"] in FACILITATION:
        deferred.append(saved["step"])
    return {"working_mode": mode, "reviewed_steps": list(done),
            **({"deferred_groups": list(dict.fromkeys(deferred))} if deferred else {})}


def design_replies(saved):
    from .question_groups import NEXT, drafting
    replies = list(saved.get("design_replies", ()))
    if saved.get("pending_reply") == NEXT or drafting("interactive", saved):
        return replies
    if (saved.get("working_mode") == "facilitative" and saved["step"] in FACILITATION
            and "pending_reply" in saved and all(item["checkpoint_id"] != saved["id"] for item in replies)):
        replies.append({"checkpoint_id": saved["id"], "step": saved["step"], "text": saved["pending_reply"]})
    return replies


# ADR-0044. Adapt SPINE section 2 to the selected prototype, including early drafting.
PILLAR_GUIDANCE = (
    "When drafting or revising a GDD, carry over the selected brief's design pillars, respecting creator "
    "corrections. Use one Markdown section headed '## 设计支柱' or '## Game Pillars'. Each top-level bullet "
    "has a short bold title and one clear, concise principle guiding a concrete tradeoff in player experience "
    "or game structure. In indented details include the choice, supporting and conflicting examples and an "
    "observable playtest question. Aim for three when appropriate, never pad the set. Cover the core intent, "
    "distinguish intentional tensions from contradictions and keep each principle focused. Reference these "
    "titles where mechanics support or strain them. Do not force links, generate technical IDs or present "
    "guesses as decisions. Keep unconfirmed candidates in a separate open questions section. "
)


def instructions(saved):
    mode = saved.get("working_mode")
    if mode is None:
        return (
            "Ask the GDD working-mode question at discovery. Give exactly two choices, Express and Facilitative. "
            "Describe them in the question and wait for selection. "
        )
    if mode == "express":
        return (
            "Express has been explicitly selected and saved. Draft and finalize in this turn if inputs suffice. "
            "Do not ask the working-mode question again. "
        )
    section, *next_section = questions(saved)
    if next_section:
        return (
            f"Facilitative is saved. Read the creator's answer to {section} and ask the next focused "
            f"question at {next_section[0]}. Keep missing information open and move on. "
        )
    if completion(saved) is not None:
        return "Apply the saved genre discussion. Finalize only if its answer is sufficient. "
    return f"Facilitative is saved. Ask one focused design question at {section}; do not skip forward. "


def validate(run, state, step, choices):
    if run.mode != "interactive":
        return {}
    if state == "blocked" and step != run.steps[0]:
        raise ValueError("A GDD blocker must stay at the current step.")
    if (state == "awaiting_answer" and run.saved_checkpoint.get("working_mode") is None
            and tuple(choices) != WORKING_MODES):
        raise ValueError("The GDD working mode must be selected before facilitation.")
    return metadata(run.saved_checkpoint, step)
