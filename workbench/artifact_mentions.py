"""Service-owned, read-only reference choices (AD-6, AD-8, AD-9, ADR-0031, ADR-0035)."""

from hashlib import sha256
import json

from . import artifact_catalog, artifact_lineage, artifact_revisions, design_drafts, guide_inputs, gds_sources
from . import gds_execution_state, guided_grill, material_fetch
from .execution_intent import _check_request, _json
from .paths import ProjectError


ROUTE = "/api/projects/artifacts/mentions"
RESEARCH = "gds-domain-research"
BRIEF = "gds-create-game-brief"
GDD = "gds-gdd"
DISCUSS = "gds-brainstorm-game"
INTERVIEW = "local01-grill"
PUBLIC_CHECK = "public-check"


def metadata(item):
    return {k: item.get(k) for k in ("version_id", "filename", "sha256", "workflow_id", "native_name",
                                     "task_id", "thread_id", "base_revision", "publication")}


def public_links(scope, reports):
    # A selected, verified URL may be cited. No file text, private names or project IDs enter public research.
    result = {}
    for links in reports.values():
        for link in links:
            key = sha256(_json(["public-url", *scope, link]).encode()).hexdigest()
            result[key] = dict(version_id=key, sha256=sha256(link.encode()).hexdigest(), filename=link,
                               workflow_id=RESEARCH, native_name="public-url", publication="citation")
    return result


def catalog(db, scope, project):
    reports = {}
    items, _ = artifact_revisions.history(db, scope, project, reports=reports)
    return items, public_links(scope, reports)


def _design(scope, item):
    if item["native_name"] == "gdd.md" and item["publication"] == "manual":
        return gds_sources._source_id(scope[1], "generated", item["version_id"])
    return item.get("design_id")


def _adopted_narratives(db, scope, items, source, published):
    """AD-6/9. A verified interview draft is context, never a delivery candidate."""
    from .interview_memory import stage_history

    for session in stage_history(db, scope):
        offer = session["offer"]
        if (session["status"] != "adopted" or offer.get("moment") != "stage_end"
                or offer.get("stage") != "gds-create-narrative" or offer.get("input_id") != source):
            continue
        receipt = session.get("adoption") or {}
        reference = receipt.get("revision") or {}
        item = items.get(reference.get("version_id"))
        parent = items.get(session["source"]["id"])
        if (item and parent and parent["version_id"] in published and parent["source_id"] == source
                and parent["result_id"] == offer["result_id"] and parent["task_id"] == offer["task_id"]
                and parent["native_name"] == "narrative-design.md" and parent["publication"] == "current"
                and item["publication"] == "manual" and item["source_id"] == source
                and item["operation_id"] == receipt.get("operation_id")
                and artifact_revisions._ref(item) == reference
                and item["parent"] == receipt.get("parent") == artifact_revisions._ref(parent)):
            yield item["version_id"]


def tree(db, scope, items, source, stage):
    root = next((i for i in items.values() if source and _design(scope, i) == source), None)
    if not root:
        return set()
    group = root["result_id"]
    selected = {root["version_id"]}
    if group:
        selected.update(k for k, i in items.items() if i["result_id"] == group)
    brief = design_drafts.brief_lineage(db, scope, items, root)
    if brief:
        selected.add(brief["version_id"])
    if stage in design_drafts.BRANCHES or stage == "mechanics":
        if stage in design_drafts.BRANCHES:
            selected.update(k for k, i in items.items() if i["source_id"] == source and i["workflow_id"] == stage
                            and i["publication"] == "current" and i["status"] != "review")
            if stage == "gds-create-narrative":
                selected.update(_adopted_narratives(db, scope, items, source, selected))
        if gds_sources._present(db, "artifact_reuse"):
            for row in db.execute("SELECT * FROM artifact_reuse WHERE workspace_id=? AND project_id=? AND target_id=?",
                                  (*scope, root["version_id"])):
                try:
                    link = artifact_lineage._check_link(scope, items, row)
                except ProjectError:
                    continue
                selected.add(link["source"]["version_id"])
        original = items.get((brief or {}).get("version_id"))
        if original and original["publication"] == "current":
            for task, result, _, _ in artifact_catalog.verified_groups(db, scope):
                if task["task_id"] == original["task_id"] and result:
                    selected.update(s["version_id"] for s in result["lineage"]["sources"]
                                    if s.get("native_name") == "domain-research.md")
    return selected


def delivery(items, members):
    """Only verified members supplied by the delivery service. Never interpret composer input as membership."""
    return [metadata(artifact_lineage._selection(items, member)) for member in members]


