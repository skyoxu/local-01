"""Resolve explicit guide choices before any native request (AD-6, AD-8, AD-9, ADR-0031/55)."""

import re

from . import brief_progress, design_drafts, gds_sources, project_options
from .paths import ProjectError
from .material_intent import verification


def choices(db, scope, project, *, thread=None, interview_worker=None):
    from .artifact_revisions import history
    from .handoff_evidence import _direction_blockers
    from .portfolio_excerpts import direction

    items, _ = history(db, scope, project)
    from .working_versions import heads
    from .edition_scope import materials, standalone
    from .gdd_editions import archived
    from .delivery_inheritance import prior
    from .artifact_mentions import _design
    active = heads(items, thread)
    external = standalone(db, scope, items)
    hidden = archived(items) if external else set()
    rows = {}
    for i in items.values():
        if i["version_id"] in hidden or (not external and i["version_id"] != active["gdd"]):
            continue
        key = i.get("design_id")
        if i["native_name"] == "gdd.md" and i["publication"] == "manual":
            key = gds_sources._source_id(scope[1], "generated", i["version_id"])
        if key:
            rows[key] = i
    drafts = []
    if rows:
        for design in gds_sources.current_design_inputs(db, scope[1], scope[0]):
            item = rows.get(design["id"])
            if not item or (external and design["revision"] != project["revision"]):
                continue
            document = gds_sources.select_design_input(db, scope[1], design["revision"], design["id"], scope[0])[0]
            brief = design_drafts.brief_lineage(db, scope, items, item, current_pair=not external,
                                               version_id=None if external else active["brief"])
            verified = bool(brief and (external or brief["version_id"] == active["brief"]))
            # AD-6/9. A suggestion or an old task is not a published branch of this draft.
            editions = {design["id"], *filter(None, (_design(scope, old) for old in prior(items, item)))}
            narrative = any(i.get("thread_id") == thread and i["native_name"] == "narrative-design.md" and i.get("source_id") in editions
                            and i["publication"] == "current" and i["status"] not in ("review", "draft")
                            and i.get("origin_status") != "unverified" for i in items.values())
            visual = direction(dict(kind="design_file", source_id=design["id"], revision=design["revision"],
                                    name=document.name, sha256=document.sha256, text=document.text))
            missing = sorted({"loop", "mechanics", "experience"} - design_drafts.evidence(document.text).keys())
            status = "needs_brief" if not verified else "needs_content" if missing else "ready"
            drafts.append({"stage_status": status, "missing_fields": missing,
                           "direction_ready": not _direction_blockers(visual, None), "narrative_ready": narrative,
                           "source_id": design["id"], "source_revision": design["revision"],
                           "version_id": item["version_id"], "filename": item["filename"],
                           "sha256": document.sha256, "brief_verified": verified,
                           "ready": status == "ready"})
    result = {"briefs": [gds_sources.brief_reference(i) for i in gds_sources.brief_choices(items)
                         if external or i["version_id"] == active["brief"]], "drafts": drafts}
    if interview_worker is not None:
        from .guided_grill import views
        if external:
            result["interviews"] = views(db, scope, project, items, interview_worker)
        else:
            owned = materials(scope, items, thread)
            tasks = {i["task_id"] for i in owned.values() if i.get("thread_id") == thread and i["task_id"]}
            result["interviews"] = {k: v for k, v in views(db, scope, project, owned, interview_worker).items()
                                    if k in tasks}
        result["original_gdd"] = True
    return result


def selection(body, kind):
    if "design_selection" not in body:
        return None
    item = body["design_selection"]
    allowed = ({"brief"}, {"brief", "replace_gdd"}, {"replace_brief"}, {"original_gdd"}, {"original_gdd", "replace_brief"},
               {"draft"}, {"draft", "delivery_brief"})
    if (kind != "design" or not isinstance(item, dict) or item.keys() not in allowed
            or any(not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v)
                   for k, v in item.items() if k != "original_gdd")):
        raise ProjectError("invalid_request", "Choose a design input in the design workflow.")
    if "original_gdd" in item:
        from .execution_intent import _operation
        return {**item, "original_gdd": _operation({"operation_id": item["original_gdd"]})}
    return item


