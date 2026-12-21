"""Project only exact task outputs for the selected GDD (AD-6/10, ADR-0031/32/35)."""

import json

from . import evidence_runtime, gds_sources, mechanics_state, rule_check_lineage, save_evidence as ledger
from .paths import ProjectError


def compare_layers(db, scope, event, source, layers):
    """Compare new, independently computed layers only against this event's direct parent."""
    job = db.execute("""SELECT parent_source FROM save_evidence WHERE workspace_id=? AND project_id=?
        AND event_id=?""", (*scope, event)).fetchone()
    parent = job and job[0]
    if not parent:
        return {}
    prior = next((r for r in ledger.rows(db, scope, parent) if r["kind"] == "layers" and r["result_id"]), None)
    if not prior:
        return {"parent_source": parent, "unverified": True}
    key = {"id":parent, "revision":prior["source_revision"]}
    previous = next((r for r in rule_check_lineage.check_history(db, scope, key)
                     if r["result_id"] == prior["result_id"]), None)
    if not previous or previous["source"]["id"] != parent:
        return {"parent_source": parent, "unverified": True}
    compared = rule_check_lineage.compare(previous, source, layers, edited=True)
    reuse, changed = {}, []
    for name, check in compared.items():
        if check["status"] in ("pass", "not_applicable") and check.get("evidence_origin"):
            # The semantic key includes the exact cited text, normalized rows and referenced documents.
            reuse[name] = dict(rule=ledger.layer_rules()[name],
                               inputs=ledger.digest(rule_check_lineage._key(layers[name], source["filename"])),
                               references=[ref for f in check["findings"] for ref in f["sources"]])
        elif check["status"] == "stale":
            changed.append(name)
    return dict(parent_source=parent, parent_version=prior["version_id"], result_id=previous["result_id"],
                reused=reuse, changed=changed)


def _extract(db, scope, job, original):
    record = db.execute("""SELECT p.payload FROM executor_parent_result p
        JOIN executor_task t USING(workspace_id,project_id,task_id)
        JOIN executor_result_write w USING(workspace_id,project_id,task_id,operation_id)
        JOIN executor_run r USING(workspace_id,project_id,task_id,operation_id,generation)
        WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=? AND result_id=?
        AND t.status='completed' AND w.published=1 AND r.stop_checkpoint IS NULL""",
        (*scope, job["task_id"], job["operation_id"], job["result_id"])).fetchone()
    saved = mechanics_state.load(db, scope, job["task_id"])
    if not record or saved.document != original:
        raise ProjectError("evidence_changed", "The saved extraction no longer matches its input.")
    payload = json.loads(record[0])
    if payload["source"] != saved.metadata or payload["result_id"] != job["result_id"]:
        raise ProjectError("evidence_changed", "The mechanics receipt no longer matches its source.")
    return payload


def mechanics_change(db, scope, job, source):
    from .mechanics_revisions import _rebase, AnchorMap

    if not job["parent_source"]:
        return {}
    old = next((r for r in ledger.rows(db, scope, job["parent_source"]) if r["kind"] == "mechanics"
                and r["state"] == "completed" and r["result_id"]), None)
    if not old:
        return {}
    if old["rule_hash"] != job["rule_hash"]:
        return {"parent_source": old["source_id"], "rules_changed": True}
    saved = mechanics_state.load(db, scope, old["task_id"])
    original = gds_sources.select_design_input(db, scope[1], saved.revision, saved.source_id, scope[0])[0]
    projection = _extract(db, scope, old, original)
    impact = _rebase(projection, AnchorMap(saved, source))
    affected = [{"id": f["id"], "reason": f["review_reason"], "dependency": f.get("review_dependency")}
                for entry in impact["mechanisms"] for f in entry["facts"] if f.get("review_reason")]
    return dict(parent_source=old["source_id"], parent_version=old["version_id"], result_id=old["result_id"],
                affected=affected, changed_lines=impact["review_lines"])


