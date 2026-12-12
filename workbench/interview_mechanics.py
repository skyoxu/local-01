"""Find specific open design choices with currently verifiable mechanic evidence (AD-4)."""

import json
import re

from . import mechanics_state
from .mechanics import MECHANICS_ROLE
from .interview_meaning import mechanic_entity, normalized
from .pillar_evidence import source_entries
from .rule_check_documents import evidence


_OPEN = {
    "condition": ("What condition should allow this behavior?", "The cited action needs a predictable eligibility rule.",
                  "Specify the condition before enabling the action.", "Keep the action unavailable without a documented condition."),
    "result": ("What should happen after this operation?", "The result changes the player's next decision.",
               "Specify a visible result for the operation.", "Leave the operation unavailable until its result is defined."),
    "exception": ("How should this operation handle its exception?", "The cited constraint leaves an exceptional case unresolved.",
                  "Define a distinct result for the exception.", "Use the normal result only after documenting the exception."),
    "constraint": ("Which limit should this operation enforce?", "This limit changes when the cited operation can succeed.",
                   "Specify the limit and its observable effect.", "Leave the constrained behavior unavailable until its limit is defined."),
    "feedback": ("What should the player learn at this step?", "This decision changes the player's ability to make the next choice.",
                 "Give explicit feedback about the cited operation.", "Keep feedback implicit and document how players infer its result."),
    "scope": ("Where should this rule apply?", "The reach of the cited rule affects adjacent mechanics.",
              "Name the situations that use the rule.", "Keep this rule local and give other situations separate rules."),
}
_SKIP = re.compile(r"\b(?:skip(?:ping)?|declin(?:e|ing)|forgo(?:ing)?)\b.*\brewards?\b|(?:跳过|放弃|拒绝)(?:该|这份)?奖励", re.I)
_COST = re.compile(r"\b(?:price|cost|penalty)\b|代价|成本|消耗|惩罚", re.I)
_UNDECIDED = re.compile(
    r"\b(?:tbd|undecided|unset|not (?:yet )?(?:defined|decided|specified|set)|to be determined)\b"
    r"|待定|尚未规定|(?:未|没有)(?:定义|确定|规定|说明)|未定|没有定下来", re.I,
)
_RISK = re.compile(r"\b(?:risk|cost|price|penalty)\b|风险|代价|成本|消耗", re.I)
_PREDICT = re.compile(r"\b(?:predict\w*|anticipat\w*|known|before|preview)\b|预判|预知|提前|之前|前可|先知", re.I)
_EXAMPLE = re.compile(r"^\s*(?:[-*]\s*)?(?:(?:example|for example|hypothetical)\b|例如|示例|比如|假设)\s*[:：]?", re.I)
_REWARD = (
    "Before the player skips the reward, should the cost be shown as an exact amount or a range?",
    "The documented cost influences whether to skip the reward. Early disclosure lets the player anticipate the risk.",
    "Show the exact cost before the player chooses to skip the reward.",
    "Show the cost as a range before the player chooses to skip the reward.",
)


def _matches_scope(selected, candidates):
    wanted = selected.get("mechanic")
    return not wanted or any(wanted.casefold() == name.casefold() for name in candidates)


def _record_source(ref, document):
    line = document.lines.get(ref["line"])
    if line is None or ref["sha256"] != document.sha256:
        return None
    offset, text = line
    begin, end = ref["start"] - offset, ref["end"] - offset
    if not 0 <= begin < end <= len(text) or text[begin:end] != ref["excerpt"]:
        return None
    return evidence(document, ref["line"], span=(begin, end))


def _extracts(connection, scope, source):
    if not connection.execute("SELECT 1 FROM sqlite_schema WHERE name='executor_parent_result'").fetchone():
        return
    rows = connection.execute(
        """SELECT result.payload FROM executor_parent_result AS result
           JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND role=? AND task.status='completed' AND task.session_id IS NOT NULL
           ORDER BY result.sequence DESC""", (*scope, MECHANICS_ROLE),
    )
    for row in rows:
        saved = mechanics_state.history(connection, scope, json.loads(row["payload"]))
        ref = saved["source"]
        if (saved["current_revision"] and (ref["source_id"], ref["revision"], ref["sha256"])
                == (source["id"], source["revision"], source["sha256"])):
            yield from saved["mechanisms"]


