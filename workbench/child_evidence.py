"""Select bounded passages from verified publications for an explicit main question (AD-8, ADR-0031)."""

import re

from .gds_research import _markdown_urls


_GENERAL = re.compile(
    r"\b(?:which|where|when|who|how|why|what|was|were|does|did|the|are|its?|is|in|on|of|to|for|from|about|and|a|an|"
    r"this|that|our|their|please|tell|me|show|give|your|task|child|report|research|design|workflow|results?|"
    r"build|make|create|alternate|forward|use|include|incorporate|write|update|explain|describe|can|you|we|do|any|"
    r"findings?|conclusions?|summari[sz]e|summary|sources?|citations?|status|progress|say|says)\b|"
    r"子会话|子任务|设计流程|设计任务|研究|调研|报告|请问|请|里面|其中|具体|关于|提到|描述|是什么|多少|如何|"
    r"有没有|哪些|怎样|什么|为什么|进度|结论|结果|总结|发现|摘要|来源|引用|证据|的|吗|呢|是|了|在|中(?=的)",
    re.IGNORECASE,
)
_STATUS = re.compile(r"进度|状态|完成了吗|\b(?:status|progress)\b", re.IGNORECASE)
_TASK_SCOPE = re.compile(r"当前|现在|任务|流程|会话|怎么样|\bcurrent\b", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[。！？])|(?<=[.!?])\s+|\n+")
_PRIVATE = re.compile(r"(?i)authorization:|bearer\s|(?:password|api[_ -]?key|token|secret)\s*[:=]|"
                      r"私钥|密码\s*[:：]|隐私|私密|<tool|<system|\b(?:private|secret|confidential|tool_call|session_id|native_pid)\b")
_SUMMARY = re.compile(r"\b(?:summary|summari[sz]e)\b|总结|摘要", re.IGNORECASE)


_NUMERALS = "零〇一二三四五六七八九十百千两"
_WORD = re.compile(
    rf"(?:[a-z0-9_-]{{2,}}|[\u3400-\u9fff]{{2,}})(?:(?:\s+|(?<=[\u3400-\u9fff]))"
    rf"(?:[a-z](?![a-z0-9])|\d+|[{_NUMERALS}]+))?"
    r"|[a-z0-9\u3400-\u9fff]"
)


def _terms(question, title):
    def keywords(query):
        # Keep an uppercase A after a subject, but discard a standalone article.
        filtered = _GENERAL.sub(lambda m: "A" if m[0] == "A" else " ", query)
        words = (" ".join(word.split()) for word in _WORD.findall(filtered.casefold()) if word not in ("a", "i"))
        return list(dict.fromkeys(words))[:12]

    query = question
    # Keep a title that qualifies the fact. Only strip an explicit task label.
    if title.strip():
        name = re.escape(title.strip().casefold())
        label = rf"(?<![a-z0-9]){name}\s+(?:task|report|workflow)\b|{name}(?:任务|报告|流程)"
        focus = keywords(re.sub(label, " ", query, flags=re.IGNORECASE))
        if focus:
            return focus
    return keywords(query)


def _match(term, text):
    # Bind identifiers to their subject. A value elsewhere in the sentence is not its identifier.
    expression = r"\s+".join(re.escape(token) for token in term.split())
    if term[0].isascii():
        expression = r"(?<![a-z0-9])" + expression
    if term[-1].isascii():
        expression += r"(?![a-z0-9])"
    elif term[-1] in _NUMERALS:
        expression += rf"(?![{_NUMERALS}])"
    return re.search(expression, text)


def select(rows, links, question, title, *, design=False):
    # Progress questions contain no subject beyond the task label and request itself.
    if _STATUS.search(question):
        scope = _TASK_SCOPE.sub(" ", _STATUS.sub(" ", question))
        if title.strip():
            scope = re.sub(re.escape(title.strip()), " ", scope, count=1, flags=re.IGNORECASE)
        if not _terms(scope, ""):
            return {"status_only": True}
    terms = _terms(question, title)
    named_summary = (title.strip() and title.strip().casefold() in question.casefold()
                     and re.search(r"\bfindings?\b|总结|结论", question, re.IGNORECASE)
                     and terms == _terms(title, ""))
    if "多少秒" in question:
        terms.append("秒")
    candidates = []
    for row in rows:
        parts = [part.strip() for part in _SENTENCE.split(row["markdown"]) if part.strip()]
        # An explicitly requested, single-statement brief has one unambiguous body.
        whole_brief = ((design and terms == ["brief"] or named_summary) and row["artifact_name"] == "brief.md"
                       and len(parts) == 2 and parts[0].casefold() == "# brief")
        for sentence in parts:
            text = sentence.strip()
            if not text or _PRIVATE.search(text):
                continue
            lower = text.casefold()
            heading = text.startswith("#")
            if heading and len(parts) > 1:
                continue
            positions = [match.start() for term in terms if (match := _match(term, lower))]
            if not positions and not whole_brief:
                # A heading-only publication can answer an explicit summary, never an arbitrary empty query.
                if terms or not heading or not _SUMMARY.search(question) or not title.strip() or (
                        text.lstrip("# ").casefold() != title.strip().casefold()):
                    continue
            if terms and not whole_brief and len(positions) != len(terms):
                continue
            start = max(0, min(positions, default=0) - 160)
            excerpt = text[start:start + 480]
            if terms and not whole_brief and any(pos + len(term) > start + len(excerpt)
                                                 for pos, term in zip(positions, terms)):
                continue
            score = 1 if whole_brief else len(positions)
            candidates.append((score, row["candidate_id"], row["artifact_name"], excerpt,
                               excerpt != row["markdown"]))
    if not candidates:
        return {"evidence_missing": True}
    # Prefer a direct match. Never fill a short answer with unrelated passages or other files.
    score, identity, name, excerpt, truncated = max(candidates, key=lambda item: item[0])
    if terms and not score:
        return {"evidence_missing": True}
    citations = _markdown_urls((excerpt,))
    return {"artifacts": [{"id": identity, "name": name, "excerpt": excerpt, "truncated": truncated}],
            "citations": [link for link in links if link in citations][:3]}
