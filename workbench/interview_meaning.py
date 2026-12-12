"""Stable interview decision semantics with independently verifiable original locations (AD-4)."""

from hashlib import sha256
import json
import re
import unicodedata

from .gds_sources import select_design_input
from .paths import ProjectError
from .pillar_evidence import source_entries
from .rule_check_documents import SourceDocument


MEANING_VERSION = 2


_PILLAR_TOPICS = {"spine-pillar", "spine-coverage", "spine-conflict", "spine-fit"}
_ALIASES = {
    "save reward": "store reward", "save the reward": "store reward", "keep reward in inventory": "store reward",
    "grant reward": "award reward", "award the reward": "award reward",
    "decline the reward": "skip reward", "skip the reward": "skip reward",
    "skipping the reward": "skip reward", "forego the reward": "skip reward",
    "anticipate risk": "predict risk", "anticipate the risk": "predict risk",
    "before making a choice": "before deciding", "before making the decision": "before deciding",
    "放弃奖励": "跳过奖励", "拒绝奖励": "跳过奖励", "跳过该奖励": "跳过奖励",
    "会产生代价": "有代价", "会带来代价": "有代价", "需要支付代价": "有代价", "需要付出代价": "有代价",
    "有成本": "有代价", "预见风险": "预判风险", "预测风险": "预判风险",
    "做决定前": "作决定前", "决定之前": "作决定前",
}
_ENGLISH = {key: value for key, value in _ALIASES.items() if key.isascii()}
_CHINESE = {key: value for key, value in _ALIASES.items() if not key.isascii()}
_COMPARATORS = re.compile(r"\s*(<=|>=|==|[<>=])\s*")
_HTML_CHARS = str.maketrans({"≥": ">=", "≤": "<=", "＝": "=", "−": "-", "–": "-", "—": "-"})


def normalized(text):
    """Canonicalize known equivalent vocabulary. Preserve unknown terms, quantities and polarity."""
    value = " ".join(unicodedata.normalize("NFKC", str(text)).casefold().translate(_HTML_CHARS).split())
    value = _COMPARATORS.sub(lambda match: "=" if match[1] == "==" else match[1], value)
    value = re.sub(r"\s*\|\s*", "|", value)
    value = re.sub(r"\b(\d+)\.0+\b", r"\1", value)
    for word, equivalent in _ENGLISH.items():
        value = re.sub(r"(?<!\w)" + re.escape(word) + r"(?!\w)", equivalent, value)
    for word, equivalent in _CHINESE.items():
        value = value.replace(word, equivalent)
    return value.strip(" .!?;。！？；，")


def mechanic_entity(document, entry):
    if entry is None or entry.kind != "mechanic":
        return ""
    number = entry.identifier.partition(":")[2]
    if not number.isdigit() or int(number) not in document.lines:
        return ""
    line = document.lines[int(number)][1].strip()
    heading = re.match(r"^#+\s+(.+?)\s*#*$", line)
    label = re.match(r"^(?:(?:[-+*]|\d+[.)])\s+)?([^:：]{1,75})[:：]", line)
    return (heading[1] if heading else label[1] if label else "").strip("*_ ")


def paragraphs(document, refs):
    """Map partial quotes to the paragraph of their actual documented entity."""
    lines = document.input.text.splitlines()
    entries = source_entries(lines)
    contexts = []
    for ref in refs:
        number = ref["line"]
        entry = entries.get(number)
        if entry is None or not 1 <= number <= len(lines):
            return None
        content = lines[number - 1]
        if content.lstrip().startswith("#"):
            following = number + 1
            while following <= len(lines) and not lines[following - 1].strip():
                following += 1
            if following <= len(lines) and _same_segment(entries, lines, following, entry.identifier):
                number = following
        lo, hi = number, number
        while lo > 1 and _same_segment(entries, lines, lo - 1, entry.identifier):
            lo -= 1
        while hi < len(lines) and _same_segment(entries, lines, hi + 1, entry.identifier):
            hi += 1
        text = " ".join(line.strip() for line in lines[lo - 1:hi] if line.strip())
        contexts.append((entry.kind, normalized(text)))
    return sorted(set(contexts))


def _same_segment(entries, lines, number, identity):
    line = lines[number - 1].strip()
    entry = entries.get(number)
    return bool(entry and entry.identifier == identity and line and not line.startswith("#"))


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _base(question, contexts):
    kind, code = question["topic"], question["code"]
    if code.startswith("reward_skip_"):
        # Pillar evidence can strengthen the underlying mechanic decision without merging different entities.
        reward = question.get("reward", {})
        count = reward.get("rule_count", 1)
        material = [normalized(ref["excerpt"]) for ref in question["sources"][:count]]
        return _digest((code, normalized(reward.get("entity", "")), reward.get("disclosure"), material))
    subject = normalized(question["subject"])
    if contexts is None:
        contexts = [normalized(ref["excerpt"]) for ref in question["sources"]]
    return _digest((kind, code, subject, contexts))


def _material(value):
    if isinstance(value, dict):
        return {key: _material(item) for key, item in value.items() if key not in {"source", "input_source"}}
    if isinstance(value, (list, tuple)):
        return [_material(item) for item in value]
    return normalized(value) if isinstance(value, str) else value


def add(question, contexts=None, material=None):
    question["meaning_id"] = _base(question, contexts)
    question["meaning_version"] = MEANING_VERSION
    if material:
        question["meaning_material"] = _digest(_material(material))
    if question["code"].startswith("reward_skip_"):
        remaining = question["sources"][question.get("reward", {}).get("rule_count", 1):]
        if remaining:
            question["meaning_context"] = _digest(contexts or [normalized(ref["excerpt"]) for ref in remaining])
    return question


def historical(question, connection, scope, cache):
    if question.get("meaning_version") == MEANING_VERSION and "meaning_id" in question:
        return question
    if not question.get("code") or not question.get("sources"):
        return question
    contexts = None
    first = question["sources"][0]
    if question["topic"] in _PILLAR_TOPICS or question["code"].startswith("reward_skip_"):
        source = first["source_id"], first["source_revision"]
        if source not in cache:
            try:
                primary, *_ = select_design_input(connection, scope[1], source[1], source[0], scope[0])
                cache[source] = SourceDocument(source[0], primary)
            except ProjectError:
                cache[source] = None
        document = cache[source]
        if document is not None:
            if question["code"].startswith("reward_skip_"):
                if "reward" not in question:
                    entries = source_entries(document.input.text.splitlines())
                    question = {**question, "reward": {"entity": mechanic_entity(document, entries.get(first["line"])),
                                                       "rule_count": 1}}
                refs = question["sources"][question["reward"]["rule_count"]:]
            else:
                refs = question["sources"]
            if refs:
                contexts = paragraphs(document, refs)
    return add(question.copy(), contexts)


def same_meaning(before, after):
    if not before.get("meaning_id") or before["meaning_id"] != after.get("meaning_id"):
        return False
    # A switch between layers can recover the same reward choice. A changed SPINE scope
    # or changed pillar text within SPINE is evidence requiring renewed examination.
    if before["topic"] != after["topic"]:
        return True
    if before.get("meaning_context") != after.get("meaning_context"):
        return False
    if before["code"].startswith("reward_skip_"):
        return True
    lhs, rhs = before.get("meaning_material"), after.get("meaning_material")
    return not lhs or not rhs or lhs == rhs
