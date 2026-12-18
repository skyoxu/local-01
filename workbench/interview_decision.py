"""Record an explicit selection against the question as answered (ADR-0048)."""

from hashlib import sha256
import json
import re
from uuid import UUID

from .paths import ProjectError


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


def _changed():
    raise ProjectError("interview_changed", "The displayed question changed. Refresh and review your answer.")


def _options(text, group=None):
    # Same display rules as checkpointAnswers. Invalid options never inherit an earlier recommendation.
    title, *parts = (s.strip() for s in text.split("｜"))
    tags = [i for i, s in enumerate(parts, 1) if s.startswith("【建议】")]
    preferred = group.get("recommended") if group else tags[0] if len(tags) == 1 else None
    options = [s.removeprefix("【建议】").strip() for s in (group["answers"] if group else parts)]
    if (len(options) < (1 if group else 2) or len({"".join(s.lower().split()) for s in options}) != len(options)
            or any(not s or len(s.encode("utf-16-le")) > 320 for s in options)):
        return text, [], None
    return title, options, preferred


def _supplement(db, scope, guard, point, title, operation):
    # ADR-0043. Only accept the stored child reply for the same assistant request.
    from .project_chat_context import _choices
    parents = _choices(db, scope, guard["thread_id"], guard["child"], 1)
    if len(parents) != 1:
        _changed()
    task = parents[0]["task_id"]
    identity = [*scope, guard["thread_id"], task, point, title, ""]
    encoded = json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode()
    if operation != str(UUID(bytes=sha256(encoded).digest()[:16], version=5)):
        _changed()
    row = db.execute("""SELECT reply FROM project_chat_turn WHERE workspace_id=? AND project_id=?
                        AND thread_id=? AND operation_id=? AND kind='child_chat'""",
                     (*scope, "child:" + task, operation)).fetchone()
    text = (row["reply"] or "").strip() if row else ""
    _, answers, preferred = _options("Q｜" + text)
    if not preferred or "\n" in text or "\r" in text:
        _changed()
    return answers, preferred


def bind_view(db, scope, q, body):
    """Resolve the rendered card against its own feedback, never against client-authored options."""
    from .child_bridge import last_feedback
    from .project_chat_context import _has_references

    guard, view = body["view_guard"], body["question_view"]
    if not isinstance(view, dict) or not isinstance(guard, dict) or guard.get("checkpoint") != q["id"]:
        _changed()
    thread, child = guard.get("thread_id"), guard.get("child")
    if not isinstance(thread, str) or not isinstance(child, str):
        _changed()
    advice = last_feedback(db, scope, thread, child, q["id"]) if _has_references(db) else None
    sequence = advice and advice["sequence"]
    if view.get("sequence") != sequence or view.get("point") != q["id"]:
        _changed()
    kind = advice and advice["kind"]
    if kind in ("update", "next"):
        title, answers, preferred = _options(advice["text"])
    elif kind in ("stale", "ready"):
        title, answers, preferred = advice["text"], [], None
    else:
        title, answers, preferred = _options(q["decision"], q.get("answer_options"))
    if "supplement" in view:
        if preferred or kind in ("stale", "ready"):
            _changed()
        answers, preferred = _supplement(db, scope, guard, q["id"], title, view["supplement"])
    if (not title or view.get("title") != title or view.get("answers") != answers
            or view.get("preferred") != preferred or type(view.get("preferred")) is not type(preferred)):
        _changed()
    saved = dict(q, decision=title, choices=answers, suggested_answer=answers[preferred-1] if preferred else "",
                 answer_options=dict(answers=answers, recommended=preferred), question_sequence=sequence)
    if title != q["decision"]:
        saved["impact"] = "已根据主会话讨论更新问题。"
    if "supplement" in view:
        saved["question_supplement"] = view["supplement"]
    return saved


def record(db, scope, pending, body):
    if "question_view" in body:
        pending = bind_view(db, scope, pending, body)
    return capture(pending, body["answer"])