def creator_request(db, project, scope, submission, selected):
    """Only the creator's explicit narrative start can opt in. A prior decline requires the reopen control."""
    text = submission.content.text.strip()
    if verification(text) or (selected and "draft" not in selected) or _target(text, False) != project_options.NARRATIVE_ID:
        return project
    project_options.require_workflow(project, project_options.NARRATIVE_ID)
    choice = project_options.choices(db, project, scope)["choices"]["narrative"]
    if choice["choice"] == "undecided":
        project_options.decide(db, project, scope, "narrative", "reopen", submission.operation_id, choice["generation"])
        return db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    return project


def creates_gdd(text):
    """Resolve the object of the request before descriptive branch terms (mirrored by guideCreatesGDD)."""
    if re.search(r"头脑风暴|创意发散|brainstorm|核验|验证|validate|prd", text, re.I):
        return False
    target = re.search(r"设计稿|设计文档|gdd", text, re.I)
    if not target:
        return False
    branch = re.search(r"叙事|视觉|交互|\bnarrative\b|\bux\b", text, re.I)
    if not branch:
        return True
    prefix = text[:target.start()].strip()
    # ADR-0031. A later sentence about a branch does not change the requested document.
    if (target.end() <= branch.start() and re.search(r"[。！？.!?;；\n]", text[target.end():branch.start()])
            and re.search(r"(?:^|简报|[，,。；;！!?\n])\s*(?:请|帮我|请帮我)?(?:新建|创建|生成|编写|制作|起草|撰写)(?:一份|一个)?(?:[\u4e00-\u9fff]{1,12})的$", prefix)):
        return True
    return bool(re.search(r"(?:新建|创建|生成|编写|制作|修改|完善|create|draft|write|generate)\s*(?:一份|一个|a|the)?$", prefix, re.I)
                or (branch.start() < target.start() and not re.search(
                    r"(?:基于|根据|参考|针对|使用|围绕|for|from|based on|using)\s*(?:这份|该|the|a)?$", prefix, re.I)
                    and re.search(r"包含|包括|带有|加入|含有|涵盖|with|including|containing|的\s*$", prefix, re.I)))


def _target(text, guided):
    if brief_progress.declines_design(text):
        raise ProjectError("design_target_required", "Discuss the idea or explicitly select a design task.")
    target = brief_progress.routes(text) if guided else None
    if not guided and brief_progress.creates_brief(text):
        return brief_progress.ID
    if not target and creates_gdd(text):
        target = "gds-gdd"
    if not target and not re.search(r"核验原文|validate|\bprd\b|头脑风暴|brainstorm", text, re.I):
        story = bool(re.search(r"叙事|\bnarrative\b", text, re.I))
        ux = bool(re.search(r"视觉|交互|\bux\b", text, re.I))
        if story and re.search(r"不要|不做|拒绝|取消|不需要|\b(?:no|without|decline|cancel|skip|not)\b", text, re.I):
            raise ProjectError("design_target_required", "Use the narrative decision control or discuss the draft.")
        if story and ux:
            raise ProjectError("design_target_required", "Choose one branch for this request.")
        if story or ux:
            target = project_options.NARRATIVE_ID if story else "gds-ux"
    return target


def public_check(text, selected=None):
    if brief_progress.declines_design(text) or not verification(text):
        return False
    writing = re.search(r"(?:新建|创建|生成|编写|制作|整理|起草|撰写|写入|修改|更新|完善|改写|写)"
                        r"[^，。！？,;；!?\n]*(?:简报|设计稿|设计文档|叙事|视觉|交互|GDD|UX|PRD)|"
                        r"\b(?:create|draft|write|generate|prepare|revise|update|edit)\b"
                        r"[^,;.!?\n]*\b(?:brief|gdd|ux|narrative|prd)\b", text, re.I)
    if selected or writing:
        raise ProjectError("design_target_required", "Separate public verification from a design file change.")
    return True


