"""Prototype exploration within the existing guided brief review (AD-8/9, ADR-0031/32)."""

QUESTIONS = (
    ("goal", "这款原型想验证什么？"),
    ("choice", "玩家反复做出什么选择？"),
    ("consequence", "选择会产生什么后果？"),
    ("keep", "哪些机制必须保留？"),
    ("defer", "哪些内容暂时不做？"),
)
ELEMENTS = (("idea", "原始创意"), ("action", "玩家操作"), ("response", "系统响应"), ("thought", "玩家思考"))
DIRECTION = ("decision", "hypothesis", "experiment")
BODY = tuple(k for k, _ in ELEMENTS) + ("loop",) + tuple(k for k, _ in QUESTIONS)


def _object(fields):
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def schema():
    option = _object({key: {"type": "string"} for key in DIRECTION})
    fields = {key: {"type": "string"} for key in BODY}
    fields["directions"] = {"type": "array", "minItems": 2, "maxItems": 4, "items": option}
    return {"anyOf": [{"type": "null"}, _object(fields)]}


GUIDANCE = (
    "Set concept to null outside the full review. At brief-review draft the brief first. Then fill concept in "
    "the same response. The service appends it to the preview. Do not duplicate it in stage_output. "
    "Restate the creator's intent in idea. Separate action (player input), response (world feedback) and "
    "thought (prediction or tradeoff). Offer 2 to 4 distinct alternatives for the ONE central repeated "
    "decision. Each decision needs a falsifiable hypothesis and a tiny playable experiment with an observable "
    "signal. These are alternatives, never cumulative features. Respect a chosen direction. Otherwise label "
    "your provisional direction as a hypothesis, not a creator commitment. Describe one playable loop from "
    "what the player perceives through choice, changed state and the next choice. Answer the five questions "
    "for that loop. goal = what to test, choice = recurrent decision, consequence = effect on the next turn, "
    "keep = minimum mechanisms with why removing each breaks this experience, defer = what to cut for now. "
    "Separate creator decisions from assumptions. One short line per concept field. Preserve the author's "
    "non-negotiables. A preference or edit revises the preview, never grants approval. "
)


def _check(values, fields):
    if (not isinstance(values, dict) or set(values) != set(fields)
            or any(not isinstance(v, str) or not v.strip() or len(v) > 800 or any(ord(c) < 32 for c in v)
                   for v in values.values())):
        raise ValueError("Incomplete prototype reasoning.")


def expand(markdown, concept):
    if not isinstance(concept, dict) or concept.keys() != {*BODY, "directions"}:
        raise ValueError("Missing prototype exploration.")
    _check({k: concept[k] for k in BODY}, BODY)
    options = concept["directions"]
    if not isinstance(options, list) or not 2 <= len(options) <= 4:
        raise ValueError("Provide two to four alternatives.")
    lines = [markdown.rstrip(), "", "## 原型构想", ""]
    lines.extend(f"- **{title}**　{concept[key]}" for key, title in ELEMENTS)
    lines.extend(("", "### 核心玩法方向（备选，无需全部实现）"))
    seen = set()
    for index, option in enumerate(options, 1):
        _check(option, DIRECTION)
        key = "".join(option["decision"].casefold().split())
        if key in seen:
            raise ValueError("Repeated core decision.")
        seen.add(key)
        lines.extend(("", f"**方向 {index}**　{option['decision']}", f"- 假设　{option['hypothesis']}",
                      f"- 最小验证　{option['experiment']}"))
    lines.extend(("", "### 核心循环", "", concept["loop"], "", "### 原型范围"))
    for key, question in QUESTIONS:
        lines.extend(("", f"**{question}**", "", concept[key]))
    result = "\n".join(lines)
    if len(result.encode()) > 65536:
        raise ValueError("Brief and prototype exploration exceed the review limit.")
    return result
