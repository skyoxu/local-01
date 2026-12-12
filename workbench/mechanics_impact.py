"""Flag only source-connected mechanics when a separate GDD section changes (AD-1, INV-5)."""

from collections import defaultdict
import re
from unicodedata import normalize


_HAN = re.compile(r"[\u3400-\u9fff\U00020000-\U0003134f]+")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_ALIAS = re.compile(r'[`“「『"]([^`”」』"]{2,32})[`”」』"]')
_SCOPE = re.compile(
    r"仅限|仅在|只限|只在|仅可|仅适用|不可用于|不适用|例外|适用范围|作用域|限定|"
    r"\b(?:only|except|excludes?|applies\s+to|scope|limited\s+to|unless)\b", re.IGNORECASE,
)
_AUTHORITY = re.compile(r"(?:上限|容量|最大|最多|限制|cap\b|capacity\b|limit\b|max(?:imum)?\b)", re.IGNORECASE)
_SUFFIX = re.compile(r"容量$|上限$|\s+(?:capacity|cap|limit)$", re.IGNORECASE)
_COMMON = {"玩家进行", "操作之后", "玩家角色", "需要根据", "a player", "the player", "as a", "to the"}
SCOPE_KINDS = frozenset({"scope", "constraint", "condition", "exception"})
_CLOSED_REASONS = frozenset({"source_rules_removed", "source_anchor_removed", "creator_discarded"})


def _normalized(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def is_scope_text(text):
    return bool(_SCOPE.search(text))


def names_quantity(text, label):
    normalized = _normalized(text)
    return any(term in normalized for term in {_normalized(label), *_terms(label)})


def has_connected_review(fact):
    reason = fact.get("review_reason")
    return reason == "connected_scope_changed" or (bool(fact.get("review_origins")) and reason not in _CLOSED_REASONS)


def _terms(text):
    value = _normalized(text)
    words = _WORD.findall(value)
    terms = {" ".join(words[index:index + 2]) for index in range(len(words) - 1)}
    for part in _HAN.findall(value):
        terms.update(part[index:index + 4] for index in range(len(part) - 3))
    terms.update(_normalized(alias) for alias in _ALIAS.findall(value))
    return terms - _COMMON


def _names(label, excerpts):
    value = _normalized(label)
    names = _terms(label)
    entity = _SUFFIX.sub("", value)
    if len(entity) >= 2 and any(entity in _normalized(excerpt) for excerpt in excerpts):
        names.add(entity)
    return names


def _profiles(projection, anchors):
    by_operation = {}
    by_quantity = defaultdict(set)
    quantity_excerpts = defaultdict(list)
    sections = defaultdict(set)
    for mechanism in projection["mechanisms"]:
        identity = mechanism["id"]
        excerpts = []
        for fact in mechanism["facts"]:
            if fact["status"] != "explicit" or fact.get("review_reason") in _CLOSED_REASONS:
                continue
            refs = [*fact["sources"], *fact.get("review_sources", ())]
            prior = [*(ref["excerpt"] for ref in refs), *fact.get("impact_excerpts", ())]
            excerpts.extend(prior)
            quantity = fact["quantity_id"]
            if quantity is not None and fact["kind"] in ("constraint", "scope"):
                quantity_excerpts[quantity].extend(prior)
                for excerpt in prior:
                    by_quantity[quantity].update(_terms(excerpt))
            for ref in refs:
                key = anchors.old.keys.get(ref["line"])
                if key and key[0]:
                    sections[key[0]].add(identity)
        by_operation[identity] = _names(mechanism["title"], excerpts)
        for excerpt in excerpts:
            by_operation[identity].update(_terms(excerpt))
    for item in projection["quantities"]:
        identity = item["id"]
        by_quantity[identity].update(_names(item["label"], quantity_excerpts[identity]))
    return by_operation, by_quantity, sections


def connected_impacts(projection, mechanisms, anchors):
    operations, parameters, sections = _profiles(projection, anchors)
    possible_answers = set()
    for context, text, lines in anchors.changed_blocks():
        normalized = _normalized(text)
        quantities = {identity for identity, terms in parameters.items() if any(term in normalized for term in terms)}
        linked = {identity for identity, terms in operations.items() if any(term in normalized for term in terms)}
        if len(sections[context]) == 1:
            linked.update(sections[context])
        scope_change = is_scope_text(text)
        authority_change = bool(_AUTHORITY.search(text) and any(char.isdecimal() for char in text))
        for mechanism in mechanisms:
            own = mechanism["id"] in linked
            for fact in mechanism["facts"]:
                quantity = fact["quantity_id"] in quantities
                reason = fact.get("review_reason")
                if not (own or quantity) or reason in _CLOSED_REASONS:
                    continue
                if fact["status"] == "open":
                    possible_answers.add(fact["id"])
                elif fact["status"] == "explicit" and (
                    quantity and (scope_change or authority_change) and fact["kind"] in ("scope", "constraint", "condition")
                    or own and scope_change and not quantities
                    and fact["kind"] in ("scope", "condition", "constraint", "trigger", "result")
                ):
                    affected = set(fact.get("review_origins", ()))
                    fact.update(review_reason=reason or "connected_scope_changed", review_origins=sorted(affected.union(lines)))
    return possible_answers