def _transitions(report, projection, analysis, witnesses=()):
    """ADR-0046/47. Link only observed transitions in this exact revision."""
    from . import playable_model

    model = report.get("playability")
    rows = model.get("steps") if isinstance(model, dict) else None
    if (not isinstance(rows, list) or report["source"] != report["origin_source"]
            or report.get("input_scope", {}).get("kind") != "complete_gdd"):
        return dict(transition_total=0, transitions=[])
    view = dict(transition_total=len(rows), transitions=[])
    if analysis["scope"] == "unavailable":
        return view
    verified = {f["id"] for m in projection["mechanisms"] for f in m["facts"]}
    # Use the same bounded parser and group semantics as the inspection. In particular,
    # dropping a rejected earlier option cannot make its fallback an independent step.
    parsed = playable_model._parse(model, verified)
    modes = parsed[6]
    view["witnesses"] = witnesses
    observed = {number for number, _, _ in witnesses}
    for branches in parsed[5].values():
        for event, destination, facts, _, _, _, index in branches:
            if index + 1 not in observed:
                continue
            row = rows[index]
            origin = row["origin"]
            view["transitions"].append(dict(step=index + 1, origin=origin, event=event,
                                            destination=destination, facts=facts, mode=modes[origin, event],
                                            guards=row["guards"], updates=row["updates"]))
    view["transitions"].sort(key=lambda edge: edge["step"])
    return view


def project(db, scope, source, docs, current, prior, worker, interrupted):
    if source is None:
        return {}
    jobs = ledger.rows(db, scope, source["id"])
    if not jobs:
        return {}
    from .pillar_catalog import catalog
    result = {"jobs": [], "version_id": jobs[0]["version_id"]}
    if docs and current and source["sha256"] == docs[0].sha256:
        result["pillar_catalog"] = catalog(scope[1], docs[0].text)
    for job in jobs:
        card = evidence_runtime.summary(db, scope, job, worker, interrupted)
        result["jobs"].append(card)
        if job["kind"] == "pillars":
            if not current or job["source_revision"] != source["revision"]:
                card.update(state="historical", retry=False)
            elif card["state"] == "completed":
                _review(db, scope, job, card)
            continue
        if (not current or job["source_revision"] != source["revision"]
                or job["input_hash"] != ledger.inputs(docs)):
            card.update(state="historical", retry=False)
            continue
        # Show a new explicit check in place of an obsolete automatic layer card.
        # Keep the original dispatch and its immutable receipt in the ledger.
        if (job["kind"] == "layers" and card["state"] == "stale" and prior and prior.get("result_id")
                and prior.get("source") == source and prior.get("rule_versions") == ledger.layer_rules()):
            card.update(state="completed", diagnostic=None, retry=False, result_id=prior["result_id"],
                        operation_id=prior["operation_id"], rule_hash=ledger.rules("layers"))
        if card["state"] != "completed":
            if job["kind"] == "mechanics":
                from .mechanics_preview import attach
                attach(db, scope, job, card, docs[0])
            continue
        if job["kind"] == "layers":
            if prior and prior.get("result_id") == card["result_id"]:
                result["comparison"] = prior.get("comparison", {})
            continue
        try:
            payload = _extract(db, scope, job, docs[0])
            selected = (source["id"], source["revision"])
            report = mechanics_state.history(db, scope, payload, selected)
            if not report["current_revision"]:
                card.update(state="historical", retry=False)
                continue
            from .prototype_gate import classify
            witnesses = []
            projection, analysis = classify({**report, "task_id": job["task_id"]}, source, docs[0], explain=True,
                                            history=(db, scope), witnesses=witnesses)
            result["analysis"] = analysis
            result["mechanics_ready"] = not analysis["issues"]
            result["mechanics"] = {key:report[key] for key in
                ("result_id", "source", "mechanisms", "quantities", "verified_fact_count")}
            result["mechanics"].update(_transitions(report, projection, analysis, witnesses))
            from .loop_outline import outline
            result["mechanics"]["loop_outline"] = outline(docs[0].text)
            from .gds_sources import _source_id
            result["mechanics"]["working_gdd"] = source["id"] == _source_id(scope[1], "generated", job["version_id"])
            result["mechanics"]["comparison"] = payload.get("comparison", {})
        except (ValueError, KeyError, TypeError, ProjectError):
            card.update(state="unknown", diagnostic="evidence_changed")
    return result


def _review(db, scope, job, card):
    from . import pillars_decisions

    try:
        row = db.execute("""SELECT payload FROM executor_parent_result
            WHERE workspace_id=? AND project_id=? AND task_id=? AND result_id=?""",
            (*scope, job["task_id"], job["result_id"])).fetchone()
        result = pillars_decisions.history(db, scope, job["task_id"], json.loads(row[0]))
        if result["can_dispose"] and result["mechanics_revision"]["event_id"] == job["event_id"]:
            card["review"] = result
        else:
            card.update(state="unknown", diagnostic="evidence_changed")
    except (ProjectError, ValueError, KeyError, TypeError):
        card.update(state="unknown", diagnostic="evidence_changed")