def _delivery_branch(db, scope, project, selected, thread):
    if not selected or "delivery_brief" not in selected:
        return
    from . import artifact_revisions, delivery_tree, working_versions
    items, _ = artifact_revisions.history(db, scope, project)
    from .edition_scope import standalone
    if standalone(db, scope, items):
        from .delivery_selection import active
        state = active(db, scope)
        pin = state["pins"].get("brief")
        root = delivery_tree.roots(scope, items).get(state["root_id"])
        if (not root or state["root_id"] != selected["draft"] or not pin
                or pin["id"] != selected["delivery_brief"]
                or delivery_tree.brief_choices(db, scope, items, root).get(pin["id"]) != pin):
            raise ProjectError("design_draft_changed", "Recheck the standalone delivery selection.")
        return
    head = working_versions.heads(items, thread)
    root = delivery_tree.roots(scope, items).get(head["gdd"])
    if (not root or head["gdd"] != selected["draft"] or head["brief"] != selected["delivery_brief"]
            or head["brief"] not in delivery_tree.brief_choices(db, scope, items, root)):
        raise ProjectError("design_draft_changed", "Recheck the selected delivery draft and brief.")


def prepare(db, scope, turn, context, guided, selected):
    thread = turn["thread_id"] if "thread_id" in turn.keys() else None
    if selected and "original_gdd" in selected:
        from .original_gdd import first_source
        if _target(turn["text"], guided) != brief_progress.ID:
            raise ProjectError("design_target_required", "Use original draft analysis only for a brief.")
        context["guide"] = {"target": brief_progress.ID, "selection": selected}
        context["accepted_heads"] = _accept(db, scope, thread, brief_progress.ID, selected)
        context["original_gdd_analysis"] = first_source(db, scope, turn, selected["original_gdd"])
        return
    if public_check(turn["text"], selected):
        context["guide"] = {"verify_public": True}
        return
    target = _target(turn["text"], guided)
    if guided or target:
        context["guide"] = {"target": target}
    if selected:
        if not (target == "gds-gdd" and "brief" in selected or target in design_drafts.BRANCHES and "draft" in selected
                or target == brief_progress.ID and "replace_brief" in selected):
            raise ProjectError("design_target_required", "Select a brief only when requesting a GDD.")
        context["guide"]["selection"] = selected
    if target in (brief_progress.ID, "gds-gdd"):
        context["accepted_heads"] = _accept(db, scope, thread, target, selected)
    elif target is None:
        # The model may propose generation later. Do not turn an unguided request into guided mode.
        context["accepted_heads"] = _heads(db, scope, thread)
    if target == "gds-gdd":
        context["guide"]["gdd_brief"] = _brief(db, scope, thread, (selected or {}).get("brief"))
    elif target in design_drafts.BRANCHES:
        project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
        project_options.require_workflow(project, target)
        _delivery_branch(db, scope, project, selected, thread)
        drafts = choices(db, scope, project, thread=thread)["drafts"]
        if selected:
            drafts = [d for d in drafts if d["version_id"] == selected["draft"]]
        if len(drafts) != 1:
            raise ProjectError("design_draft_required", "Select the exact GDD version for this branch.")
        if not drafts[0]["brief_verified"]:
            raise ProjectError("gdd_brief_required", "Verify a brief for the selected GDD before creating a branch.")
        if not drafts[0]["ready"]:
            raise ProjectError("design_draft_incomplete", "Save the core loop, primary mechanics and target experience.")
        # Presentation state does not change a saved delegation's identity.
        context["guide"]["draft"] = {k: v for k, v in drafts[0].items() if k not in ("stage_status", "missing_fields")}


def matches(db, scope, turn, selected):
    from .project_chat_context import read

    if "kind" not in turn.keys() or turn["kind"] != "design":
        return selected is None
    saved = read(db, scope, turn["task_id"]) or {}
    return saved.get("guide", {}).get("selection") == selected


def _heads(db, scope, thread):
    from .edition_scope import bind, current
    with bind(thread):
        active = current(db, scope)
    return {key: active[key] for key in ("brief", "gdd")}


def _accept(db, scope, thread, target, selected):
    heads = _heads(db, scope, thread)
    if target == brief_progress.ID and heads["gdd"]:
        raise ProjectError("brief_locked", "A GDD already locks this conversation's brief.")
    kind = "brief" if target == brief_progress.ID else "gdd"
    if heads[kind] != (selected or {}).get("replace_" + kind):
        raise ProjectError("design_draft_changed", "Reopen the current document before regenerating it.")
    return heads


