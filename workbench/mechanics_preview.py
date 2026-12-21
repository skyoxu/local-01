"""Failed extraction diagnostics only. No result, selection, or publication (ADR-0047)."""
from copy import deepcopy
import json

from . import mechanics as rules, mechanics_patch as patch
from .native import NativeOutcome


def _binding(job, source):
    from . import save_evidence
    return save_evidence.digest([dict(job),source.metadata,save_evidence.rules("mechanics")])


def remember(db, scope, job, prior, source, raw, *, automatic):
    task_id = job["task_id"]
    # Called while the last rejected native receipt is locked and its exact owner verified.
    try:
        candidate = patch.merge(source, prior.get("patch"), raw)
    except NativeOutcome:
        if not prior.get("patch") or prior["patch"]["source"] != source.metadata:
            return
        candidate = patch.encode(prior["patch"]["base"])
    if not preview(source, candidate):
        return
    if not automatic:
        # A new diagnostic belongs to today's validator. Keep all original pins and prior feedback.
        db.execute("""CREATE TABLE IF NOT EXISTS mechanics_recheck_preview (
            workspace_id TEXT, project_id TEXT, task_id TEXT, binding TEXT, candidate TEXT,
            PRIMARY KEY(workspace_id,project_id,task_id,binding))""")
        db.execute("INSERT OR IGNORE INTO mechanics_recheck_preview VALUES(?,?,?,?,?)",
                   (*scope,task_id,_binding(job,source),candidate))
        return True
    context = dict(prior, diagnostic_base=candidate, diagnostic_source=source.metadata)
    db.execute("""UPDATE mechanics_correction SET context=?
        WHERE workspace_id=? AND project_id=? AND task_id=?""", (json.dumps(context), *scope, task_id))


def attach(db, scope, job, card, doc):
    from . import mechanics_correction, mechanics_state, save_evidence
    if (not card.get("correction") or job["result_id"] or not job["task_id"]
            or card.get("generation") != job["last_generation"]):
        return
    active = card["state"] in ("running", "pending")
    rejected = (job["state"] == "failed" and job["diagnostic"] == "invalid_mechanics_result" and job["last_sent"])
    if not active and not rejected:
        return
    saved = mechanics_state.load(db, scope, job["task_id"])
    if (saved.document != doc or saved.review
            or (saved.source_id,saved.revision) != (job["source_id"],job["source_revision"])):
        return
    if card["state"] == "stale" and card.get("can_recheck") and card.get("correction") == mechanics_correction.LIMIT:
        from . import evidence_runtime, gds_sources
        if (not gds_sources._present(db,"mechanics_recheck_preview")
                or evidence_runtime.native_state(db,scope,job,None)["state"] != "failed"):
            return
        row = db.execute("""SELECT candidate FROM mechanics_recheck_preview
            JOIN executor_mechanics USING(workspace_id,project_id,task_id)
            WHERE workspace_id=? AND project_id=? AND task_id=? AND binding=? AND event_id=? AND rule_hash=?""",
            (*scope,job["task_id"],_binding(job,saved),job["event_id"],job["rule_hash"])).fetchone()
        if row and (view := preview(saved,row[0])):
            card.update(state="failed",diagnostic=job["diagnostic"],preview=view,can_recheck=False,
                        can_correct=False,retry=False)
    elif (active or card["state"] == "failed") and job["rule_hash"] == save_evidence.rules("mechanics"):
        context = mechanics_correction.previous(db,scope,job["task_id"])
        if not active and saved.metadata == context.get("diagnostic_source"):
            view = preview(saved, context.get("diagnostic_base"))
        elif (plan := context.get("patch")) and plan.get("source") == saved.metadata:
            view = preview(saved, patch.encode(plan["base"]))
            if view:
                view["prior"] = True
        else:
            return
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
        rules.verify_distinct_claims(retained, lines, isolate, labels={q["id"]: q["label"] for q in raw["quantities"]})
        if not any(f.get("review_reason") for f in facts.values()):
            break
    verified, isolated = [], []
    original = list(patch._rows(plan["base"]))
    for i, row in enumerate(rows):
        if row["id"] in facts:
            verified.append(dict(number=i+1, sources=[dict(line=r["line"], excerpt=r["excerpt"]) for r in row["sources"]]))
            continue
        if i in bad:
            messages = " ".join(plan["issues"][original[i]["id"]]).lower()
            reason = next((code for code, keys in (
                ("shape", ("malformed",)), ("overlap", ("overlap", "duplicate claim")),
                ("link", ("dependenc", "cycle")), ("quantity", ("quantity",)),
                ("citation", ("source", "quote", "quotation", "citation", "line")),
            ) if any(key in messages for key in keys)), "invalid")
        else:
            reason = "not_explicit" if row["status"] != "explicit" else "affected"
        isolated.append(dict(number=i+1, reason=reason))
    return dict(verified=verified, isolated=len(isolated), excluded=isolated)
