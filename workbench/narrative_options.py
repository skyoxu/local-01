"""Find explicit story-driven changes in the current saved GDD (AD-4, ADR-0031)."""

from hashlib import sha256
import json
import re

from .design_projection import gds_reference, gds_source_lines
from .gds_sources import design_edit_inputs, select_design_input
from .markdown_blocks import narrative_lines
from .paths import ProjectError


SOURCE_ROUTE = "/api/projects/options/source"
FIT_FIELD = "narrative_fit"
_HEAD = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$")
_EXAMPLE = re.compile(r"示例|样例|例句|范例|占位|假设|待定|素材来源|纯换皮|仅背景|换色|"
                      r"\b(?:example|sample|template|placeholder|mock|unconfirmed|reskin|cosmetic|flavou?r text)\b", re.I)
_SCOPE = re.compile(r"叙事|剧情|故事|核心体验|核心循环|玩法|机制|支柱|决定|反馈|结局|"
                    r"\b(?:narrative|story|plot|core loop|gameplay|mechanics|pillars?|decisions?|feedback|outcomes?)\b", re.I)
_CAUSE = re.compile(r"背叛|倒戈|失信|撒谎|揭露|揭示|承诺被|宣誓|战友|盟友|剧情|叙事|角色|真相|"
                    r"\b(?:betray\w*|defect\w*|oath|promise|reveal\w*|ally|allies|story|narrative|character)\b", re.I)
_FORWARD = re.compile(r"\s*[,，]?\s*(?:决定(?:了)?|导致(?:了)?|使(?:得)?|迫使|改变(?:了)?|"
                      r"\b(?:determines?|causes?|forces?|forcing|changes?|changing|making|makes?)\b)\s*", re.I)
_REVERSE = re.compile(r"\s*[,，]?\s*(?:是因为|原因是|取决于|\b(?:because(?: of)?|due to|depends on)\b)\s*", re.I)
_CONTINUATION = re.compile(r"\s*[。.!?！？]\s*(?:作为(.+?)的后果\s*[,，]\s*|"
                           r"(?i:as a result of (?:the |that )?)([^,]+),\s*)", re.I)
_OTHER_CAUSE = re.compile(r"\b(?:because|due to|solely|independent(?:ly)?|regardless)\b|因为|取决于|独立于|唯一由", re.I)
_SENTENCE_END = re.compile(r"[。.!?！？]")
_SENTENCE_TAIL = re.compile(r"[^。.!?！？]*[。.!?！？]?")
_UNSETTLED = re.compile(
    r"尚未(?:决定|确定|确认|证实)|有待(?:确认|决定)|未解决|或是因为|也可能因为|可能由|之后再(?:加入|考虑)|"
    r"\b(?:unresolved|undecided|uncertain cause|hypothetical|tentative|not yet (?:decided|settled)|"
    r"not (?:yet )?(?:confirmed|verified|established)|"
    r"or because|alternatively because|(?:can|may|might|could) be (?:added|considered|implemented) later)\b", re.I,
)
_EVENT_ACT = re.compile(
    r"背叛|倒戈|失信|撒谎|揭露|揭示|宣誓|撕毁|放弃|牺牲|"
    r"\b(betray|defect|reveal|swear|abandon|sacrific|confess|discover|reconcil)\w*\b", re.I,
)
_LIST = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+")
_CHOICE = re.compile(r"玩家.{0,30}(?:必须选择|只能选择|可以选择|需要选择|需选择|决定|二选一|能|可|必须|不能)"
                     r".{0,50}(?:或|还是|兑现|履行|放弃|牺牲|解锁|取消|交换|撤退)|"
                     r"\bplayers?\b.{0,40}\b(?:must|can|cannot|chooses?|decides?|has to|to)\b.{0,50}"
                     r"\b(?:choose|decide|whether|or|honou?r|keep|break|abandon|unlock|sacrifice)\b", re.I)
_OUTCOME = re.compile(r"(?:结局|胜负|奖励|资源|分支|承诺|阵营|关系).{0,25}(?:解锁|改变|不同|无法|失去|减少|增加|关闭)|"
                      r"\b(?:ending|reward|outcome|route|branch|relationship)\b.{0,30}"
                      r"\b(?:unlocks?|changes?|closes?|opens?|lost|unavailable|different)\b", re.I)