def _verified_choices(connection, scope, source, document, selected):
    seen = set()
    for mechanism in _extracts(connection, scope, source):
        identity, title = mechanism["id"], mechanism["title"]
        if not _matches_scope(selected, (identity, title)):
            continue
        facts = {item["id"]: item for item in mechanism["facts"]}
        for fact in facts.values():
            if fact["evidence_status"] != "open" or fact["kind"] not in _OPEN or (identity, fact["id"]) in seen:
                continue
            parents = [facts.get(dependency) for dependency in fact["depends_on"]]
            if any(not parent or parent["evidence_status"] != "verified" for parent in parents):
                continue
            references = [*fact["sources"], *(reference for parent in parents for reference in parent["sources"])]
            cited = {(ref["line"], ref["start"], ref["end"]): _record_source(ref, document) for ref in references }
            if not cited or any(ref is None for ref in cited.values()):
                continue
            seen.add((identity, fact["id"]))
            decision, *rest = _OPEN[fact["kind"]]
            yield {"code": "mechanic_" + fact["kind"], "subject": title, "refs": list(cited.values()),
                   "phrases": (f"{title} · {decision}", *rest), "key": f"{identity}/{fact['id']}",
                   "detail": {"mechanic": identity, "kind": fact["kind"], "quantity": fact["quantity_id"]}}


_AMOUNT = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|金币|代币|货币|回合|点|枚|个|层|级|秒|coins?\b|tokens?\b|turns?\b|points?\b|credits?\b|health\b|energy\b)|[一二三四五六七八九十]+\s*(?:枚|点|个|次|回合)", re.I)
_EFFECT = re.compile(r"(?:失去|扣除|扣掉|消耗|牺牲|放弃)(?:下一次|下次|当前|全部|所有|一次)?(?:行动机会|行动|回合|道具|奖励资格|生命)|\b(?:loses?|forfeits?|consumes?|discards?)\s+(?:the\s+)?(?:next\s+)?(?:turn|action|item|eligibility)\b", re.I)
_FREE = re.compile(r"无(?:需支付)?代价|没有代价|不(?:产生|付出)代价|\b(?:no cost|costs nothing|free of charge)\b", re.I)


def _specified(text):
    for clause in re.split(r"[,，。；;]|但是|但|\bbut\b", text):
        if _FREE.search(clause):
            return True
        if _UNDECIDED.search(clause):
            continue
        cost = _COST.search(clause)
        if _EFFECT.search(clause) or cost and _AMOUNT.search(clause, cost.end()):
            return True
    return False


def _reward_rule(text):
    return (_SKIP.search(text) and (_COST.search(text) or _EFFECT.search(text))
            and not text.lstrip().startswith("#") and not _EXAMPLE.match(text))


_DISPLAY_EXACT = re.compile(
    r"(?:显示|展示|公开|告知|披露)(?:玩家|其|该)?(?:的)?(?:确切|精确|具体|实际)(?:的)?(?:金额|数值|代价|成本)"
    r"|(?:show|reveal|display|disclose)\s+(?:the\s+)?(?:exact|precise)\s+(?:cost|amount|price|penalty)", re.I,
)
_DISPLAY_RANGE = re.compile(
    r"(?:显示|展示|公开|告知|披露)(?:玩家|其|该)?(?:的)?(?:代价|成本|金额|数值)?(?:的)?(?:区间|范围)"
    r"|(?:show|reveal|display|disclose)\s+(?:the\s+|a\s+)?(?:cost\s+)?range", re.I,
)
_NEGATED = re.compile(r"未(?:显示|展示|公开|告知|披露)|不(?:显示|展示|公开|告知|披露)|\b(?:not|never)\b", re.I)
_AMOUNTS = {
    "exact": ("What exact cost does the player pay to skip this reward?",
              "The documented rule already shows an exact amount. The amount affects whether the player skips.",
              "Define a fixed amount for this skipped reward.",
              "Define how to calculate the exact amount before this reward can be skipped."),
    "range": ("Which minimum and maximum should the stated cost range show?",
              "The documented rule already shows a range. Its bounds determine the risk the player can anticipate.",
              "Set the minimum and maximum cost for skipping this reward.",
              "Define how the rule calculates both bounds before the choice."),
}