def _external(db, scope):
    # ADR-0055. Standalone import tools have no Studio thread. Never infer one from an imported file.
    from . import artifact_revisions, edition_scope, operation_access
    if operation_access.browser_action():
        return False
    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    items, _ = artifact_revisions.history(db, scope, project)
    return edition_scope.standalone(db, scope, items)


def _brief(db, scope, thread, supplied=None):
    if _external(db, scope):
        return gds_sources.select_brief(db, scope, supplied)[0]
    from .edition_scope import bind, current
    with bind(thread):
        key = current(db, scope)["brief"]
    if supplied is not None and supplied != key:
        raise ProjectError("gdd_brief_changed", "Use this conversation's current brief.")
    if not key:
        raise ProjectError("gdd_brief_required", "Prepare a brief in this conversation before creating a GDD.")
    return gds_sources.select_brief(db, scope, key)[0]


def verify_saved(db, scope, turn, guide):
    """A pending design request cannot use a superseded input after editing or restoring."""
    thread = turn["thread_id"]
    if guide.get("target") in (brief_progress.ID, "gds-gdd"):
        _accept(db, scope, thread, guide["target"], guide.get("selection"))
    if guide.get("gdd_brief") and _brief(db, scope, thread, guide["gdd_brief"]["version_id"]) != guide["gdd_brief"]:
        raise ProjectError("gdd_brief_changed", "The brief changed since this request.")
    if guide.get("draft") and not _external(db, scope):
        from .edition_scope import bind, current
        with bind(thread):
            if current(db, scope)["gdd"] != guide["draft"]["version_id"]:
                raise ProjectError("design_draft_changed", "Open this conversation's current GDD.")


def delegated_brief(db, scope, main_task_id, request):
    from .project_chat_context import read

    context = read(db, scope, main_task_id)
    if context is None:
        return
    from .artifact_catalog import _origins
    from .edition_scope import source_id
    thread = _origins(db, scope).get(main_task_id)
    guide = context.get("guide", {})
    verify_saved(db, scope, {"thread_id": thread}, guide)
    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    if request.source_id and not _external(db, scope) and request.source_id != source_id(db, scope, project, thread):
        raise ProjectError("design_draft_changed", "Choose this conversation's current GDD.")
    if request.id in (brief_progress.ID, "gds-gdd") and request.mode != "validate" and request.id != guide.get("target"):
        active = _accept(db, scope, thread, request.id, guide.get("selection"))
        if context.get("accepted_heads") != active:
            raise ProjectError("design_draft_changed", "The working version changed before delegation.")
    if request.id == "gds-gdd" and request.mode != "validate" and not guide.get("gdd_brief"):
        return _brief(db, scope, thread)["version_id"]
    if guide.get("draft"):
        if request.id != guide["target"] or request.source_id != guide["draft"]["source_id"]:
            raise ProjectError("design_draft_changed", "The branch proposal differs from the chosen GDD.")
        draft = guide["draft"]
        project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
        _delivery_branch(db, scope, project, guide.get("selection"), thread)
        # Progress may change while a parallel branch is waiting for delegation.
        def identity(item):
            return {key: value for key, value in item.items() if key not in ("narrative_ready", "direction_ready", "stage_status", "missing_fields")}

        if not any(identity(draft) == identity(item) for item in choices(db, scope, project, thread=thread)["drafts"]):
            raise ProjectError("design_draft_changed", "The selected GDD has changed since the request.")
    if guide.get("gdd_brief"):
        if request.id != "gds-gdd" or request.mode == "validate" or request.source_id:
            raise ProjectError("design_target_required", "The design proposal differs from the chosen task.")
        return guide["gdd_brief"]["version_id"]


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_design_context (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, main_task_id TEXT NOT NULL,
           child_task_id TEXT, context TEXT NOT NULL, PRIMARY KEY (workspace_id, project_id, main_task_id),
           UNIQUE (workspace_id, project_id, child_task_id))"""
    )


def initialize_references(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_chat_reference (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           requested_operation TEXT, snapshot TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, operation_id))"""
    )
