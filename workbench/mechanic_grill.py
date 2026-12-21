"""ADR-0031/35/46. Bind an optional guided interview to one verified mechanic passage."""

import re

from . import artifact_mentions, evidence_report, interviews, mechanics_state, rule_checks, save_evidence
from .paths import ProjectError


_KINDS = {"trigger": "触发", "condition": "条件", "constraint": "限制", "result": "结果",
          "exception": "例外", "feedback": "反馈", "scope": "范围", "pillar": "支柱", "core_loop": "核心循环"}


def _changed():
    raise ProjectError("interview_source_changed", "Reopen the current mechanic and its cited line.")


def _report(db, scope, item, result):
    source_id = artifact_mentions._design(scope, item)
    docs, source = rule_checks.load_source(db, scope, dict(source_id=source_id, source_revision=item["base_revision"]))
    jobs = [j for j in save_evidence.rows(db, scope, source_id) if j["kind"] == "mechanics"]
    if not jobs or not rule_checks._current(db, scope, source):
        _changed()
    job = jobs[-1]
    if (job["version_id"] != item["version_id"] or job["source_revision"] != source["revision"]
            or job["result_id"] != result or not save_evidence.readable_rules(job)
            or job["input_hash"] != save_evidence.inputs(docs) or source["sha256"] != item["sha256"]):
        _changed()
    payload = evidence_report._extract(db, scope, job, docs[0])
    report = mechanics_state.history(db, scope, payload, (source_id, source["revision"]))
    if not report["current_revision"]:
        _changed()
    return report["mechanisms"], docs[0].text


def _active(fact):
    return fact["evidence_status"] in ("verified", "inferred", "open")


def _context(groups, focus, text):
    group = next((g for g in groups if g["id"] == focus["group"]), None)
    if not group:
        _changed()
    local = [f for f in group["facts"] if _active(f)]
    fact = next((f for f in local if f["id"] == focus["fact"] and f["kind"] == focus["kind"]), None)
    if not fact and (focus["fact"] or focus["kind"] not in _KINDS or any(
            f["kind"] == focus["kind"] for f in local)):
        _changed()
    refs = fact and fact["sources"] or [ref for f in local for ref in f["sources"]]
    line = focus["line"]
    lines = re.split(r"\r\n?|\n", text)
    if not 1 <= line <= len(lines) or not any(
            r["line"] == line and r["excerpt"] in lines[line-1] for r in refs):
        _changed()
    dependencies = []
    if fact:
        for entry in groups:
            for other in entry["facts"]:
                if not _active(other) or other == fact:
                    continue
                if other["id"] in fact["depends_on"] or (fact.get("quantity_id")
                        and other.get("quantity_id") == fact["quantity_id"] and other["kind"] == "constraint"
                        and other["status"] == "explicit"):
                    dependencies.append(dict(id=other["id"], title=entry["title"],
                                             excerpts=[r["excerpt"] for r in other["sources"]], detail=other.get("detail")))
    return dict(title=group["title"], kind=_KINDS.get(focus["kind"], focus["kind"]),
                detail=fact.get("detail") if fact else None, dependencies=dependencies)


def _selection(db, scope, items, focus):
    fields = {"version_id", "sha256", "result_id", "group", "fact", "kind"}
    if (not isinstance(focus, dict) or set(focus) != fields | {"line"} or type(focus["line"]) is not int
            or any(not isinstance(focus[k], str) or len(focus[k]) > 256 for k in fields)):
        _changed()
    item = items.get(focus["version_id"])
    if (not item or item["native_name"] != "gdd.md" or item["publication"] == "original"
            or item["sha256"] != focus["sha256"]):
        _changed()
    groups, text = _report(db, scope, item, focus["result_id"])
    context = _context(groups, focus, text)
    return item, context, groups, text


def verified_line(db, scope, items, focus, *, grouped=False, graph=False):
    """ADR-0053. Only verified citations may seed a knowledge comparison."""
    _, _, groups, text = _selection(db, scope, items, focus)
    line = focus["line"]
    excerpts = []
    selected = False
    for group in groups:
        for fact in group["facts"]:
            if fact["evidence_status"] != "verified" or fact["status"] != "explicit":
                continue
            for ref in fact["sources"]:
                if ref["line"] == line:
                    excerpts.append(ref["excerpt"])
                    if group["id"] == focus["group"] and fact["id"] == focus["fact"]:
                        selected = True
    if not selected:
        _changed()
    quote = re.split(r"\r\n?|\n", text)[line-1]
    if grouped or graph:
        from .kb_group import verified
        from .kb_reader_io import Failure
        try:
            if graph:
                from .kb_graph import segments
                return quote, segments(groups, text)
            return quote, verified(next(g for g in groups if g["id"] == focus["group"]), text)
        except Failure:
            _changed()
    return quote, "\n".join(dict.fromkeys(excerpts))


def offer(db, scope, project, items, focus):
    item, context, _, _ = _selection(db, scope, items, focus)
    key = save_evidence.digest([scope, "mechanic", focus, context, project["revision"]])[:32]
    return dict(id=key, task_id="mechanic-"+key, stage="gds-gdd", moment="mechanic", focus=focus,
                context=context, input_id=focus["version_id"], result_id=focus["result_id"],
                materials=[{k: item[k] for k in ("native_name", "filename", "version_id", "sha256")}])


def questions(session, text, candidate):
    invitation = session["offer"]
    focus, context, source = invitation["focus"], invitation["context"], session["source"]
    line = focus["line"]
    ref = dict(name=source["filename"], document_id=source["id"], source_id=source["id"],
               source_revision=source["revision"], sha256=source["sha256"], line=line,
               excerpt=re.split(r"\r\n?|\n", text)[line-1])
    label = f'「{context["title"]}」的{context["kind"]}'
    subject = focus["fact"] or "待补充"
    prompt = f'{label}（{subject}）'
    impact = context["detail"] or "明确玩家操作与系统响应，保留原稿的设计范围。"
    if context["dependencies"]:
        impact += " 依赖 " + "、".join(d["id"] for d in context["dependencies"])
    prompts = [
        (prompt+"在本次原型中如何生效？", impact, "明确本次生效条件和结果", "限制适用场景，保留例外"),
        (prompt+"遇到不满足条件的情况时，玩家能怎么继续？", "只澄清这条规则的边界与反馈。",
         "保留当前状态并提示原因", "提供可继续的替代操作"),
    ]
    result = []
    for index, phrases in enumerate(prompts):
        q = candidate("stage_end", "mechanic_focus_"+str(index), session["id"], [ref], phrases)
        q["stage_ancestry"] = [source["id"]]
        q["prerequisites"] = [prior["id"] for prior in result]
        q["mechanic_context"] = context
        result.append(q)
    return result, {"mechanic": "checked"}


def revision(db, scope, version, line, token):
    """Resolve the answer snapshot server-side. Never apply a stale discussion to a different line."""
    from .guided_grill import material

    match = re.fullmatch(r"mechanic-interview:([0-9a-f]{32}):(\d{1,10})", token)
    session = match and interviews.lookup(db, scope, match[1])
    if not session or session.get("offer", {}).get("moment") != "mechanic" or str(session["version"]) != match[2]:
        _changed()
    offer = session["offer"]
    from .grill_dialogue import answer_record
    replies = [answer_record(q, title="question") for q in session["asked"] if q["status"] == "answered"]
    if not replies or offer["input_id"] != version or offer["focus"]["line"] != line:
        _changed()
    material(db, scope, session)
    return dict(mechanic=offer["context"], decisions=replies)