def _disclosed(text):
    for clause in re.split(r"[,，。；;]|但是|但|\bbut\b", text):
        if _NEGATED.search(clause) or _UNDECIDED.search(clause):
            continue
        if _DISPLAY_EXACT.search(clause):
            yield "exact"
        if _DISPLAY_RANGE.search(clause):
            yield "range"


def _entity_lines(document, selected, pillars):
    entries = source_entries(document.input.text.splitlines())
    groups = {}
    relevant = []
    paragraph = previous_line = 0
    for number, text in document.narrative:
        if number != previous_line + 1:
            paragraph = number
        previous_line = number
        entry = entries.get(number)
        if entry and entry.kind == "pillar":
            same = not selected.get("pillar") or pillars.get(entry.identifier) == selected["pillar"]
            if same and _RISK.search(text) and _PREDICT.search(text) and not _EXAMPLE.match(text):
                relevant.append((text.lstrip().startswith("#"), entry.identifier, evidence(document, number)))
        elif (entry is None or entry.kind == "mechanic") and not _EXAMPLE.match(text):
            key = entry.identifier if entry else f"paragraph:{paragraph}"
            groups.setdefault(key, []).append((number, text, mechanic_entity(document, entry)))
    return groups, relevant


def _resolution_lines(group, extracted, document):
    authored = {number for number, _, _ in group}
    documents = [(number, text) for number, text, _ in group
                 if (_COST.search(text) or _reward_rule(text) or _EFFECT.search(text) or list(_disclosed(text)))
                 and not text.lstrip().startswith("#")]
    verified = [ref["excerpt"] for mechanism in extracted for fact in mechanism["facts"]
                if fact["evidence_status"] == "verified"
                for ref in fact["sources"] if ref["line"] in authored and _record_source(ref, document)]
    return documents, [text for _, text in documents] + verified


def _documented_reward(document, selected, pillars, extracts):
    groups, relevant = _entity_lines(document, selected, pillars)
    fit = selected["kind"] == "spine-fit"
    if fit and not relevant:
        return [], False
    extracted = tuple(extracts)
    items = []
    reviewed = False
    for group in groups.values():
        primary = next(((number, text) for number, text, _ in group if _reward_rule(text)), None)
        if primary is None:
            continue
        entity = next((title for _, _, title in group if title), "")
        names = (entity,) if entity else ("skip reward", "reward skip", "skip rewards", "跳过奖励", "放弃奖励", "奖励")
        if not _matches_scope(selected, names):
            continue
        reviewed = True
        source, concrete = _resolution_lines(group, extracted, document)
        if any(_specified(text) for text in concrete):
            continue
        fields = {mode for text in concrete for mode in _disclosed(text)}
        disclosure = next(iter(fields)) if len(fields) == 1 else None
        code = "reward_skip_amount" if disclosure else "reward_skip_cost"
        phrases = _AMOUNTS[disclosure] if disclosure else _REWARD
        subject = entity or "Reward skip"
        if entity:
            phrases = (f"{subject} · {phrases[0]}", *phrases[1:])
        refs = [evidence(document, primary[0]), *(evidence(document, number) for number, _ in source if number != primary[0])]
        info = {"entity": entity, "disclosure": disclosure, "rule_count": len(refs)}
        detail = {"origin": "stated_skip_cost", "mechanic": normalized(entity), "disclosure": disclosure}
        if fit:
            _, pillar_id, pillar = min(relevant, key=lambda item: item[0])
            refs.append(pillar)
            subject += " / " + pillars[pillar_id]
            detail["pillar"] = pillars[pillar_id]
        items.append({"code": code, "subject": subject, "refs": refs, "phrases": phrases, "reward": info,
                      "key": f"{entity}/{code}", "detail": detail})
    return items, reviewed


def choices(connection, scope, source, primary, selected, pillars):
    """The extractor contributes verified originals, never its free-form proposed questions."""
    documented, reviewed = _documented_reward(primary, selected, pillars, _extracts(connection, scope, source))
    if selected["kind"] == "G3":
        covered = {ref["line"] for item in documented for ref in item["refs"]}
        documented.extend(item for item in _verified_choices(connection, scope, source, primary, selected)
                          if not any(ref["line"] in covered for ref in item["refs"]))
    return documented, reviewed
