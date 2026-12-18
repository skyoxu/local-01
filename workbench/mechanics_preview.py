"""Failed extraction diagnostics only. No result, selection, or publication (ADR-0047)."""
from copy import deepcopy
import json

from . import mechanics as rules, mechanics_patch as patch
from .native import NativeOutcome


def remember(db, scope, task_id, prior, source, raw):
    # Called while the last rejected native receipt is locked and its exact owner verified.
    try:
        candidate = patch.merge(source, prior.get("patch"), raw)
    except NativeOutcome:
        if not prior.get("patch") or prior["patch"]["source"] != source.metadata:
            return
        candidate = patch.encode(prior["patch"]["base"])
    if not preview(source, candidate):
        return
    context = dict(prior, diagnostic_base=candidate, diagnostic_source=source.metadata)
    db.execute("""UPDATE mechanics_correction SET context=?
        WHERE workspace_id=? AND project_id=? AND task_id=?""", (json.dumps(context), *scope, task_id))


def attach(db, scope, job, card, doc):
    from . import mechanics_correction, mechanics_state, save_evidence
    if (card["state"] != "failed" or card.get("correction") != mechanics_correction.LIMIT
            or card["diagnostic"] != "invalid_mechanics_result" or job["result_id"] or not job["last_sent"]
            or job["rule_hash"] != save_evidence.rules("mechanics")
            or card.get("generation") != job["last_generation"]):
        return
    context = mechanics_correction.previous(db, scope, job["task_id"])
    saved = mechanics_state.load(db, scope, job["task_id"])
    if (saved.document == doc and not saved.review and saved.metadata == context.get("diagnostic_source")
            and (saved.source_id,saved.revision) == (job["source_id"],job["source_revision"])):
        view = preview(saved, context.get("diagnostic_base"))
        if view:
            card["preview"] = view


def preview(source, text):
    try:
        plan = patch.diagnose(source, text)
        if plan and not source.review:
            return _inspect(source, plan)
    except patch._INVALID:
        return None


def _inspect(source, plan):
    from .mechanics_revisions import _propagate
    raw = deepcopy(plan["base"])
    bad = {i for i, row in enumerate(patch._rows(raw)) if row["id"] in plan["issues"]}
    rows = list(patch._rows(raw))
    for row in rows:
        for ref in row["source_refs"] if isinstance(row["source_refs"], list) else ():
            if isinstance(ref, dict) and ref.get("source_id",source.source_id) != source.source_id:
                return None
    # Match patch diagnosis on this isolated copy only. Keep incoming dependency links intact.
    for i in bad:
        links = rows[i]["depends_on"]
        if not isinstance(links,list) or len(links)>24:
            rows[i]["depends_on"] = []
    rules._normalize_ids(raw)
    lines = list(source.lines())
    citations = rules.Citations(source, lines, range(1,len(lines)+1))
    quantities = {q["id"] for q in raw["quantities"]}
    for i, row in enumerate(rows):
        if i in bad or row["status"] != "explicit":
            row.update(review_reason="isolated", sources=[])
        else:
            row.update(source._fact(row, lines, citations, quantities))
    groups = raw["mechanisms"]

    def isolate(ids, _):
        for row in rows:
            if row["id"] in ids:
                row["review_reason"] = "isolated"

    # Loss of a group's last result can invalidate a previously shared trigger.
    while True:
        _propagate(groups)
        retained = [dict(id=m["id"], facts=[r for r in m["facts"] if not r.get("review_reason")]) for m in groups]
        facts = {f["id"]:f for m in retained for f in m["facts"]}
        if not facts:
            return None
        rules._verify_dependencies(facts, isolate)
        rules.verify_distinct_claims(retained, lines, isolate)
        if not any(f.get("review_reason") for f in facts.values()):
            break
    verified = [dict(sources=[dict(line=r["line"],excerpt=r["excerpt"]) for r in f["sources"]])
                for f in facts.values()]
    return dict(verified=verified, isolated=len(rows)-len(verified))