def _chosen(choices, key, pins):
    rows = choices[key + "s"]
    pin = pins.get(key)
    if pin:
        rows = [r for r in rows if r["version_id"] == pin]
    return rows[0] if len(rows) == 1 else {}


def purpose(db, scope, project, slot, text, pins, task, point, *, sending=False, thread=None):
    if slot == "research":
        return RESEARCH, None, None
    if slot == "chat":
        return DISCUSS, None, None
    if slot == "child":
        if not task or point is not None and point != task.get("checkpoint"):
            raise ProjectError("session_mismatch", "Review the original task before choosing a reference.")
        if point and task.get("step") == INTERVIEW:
            return INTERVIEW, task["task_id"], None
        stage = task.get("workflow_id")
        if task.get("kind") == "research":
            stage = RESEARCH
        if not stage:
            return None, None, None
        row = gds_execution_state.read(db, scope, task["task_id"])
        if not row or row["workflow_id"] != stage:
            return None, None, None
        pinned = json.loads(row["checkpoint"]).get("gdd_brief", {}).get("version_id")
        return stage, row["source_id"], pinned
    if slot != "design":
        raise ProjectError("invalid_request", "Select the intended composer.")
    try:
        if guide_inputs.public_check(text, pins if sending else None):
            return PUBLIC_CHECK, None, None
    except ProjectError:
        if sending:
            raise
        return None, None, None
    try:
        stage = guide_inputs._target(text, True)
    except ProjectError:
        if sending:
            raise
        # Before an intent is entered the design composer is a discussion. Recheck the actual intent on send.
        return DISCUSS, None, None
    if stage == GDD or stage in design_drafts.BRANCHES:
        from .edition_scope import scoped
        choices = guide_inputs.choices(db, scope, project, thread=thread if scoped() else None)
        if stage == GDD:
            brief = _chosen(choices, "brief", pins).get("version_id")
            draft = _chosen(choices, "draft", pins) if pins.get("draft") else {}
            return stage, draft.get("source_id") if brief else None, brief
        root = _chosen(choices, "draft", pins)
        return stage, root.get("source_id") if root.get("ready") else None, None
    return stage, None, None


def eligible(db, scope, project, materials, use, *, child=None):
    from . import delivery_selection

    if use[0] in (RESEARCH, PUBLIC_CHECK):
        return _eligible(db, scope, project, materials, use[:3])
    state = delivery_selection.active(db, scope)
    if len(use) > 3 and (state["root_id"], state["generation"]) != tuple(use[3:]):
        raise ProjectError("artifact_changed", "The delivery selection changed. Reselect references.")
    from . import edition_scope
    if edition_scope.scoped():
        owned = edition_scope.materials(scope, materials[0], edition_scope.thread())
        regular = _eligible(db, scope, project, materials, use[:3])
        if child and use[0] == GDD and use[2] in regular and not regular[use[2]].get("thread_id"):
            # The standalone checkpoint may cite its own immutable input only. No ownership transfer.
            from .conversation_state import _child, _validate_thread
            owner = edition_scope.thread()
            task = _child(db, scope, owner, _validate_thread(db, scope, owner), child)
            if task and task.get("external") and task.get("workflow_id") == GDD:
                row = gds_execution_state.read(db, scope, task["task_id"])
                point = json.loads(row["checkpoint"])
                gds_execution_state.verify_dispatch(db, scope, row, point)
                if point.get("gdd_brief") == gds_sources.brief_reference(regular[use[2]]):
                    owned[use[2]] = regular[use[2]]
        return {k: v for k, v in regular.items() if k in owned}
    if "snapshot_id" in state["pins"]:
        from .delivery_frozen import references
        frozen = references(db, scope, state["pins"]["snapshot_id"])
        if use[0] == DISCUSS:
            return frozen
        allowed = _eligible(db, scope, project, materials, use[:3])
        return {key: item for key, item in frozen.items() if key in allowed}
    regular = _eligible(db, scope, project, materials, use[:3])
    if not state["root_id"]:
        return regular
    tree = delivery_selection.references(db, scope, project, materials[0], state)
    return {key: item for key, item in regular.items() if key in tree}