_FEEDBACK = re.compile(r"(?:反馈|提示|界面|信号).{0,25}(?:告诉|显示|揭示|区分).{0,35}(?:玩家|选择|后果|状态)|"
                       r"\b(?:feedback|signal|interface)\b.{0,25}\b(?:reveals?|signals?|shows?)\b"
                       r".{0,35}\b(?:choice|outcome|state|consequence)\b", re.I)
_PILLAR = re.compile(r"(?:支柱|核心体验).{0,25}(?:取舍|选择|代价|风险|承诺|后果)|"
                     r"\b(?:pillar|core experience)\b.{0,25}\b(?:trade[- ]off|choice|cost|risk|consequence)\b", re.I)
_EFFECTS = {
    "decision": (_CHOICE, "The event changes a choice available to the player."),
    "outcome": (_OUTCOME, "The event changes a gameplay outcome."),
    "feedback": (_FEEDBACK, "The event changes feedback about a gameplay state or consequence."),
    "pillar": (_PILLAR, "The event changes how the player experiences a design pillar."),
}
_QUOTE = re.compile(r"^\s*(?:(?:[-+*]|\d+[.)])\s+)?[>|`]")
_NEGATED = re.compile(r"不会(?:改变|影响)|不(?:改变|影响)|无(?:玩法|机制)变化|仅用于|只是|"
                      r"不论|无论|与剧情无关|\b(?:regardless of|independent of|unrelated to)\b|"
                      r"\b(?:does not|doesn't|never|only|without)\s+(?:change|affect|alter|impact)\b", re.I)
_ID = re.compile(r"[a-f0-9]{64}")


def _paragraphs(text):
    headings = []
    paragraph = []
    for number, line in narrative_lines(text.splitlines()):
        heading = _HEAD.match(line)
        if heading:
            depth, title = len(heading[1]), heading[2]
            while headings and headings[-1][0] >= depth:
                headings.pop()
            headings.append((depth, title))
        relevant = not headings or headings[-1][0] == 1 or any(_SCOPE.search(title) for _, title in headings)
        excluded = (not line.strip() or _QUOTE.match(line) or heading or _EXAMPLE.search(line)
                    or not relevant or any(_EXAMPLE.search(title) for _, title in headings))
        if paragraph and (excluded or number != paragraph[-1][0] + 1 or _LIST.match(line)):
            yield paragraph
            paragraph = []
        if not excluded:
            paragraph.append((number, line))
    if paragraph:
        yield paragraph


def _locate(paragraph, phrase):
    if not isinstance(phrase, str) or not phrase.strip() or not 2 <= len(phrase.strip()) <= 180:
        raise ValueError("Use an exact, bounded narrative phrase.")
    matches = [(number, match.start()) for number, line in paragraph for match in re.finditer(re.escape(phrase), line)]
    if len(matches) != 1:
        raise ValueError("The paragraph does not contain a distinct narrative phrase.")
    return matches[0]


def _act_term(match):
    return (match[1] or match[0]).casefold()


def _event_words(text):
    words = re.findall(r"[^\W_]+", re.sub(r"['’]s\b", "", text.casefold()))
    return " ".join(_act_term(act) if (act := _EVENT_ACT.fullmatch(word)) else word
                    for word in words if word not in {"a", "an", "the", "this", "that"})


def _same_event(reference, event_phrase, earlier):
    if not _EVENT_ACT.search(reference):
        return False
    if re.search(r"[\u3400-\u9fff]", reference):
        reference = re.sub(r"^(?:这次|此次|这场|这起|该次|该)", "", reference.strip()).replace("的", "")
        occurs = reference in event_phrase.replace("的", "")
    else:
        reference = _event_words(reference)
        occurs = f" {reference} " in f" {_event_words(event_phrase)} "
    bare = _EVENT_ACT.fullmatch(reference)
    if bare and any(_act_term(act) == _act_term(bare) for act in _EVENT_ACT.finditer(earlier)):
        return False
    return occurs


