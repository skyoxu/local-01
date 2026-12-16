"""Model-authored, non-executable alternatives for the displayed question (ADR-0043)."""

import re


def schema(steps):
    return {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["step", "answers", "recommended"],
        "properties": {"step": {"type": "string", "enum": list(steps)},
                       "answers": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 6},
                       "recommended": {"type": "integer", "minimum": 1, "maximum": 6}}}}


INSTRUCTIONS = (
    "For each open creative question provide answer_options for its step. Write 2 to 6 distinct short "
    "answers in the creator's language, in first person, each directly answering THIS question using the actual "
    "project material. Prefer a concrete, minimal prototype choice. Each is editable, at most 90 characters. "
    "Set recommended to the ONE best answer's 1-based index after weighing the tradeoffs. Vary its position. "
    "Never put labels or actions like Next, Defer, Confirm, Draft, or Submit in the answers. Keep the "
    "question separate. For a fixed command menu, final review or completion use answer_options=[]. "
)


def valid(answers, recommended):
    if not isinstance(answers, list) or not 2 <= len(answers) <= 6 or type(recommended) is not int:
        return None
    if not 1 <= recommended <= len(answers) or any(not isinstance(a, str) for a in answers):
        return None
    cleaned = [a.strip() for a in answers]
    if any(not 1 <= len(a) <= 160 or re.search(r"[\x00-\x1f]", a) for a in cleaned):
        return None
    if len({"".join(a.split()).casefold() for a in cleaned}) != len(cleaned):
        return None
    return dict(answers=cleaned, recommended=recommended)


def attach(point, output):
    if point.pop("local_refinement", False) or point.get("choices") or point.get("review_preview") or not point.get("question"):
        return point
    groups = output.get("answer_options")
    if isinstance(groups, list):
        match = [g for g in groups if isinstance(g, dict) and g.get("step") == point["step"]]
        if len(match) == 1 and (options := valid(match[0].get("answers"), match[0].get("recommended"))):
            point["answer_options"] = options
    return point
