"""Record an explicit selection against the question as answered (ADR-0048)."""

import re


# Match a complete reference, never a keyword inside a refusal, qualification or question.
_RECOMMENDED = re.compile(
    r"(?:我(?:就)?|就)?(?:同意|采纳|接受|按|按照|采用|用|选(?:择)?|照)"
    r"(?:你|您|模型|系统)?的?(?:建议|推荐)(?:的)?(?:方案|选项|做法|答案)?(?:来|做|执行|走)?"
)
_NUMBERED = re.compile(
    r"(?:我)?(?:就)?(?:选(?:择)?|采用|用|按)?(?:第([一二三四五六1-6])(?:个|项|条|种|个选项|个方案)?"
    r"|(?:选项|方案)([一二三四五六1-6]))")


def _select(q, answer):
    options = q.get("answer_options") or {}
    choices = options.get("answers", [])
    text = answer.strip()
    if text in choices:
        return choices.index(text) + 1, "literal"
    ref = re.sub(r"[ \t]+", "", text.rstrip("。.!！")).casefold()
    if _RECOMMENDED.fullmatch(ref) or text.rstrip("。.!！").casefold() == "use the recommendation":
        index = options.get("recommended")
        if type(index) is int and 1 <= index <= len(choices) and choices[index-1] == q.get("suggested_answer"):
            return index, "recommendation"
    if match := _NUMBERED.fullmatch(ref):
        digit = match[1] or match[2]
        index = int(digit) if digit.isdigit() else "一二三四五六".index(digit) + 1
        if index <= len(choices):
            return index, "ordinal"


def capture(question, answer):
    """Preserve the original words and the exact choice without rewriting the source."""
    saved = dict(question, answer=answer, answer_preview=answer)
    if selected := _select(question, answer):
        index, kind = selected
        text = question["answer_options"]["answers"][index-1]
        saved["selection"] = dict(index=index, text=text, kind=kind)
        if kind != "literal":
            label = "本题建议" if kind == "recommendation" else f"第 {index} 项"
            saved["answer_preview"] = f"{answer}（{label}为「{text}」）"
    return saved