def _causal_relation(text, event, consequence, event_phrase):
    event_start, event_end = event
    consequence_start, consequence_end = consequence
    first, last = min(event_start, consequence_start), max(event_end, consequence_end)
    prefix = _SENTENCE_END.split(text[:first])[-1]
    tail = _SENTENCE_TAIL.match(text, last)[0]
    sentences = prefix + text[first:last] + tail
    if ("?" in sentences or "？" in sentences or _NEGATED.search(sentences)
            or _UNSETTLED.search(sentences) or _OTHER_CAUSE.search(tail)):
        return False
    if event_end <= consequence_start:
        connection = text[event_end:consequence_start]
        if _FORWARD.fullmatch(connection):
            return True
        continuation = _CONTINUATION.fullmatch(connection)
        if continuation:
            reference = continuation[1] or continuation[2]
            return _same_event(reference, event_phrase, text[:event_start])
    if consequence_end <= event_start:
        return _REVERSE.fullmatch(text[consequence_end:event_start]) is not None
    return False


def validate_fit(raw, documents, scope_lines, source_id, revision):
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.keys() != {"effect", "line", "quote", "event", "consequence"}:
        raise ValueError("Invalid narrative fit fields.")
    if not isinstance(raw["effect"], str) or raw["effect"] not in _EFFECTS:
        raise ValueError("Narrative fit requires a concrete supported effect.")
    evidence = gds_reference(documents, {key: raw[key] for key in ("line", "quote")} | {"source_id": source_id})
    paragraph = next((item for item in _paragraphs(scope_lines) if any(number == evidence["line"] for number, _ in item)), None)
    if paragraph is None:
        raise ValueError("Narrative evidence must be in the design body.")
    event_line, event_start = _locate(paragraph, raw["event"])
    consequence_line, consequence_start = _locate(paragraph, raw["consequence"])
    effect, reason = _EFFECTS[raw["effect"]]
    anchors = {name: gds_reference(documents, {"source_id": source_id, "line": line, "quote": raw[name]})
               for name, line in (("event", event_line), ("consequence", consequence_line))}
    if not any(evidence["start"] <= point["start"] < point["end"] <= evidence["end"] for point in anchors.values()):
        raise ValueError("The primary quotation must include a narrative anchor.")
    text, relative = "", {}
    for number, line in paragraph:
        relative[number] = len(text)
        text += line + "\n"
    event = relative[event_line] + event_start
    consequence = relative[consequence_line] + consequence_start
    event_span = event, event + len(raw["event"])
    consequence_span = consequence, consequence + len(raw["consequence"])
    section = text[min(event, consequence):max(event_span[1], consequence_span[1])]
    if (len(section) > 550 or not _CAUSE.search(raw["event"])
            or not effect.search(raw["consequence"])
            or not _causal_relation(text, event_span, consequence_span, raw["event"])):
        raise ValueError("Narrative fit must tie an anchored story event to a documented gameplay effect.")
    metadata = {"revision": revision, "offset_unit": "unicode_code_point"}
    return {"effect": raw["effect"], "reason": reason, "event": raw["event"], "consequence": raw["consequence"],
            "source": {**evidence, **metadata}, **{name + "_source": {**ref, **metadata} for name, ref in anchors.items()}}


def _direct_fit(item, document):
    """Reuse exact quote and causal checks. A topic word on its own never qualifies."""
    documents = gds_source_lines((_source(item, document),))
    for paragraph in _paragraphs(document.text):
        for number, line in paragraph:
            if len(line) > 4096:
                continue
            for sentence in _SENTENCE_END.split(line):
                if not _CAUSE.search(sentence) or len(sentence) > 280 or _OTHER_CAUSE.search(sentence) and not _REVERSE.search(sentence):
                    continue
                for pattern in (_FORWARD, _REVERSE):
                    for relation in pattern.finditer(sentence):
                        left = _LIST.sub("", sentence[:relation.start()]).strip()
                        right = sentence[relation.end():].strip()
                        event, consequence = (left, right) if pattern is _FORWARD else (right, left)
                        if not _CAUSE.search(event) or _OTHER_CAUSE.search(consequence):
                            continue
                        for effect, (match, _) in _EFFECTS.items():
                            if not match.search(consequence):
                                continue
                            evidence = dict(effect=effect, event=event, consequence=consequence, line=number,
                                            quote=sentence.strip())
                            try:
                                return validate_fit(evidence, documents, document.text, item["id"], item["revision"])
                            except (ValueError, KeyError, TypeError):
                                continue


