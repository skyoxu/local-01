"""Optional local01-grill checkpoints for the selected delivery (AD-9/11, ADR-0031/32/35)."""

from . import delivery_preflight, delivery_selection, guided_grill
from .paths import ProjectError
from .save_evidence import digest


def offer(scope, project, view):
    status = view["preflight"]
    if not view["eligible"] or status["status"] in ("running", "passed") or status.get("reason") == "recheck":
        return
    issues = [i for i in status.get("findings", []) if i["finding"] in ("conflict", "uncertain")
              and not i.get("exclusion")]
    root = view["root"]
    context = dict(generation=view["generation"], combination=view["combination_id"], rule=delivery_preflight.RULE,
                   gaps=[dict(id=i["id"], decision=i["decision"], left=i["left"], right=i["right"])
                         for i in issues], reason=status.get("reason"))
    from .delivery_receipts import _actor
    context["operator_round"] = _actor()
    key = digest([scope, context, project["revision"]])[:32]
    return dict(id=key, task_id="delivery-" + key, stage=delivery_preflight.ROLE, moment="preflight",
                input_id=root["version_id"], result_id=view["combination_id"], context=context,
                materials=[{k: root[k] for k in ("native_name","filename","version_id","sha256")}])


def _history(db, scope, view):
    """Read questions for this selection only, without any resumable session handles."""
    from .interview_memory import stage_history

    for session in stage_history(db, scope):
        origin = session["offer"]
        if origin.get("moment") != "preflight" or origin["input_id"] != view["root_id"]:
            continue
        context = origin["context"]
        if (context["generation"] != view["generation"] or origin["result_id"] != view["combination_id"]
                or context["rule"] != delivery_preflight.RULE):
            continue
        for question in session.get("asked", ()):
            yield dict(decision=question["decision"], answer=question.get("answer"))


def attach(db, scope, project, view, worker):
    invitation = offer(scope, project, view)
    if invitation:
        view["interview"] = guided_grill._view(db, scope, project, invitation, worker)
    elif view["preflight"]["status"] == "passed":
        history = list(_history(db, scope, view))
        if history:
            view["preflight_history"] = history
    return view


def current(db, scope, project, path, worker=None):
    from .delivery_receipts import project_view
    return project_view(db, scope, project, *delivery_selection.current(db, scope, project, path), worker).get("interview")


def verify(db, scope, project, session):
    from .delivery_receipts import _actor
    offer = session["offer"]
    if offer["context"].get("operator_round") != _actor():
        raise ProjectError("interview_source_changed", "The original interview round has ended.")
    state = delivery_selection.active(db, scope)
    if (state["root_id"] != offer["input_id"] or state["generation"] != offer["context"]["generation"]
            or project["revision"] != session["source"]["revision"] or delivery_preflight.RULE != offer["context"]["rule"]):
        raise ProjectError("interview_source_changed", "Review only the current delivery tree.")


def questions(db, scope, path, session, text, candidate):
    from .stage_decisions import _citation

    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    live = current(db, scope, project, path)
    if not live or live["offer"] != session["offer"]:
        raise ProjectError("interview_source_changed", "Reopen the current preflight evidence.")
    offer = session["offer"]
    source = session["source"]
    issues = offer["context"]["gaps"]
    result = []
    for issue in issues:
        refs = []
        for side in ("left", "right"):
            ref = issue[side]
            refs.append(dict(name=ref["filename"], document_id=ref["version_id"], source_id=ref["version_id"],
                             source_revision=ref["revision"], sha256=ref["sha256"], line=ref["line"],
                             excerpt=ref["excerpt"]))
        item = candidate("stage_end", "preflight_dispute", issue["id"], refs,
                         (f'针对「{issue["decision"]}」，两处描述是否适用于同一场景？',
                          "需要说明哪条规则适用，再核对原文。", "统一两处规则", "分别说明不同适用条件"))
        item["stage_ancestry"] = [refs[0]["source_id"]]
        result.append(item)
    if not result:
        ref = _citation(source, text, "循环|loop|机制|mechanic") or _citation(source, text, r"\S")
        if ref:
            reason = offer["context"]["reason"]
            prefix = "预审尚缺核对依据。" if reason else "预审前，"
            item = candidate("stage_end", "preflight_scope", offer["result_id"], [ref],
                             (prefix + f'「{ref["excerpt"]}」与简报的玩法范围是否一致？',
                              "找出需对照的玩法约束。", "保留相同约束", "补充适用例外"))
            item["stage_ancestry"] = [source["id"]]
            result.append(item)
    return result, {"preflight": "checked"}
