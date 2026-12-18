"""Optional local01-grill checkpoints for the selected delivery (AD-9/11, ADR-0031/32/35)."""

from . import delivery_preflight, delivery_selection, guided_grill
from .paths import ProjectError
from .save_evidence import digest


def offers(scope, project, view):
    status = view["preflight"]
    if (not view["eligible"] or status.get("reconcile") or not (status["status"] == "conflict" or
            (status["status"] == "incomplete" and status.get("reason") == "uncertain"))):
        return
    from .delivery_receipts import _actor
    root = view["root"]
    for item in status.get("findings", ()):
        if (item["finding"] not in ("conflict", "uncertain") or item.get("exclusion")
                or item.get("category") != "design" or item.get("needs_creator_decision") is not True):
            continue
        context = dict(generation=view["generation"], combination=view["combination_id"],
                       rule=delivery_preflight.RULE, issue=item, operator_round=_actor())
        key = digest([scope, context, project["revision"]])[:32]
        yield item["id"], dict(id=key, task_id="delivery-"+key, stage=delivery_preflight.ROLE, moment="preflight",
                               input_id=root["version_id"], result_id=view["combination_id"], context=context,
                               materials=[{k: root[k] for k in ("native_name","filename","version_id","sha256")}])


def _history(db, scope, view):
    """Read questions for this selection only, without any resumable session handles."""
    from .interview_memory import stage_history
    from .grill_dialogue import adoption_text

    for session in stage_history(db, scope):
        origin = session["offer"]
        if origin.get("moment") != "preflight" or origin["input_id"] != view["root_id"]:
            continue
        context = origin["context"]
        if (context["generation"] != view["generation"] or origin["result_id"] != view["combination_id"]
                or context["rule"] != delivery_preflight.RULE):
            continue
        for question in session.get("asked", ()):
            yield dict(decision=question["decision"], answer=adoption_text(question) if "answer" in question else None)


def attach(db, scope, project, view, worker):
    available = {key: guided_grill._view(db, scope, project, invitation, worker)
                 for key, invitation in offers(scope, project, view)}
    if available:
        view["issue_interviews"] = available
    history = list(_history(db, scope, view))
    if history:
        view["preflight_history"] = history
    return view


def current(db, scope, project, path, task_id, worker=None):
    from .delivery_receipts import project_view
    view = project_view(db, scope, project, *delivery_selection.current(db, scope, project, path), worker)
    return next((s for s in view.get("issue_interviews", {}).values() if s["offer"]["task_id"] == task_id), None)


def verify(db, scope, project, session):
    from .delivery_receipts import _actor
    offer = session["offer"]
    if offer["context"].get("operator_round") != _actor():
        raise ProjectError("interview_source_changed", "The original interview round has ended.")
    state = delivery_selection.active(db, scope)
    if (state["root_id"] != offer["input_id"] or state["generation"] != offer["context"]["generation"]
            or project["revision"] != session["source"]["revision"] or delivery_preflight.RULE != offer["context"]["rule"]):
        raise ProjectError("interview_source_changed", "Review only the current delivery tree.")


def evidence(db, scope, path, session):
    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    offer = session["offer"]
    live = current(db, scope, project, path, offer["task_id"])
    if not live or live["offer"] != offer:
        raise ProjectError("interview_source_changed", "Reopen the current preflight evidence.")
    issue = offer["context"]["issue"]
    refs = []
    for side in ("left", "right"):
        ref = issue[side]
        refs.append(dict(name=ref["filename"], document_id=ref["version_id"], source_id=ref["version_id"],
                         source_revision=ref["revision"], sha256=ref["sha256"], line=ref["line"],
                         excerpt=ref["excerpt"]))
    return refs, {key: issue[key] for key in ("decision", "reason", "action")}