def draft_suggestions(connection, scope, project, choice_generation):
    from .design_drafts import evidence

    if json.loads(project["options"]).get("narrative", "undecided") != "undecided":
        return []
    suggestions = []
    for group in design_edit_inputs(connection, scope[1], scope[0]):
        for item in group:
            document = select_design_input(connection, scope[1], item["revision"], item["id"], scope[0])[0]
            if len(evidence(document.text)) != 3:
                continue
            fit = _direct_fit(item, document)
            if fit:
                suggestions.append(_suggestion(scope, choice_generation, item, None, None, fit))
    return suggestions


def suggestion(connection, scope, project, choice_generation, *, requested=None, candidates=None):
    if json.loads(project["options"]).get("narrative", "undecided") != "undecided":
        return None
    if candidates is None:
        candidates = draft_suggestions(connection, scope, project, choice_generation)
    if candidates:
        if requested:
            return next((s for s in candidates if s["id"] == requested), None)
        return candidates[0] if len(candidates) == 1 else None
    # Retain earlier review evidence for pre-guide projects without a labelled draft.
    if not connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='executor_pillars'",
    ).fetchone():
        return None
    accepted, generated = design_edit_inputs(connection, scope[1], scope[0])
    current = {(item["id"], item["revision"]): item for item in (*accepted, *generated)
               if item["revision"] <= project["revision"]}
    if not current:
        return None
    bound = connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='executor_choice_window'",
    ).fetchone()
    join = "LEFT JOIN executor_choice_window AS choice USING (workspace_id, project_id, task_id)" if bound else ""
    generation = "COALESCE(choice.narrative_generation, 0)" if bound else "CAST(0 AS INTEGER)"
    registration = "COALESCE(choice.project_revision, task.base_revision)" if bound else "task.base_revision"
    columns = {r[1] for r in connection.execute("PRAGMA table_info(executor_pillars)")}
    event = "source.event_id" if "event_id" in columns else "NULL"
    matches = connection.execute(
        f"""SELECT result.payload, task.task_id, source.source_id, source.revision, {event} AS pillar_event,
           {registration} AS registered_revision FROM executor_pillars AS source
           JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           JOIN executor_parent_result AS result USING (workspace_id, project_id, task_id)
           {join}
           WHERE workspace_id=? AND project_id=? AND {generation}=?
           AND task.status='completed' AND json_type(result.payload, '$.narrative_fit')='object'
           AND json_extract(result.payload, '$.narrative_publication.eligible') IS NOT 0
           ORDER BY result.sequence""",
        (*scope, choice_generation),
    )
    for saved in matches:
        item = current.get((saved["source_id"], saved["revision"]))
        if item is not None:
            result = json.loads(saved["payload"])
            publication = result.get("narrative_publication")
            if saved["pillar_event"] or "mechanics_revision" in result:
                from . import pillars_state
                binding = result.get("mechanics_revision")
                if (not isinstance(binding, dict) or not saved["pillar_event"]
                        or binding.get("event_id") != saved["pillar_event"]
                        or not isinstance(publication, dict) or publication.get("eligible") is not True
                        or not pillars_state.effective(connection, scope, result)["current_revision"]):
                    continue
            if publication is None and not _legacy_publication(connection, scope, saved, project["revision"]):
                continue
            if publication is not None and (publication["generation"] != choice_generation
                                            or publication["project_revision"] != saved["registered_revision"]):
                continue
            verified = _verify_result(connection, scope, item, result)
            if verified is not None:
                return _suggestion(scope, choice_generation, item, saved["task_id"], result["result_id"], verified)
    return None