def _eligible(db, scope, project, materials, use):
    items, public = materials
    stage, source, brief = use
    if stage == PUBLIC_CHECK:
        allowed = {}
        for key, entry in public.items():
            try:
                material_fetch.target(entry["filename"], read=True)
            except ProjectError:
                continue
            allowed[key] = entry
        return allowed
    if stage == RESEARCH:
        return public
    if stage == DISCUSS:
        return items
    allowed = set()
    if stage in (BRIEF, GDD):
        allowed.update(k for k, i in items.items() if artifact_lineage._material(i, items)
                       and (stage == BRIEF or i["native_name"] == "domain-research.md" or k == brief))
    if stage == BRIEF:
        allowed.update(k for k, i in items.items() if i["publication"] == "original" and i["workflow_id"] == "intake")
    if stage in design_drafts.BRANCHES or stage in (GDD, "mechanics"):
        members = tree(db, scope, items, source, stage)
        if stage == GDD:
            # A reference does not make an edit request or add a second brief.
            if not brief or brief in members:
                allowed.update(k for k in members if items[k]["native_name"] in ("gdd.md", "decision-log.md")
                               or _design(scope, items[k]) == source)
        else:
            allowed.update(members)
    if stage == INTERVIEW:
        session = guided_grill.views(db, scope, project, items).get(source, {})
        if session.get("source") and not session.get("stale_reason"):
            selected = session["source"]["version_id"]
            allowed.add(selected)
            group = items[selected]["result_id"]
            allowed.update(k for k, i in items.items() if group and i["result_id"] == group and i["native_name"] == "decision-log.md")
            # verified_groups checks the report's exact inputs, checklist findings and rendered text.
            design = items[selected].get("design_id")
            if design:
                from .gds_validation import REPORT
                allowed.update(k for k, i in items.items() if i["native_name"] == REPORT and i["source_id"] == design
                               and i["publication"] == "current" and i["status"] != "review"
                               and i.get("origin_status") != "unverified")
    return {k: i for k, i in items.items() if k in allowed}


def check_generation(db, scope, request):
    # A second window can leave delivery mode while this page still displays a restricted tree.
    if "delivery_generation" in request:
        from .delivery_selection import active
        seen = request["delivery_generation"]
        if type(seen) is not int or active(db, scope)["generation"] != seen:
            raise ProjectError("artifact_changed", "Refresh delivery selection before choosing references.")


def options_for(db, scope, project, use, *, child=None):
    from .delivery_selection import active
    frozen = use[0] == DISCUSS and "snapshot_id" in active(db, scope)["pins"]
    return eligible(db, scope, project, None if frozen else catalog(db, scope, project), use, child=child)


def query(store, body):
    from . import conversation_state, operation_access

    _check_request(body, {"name", "project_id", "slot", "thread_id", "text", "child", "checkpoint", "pins"},
                   {"delivery_generation"})
    operation_access.check_write()
    slot, child, point, pins = (body[k] for k in ("slot", "child", "checkpoint", "pins"))
    if (not isinstance(body["text"], str) or not isinstance(pins, dict) or not pins.keys() <= {"brief", "draft"}
            or not all(isinstance(x, str) for x in pins.values())
            or (slot == "child" and not isinstance(child, str))
            or slot != "child" and (child is not None or point is not None)):
        raise ProjectError("invalid_request", "Choose an original composer.")
    with store.index.project_observation(store.name, store.project_id) as (db, project, path, _):
        artifact_catalog.require_visible(store.index, path)
        thread = body["thread_id"]
        main = conversation_state._validate_thread(db, store.scope, thread)
        task = conversation_state._child(db, store.scope, thread, main, child) if child else None
        from .edition_scope import references
        with references(db, store.scope, body):
            check_generation(db, store.scope, body)
            use = purpose(db, store.scope, project, slot, body["text"], pins, task, point, thread=thread)
            options = options_for(db, store.scope, project, use, child=child)
        return {"workspace_id": store.workspace_id, "project_id": store.project_id,
                "artifacts": [metadata(i) for i in options.values()]}


def locate(db, scope, thread, main, task):
    from .conversation_state import _child, _invalid
    from .execution_intent import _ID
    from . import project_chat_context

    if not isinstance(task, str) or not _ID.fullmatch(task):
        _invalid()
    key = task
    if thread and gds_sources._present(db, "project_chat_design_context") and project_chat_context.has_turn_kind(db):
        owner = db.execute("""SELECT t.operation_id FROM project_chat_turn t
            LEFT JOIN project_chat_design_context d ON t.workspace_id=d.workspace_id AND
                t.project_id=d.project_id AND t.task_id=d.main_task_id
            WHERE t.workspace_id=? AND t.project_id=? AND t.thread_id=? AND
                ((t.kind='research' AND t.task_id=?) OR (t.kind='design' AND d.child_task_id=?))""",
                           (*scope, thread, task, task)).fetchone()
        if owner:
            key = owner["operation_id"]
    child = _child(db, scope, thread, main, key)
    if not child or child["task_id"] != task:
        raise ProjectError("session_mismatch", "Open this task from its original conversation.")
    return {"id": key, **child}