def _legacy_publication(connection, scope, saved, revision):
    if revision == saved["registered_revision"]:
        return True
    # Prior builds recorded the bound revision and the first completion event separately.
    if not connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='intake_source'",
    ).fetchone():
        return False
    completion = connection.execute(
        """SELECT json_extract(task, '$.updated_utc') AS completed_utc FROM executor_event
           WHERE workspace_id=? AND project_id=? AND task_id=?
           AND json_extract(task, '$.status')='completed' ORDER BY cursor LIMIT 1""",
        (*scope, saved["task_id"]),
    ).fetchone()
    if completion is None or not completion["completed_utc"]:
        return False
    return connection.execute(
        """SELECT 1 FROM intake_source WHERE disposition='current' AND revision>?
           AND created_utc<=? LIMIT 1""",
        (saved["registered_revision"], completion["completed_utc"]),
    ).fetchone() is None


def _verify_result(connection, scope, item, result):
    candidate = result[FIT_FIELD]
    document, *_ = select_design_input(connection, scope[1], item["revision"], item["id"], scope[0])
    source = _source(item, document)
    if result["source"]["sha256"] != source["sha256"]:
        return None
    evidence = candidate["source"]
    raw = {"effect": candidate["effect"], "event": candidate["event"], "consequence": candidate["consequence"],
           "line": evidence["line"], "quote": evidence["excerpt"]}
    try:
        verified = validate_fit(raw, gds_source_lines((source,)), document.text, item["id"], item["revision"])
    except (KeyError, TypeError, ValueError):
        return None
    return verified if all(verified.get(key) == value for key, value in candidate.items()) else None


def _suggestion(scope, generation, item, task_id, result_id, verified):
    evidence = verified["source"]
    identity = json.dumps([*scope, generation, item["id"], evidence["sha256"], evidence["start"],
                           verified["effect"], verified["event"], verified["consequence"]], ensure_ascii=False)
    return {**verified, "id": sha256(identity.encode("utf-8")).hexdigest(), "review_task_id": task_id,
            "review_result_id": result_id}


def _source(item, document):
    return {"source_id": item["id"], "kind": "design_file", "name": document.name,
            "sha256": document.sha256, "text": document.text}


def read_source(index, body):
    fields = {"name", "project_id", "source_id", "source_revision", "source_sha256", "line"}
    has_offsets = body.keys() == fields | {"start", "end"}
    if (not (body.keys() == fields or has_offsets)
            or has_offsets and any(type(body[key]) is not int for key in ("start", "end"))
            or any(not isinstance(body[key], str) for key in ("name", "project_id", "source_id", "source_sha256"))
            or not _ID.fullmatch(body["source_id"]) or not _ID.fullmatch(body["source_sha256"])
            or type(body["source_revision"]) is not int or not 0 <= body["source_revision"] < 2**63
            or type(body["line"]) is not int or body["line"] < 1):
        raise ProjectError("invalid_request", "Select an identified narrative source and line.")
    project_id = body["project_id"]
    with index.project_transaction(body["name"], project_id) as (connection, _):
        documents = select_design_input(connection, project_id, body["source_revision"],
                                        body["source_id"], index.workspace_id)
        source = _source({"id": body["source_id"]}, documents[0])
        lines = gds_source_lines((source,))[body["source_id"]][1]
        line = body["line"]
        if body["source_sha256"] != source["sha256"] or line > len(lines):
            raise ProjectError("gds_source_mismatch", "The original source or line does not match this evidence.")
        first, last = max(1, line - 2), min(len(lines), line + 2)
        nearby = [{"line": current, "text": lines[current - 1][1][:1000]} for current in range(first, last + 1)]
        result = {"project_id": project_id, "source_id": body["source_id"], "source_revision": body["source_revision"],
                  "source_sha256": body["source_sha256"], "name": documents[0].name, "line": line, "lines": nearby}
        if has_offsets:
            offset, original = lines[line - 1]
            begin, end = body["start"] - offset, body["end"] - offset
            if not 0 <= begin < end <= len(original) or end - begin > 280:
                raise ProjectError("gds_source_mismatch", "The original quotation offsets do not identify this line.")
            start_clip, end_clip = max(0, begin - 200), min(len(original), end + 200)
            nearby[line - first]["text"] = ("…" if start_clip else "") + original[start_clip:end_clip] + (
                "…" if end_clip < len(original) else ""
            )
            result.update(start=body["start"], end=body["end"], excerpt=original[begin:end])
        return result
