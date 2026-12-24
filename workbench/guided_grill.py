"""Stage-end local01-grill invitations over verified project publications (AD-6/8/9, ADR-0031/35)."""

from datetime import datetime, timezone
from hashlib import sha256
import json

from . import artifact_revisions, edition_scope, interviews, project_options
from .execution_intent import _check_request, _operation
from .paths import ProjectError


_STAGES = {
    "gds-create-game-brief": ("brief.md",),
    "gds-gdd": ("gdd.md",),
    "gds-create-narrative": ("narrative-design.md",),
    "gds-ux": ("DESIGN.md", "EXPERIENCE.md"),
}


def _offers(db, scope, project, items):
    groups = {}
    for item in items.values():
        stage = item["workflow_id"]
        if (item["native_name"] not in _STAGES.get(stage, ()) or item["publication"] != "current"
                or item.get("origin_status") == "unverified" or item["status"] == "review"):
            continue
        if stage == project_options.NARRATIVE_ID and json.loads(project["options"]).get("narrative") != "enabled":
            continue
        groups.setdefault(item["task_id"], {})[item["native_name"]] = item
    for task, group in groups.items():
        item = next(iter(group.values()))
        stage = item["workflow_id"]
        if set(group) != set(_STAGES[stage]):
            continue
        materials = [{k: group[name][k] for k in ("native_name", "filename", "version_id", "sha256")}
                     for name in _STAGES[stage]]
        key = dict(task_id=task, stage=stage, moment="stage_end", result_id=item["result_id"],
                   input_id=item["source_id"], materials=materials)
        identity = sha256(interviews.pack([*scope, key]).encode("utf-8")).hexdigest()[:32]
        yield {**key, "id": identity}


def _stage_items(db, scope, items):
    """ADR-0055. Only current publications can invite. Manual drafts inherit the same task ID."""
    if not edition_scope.scoped():
        if edition_scope.versioned(db, scope):
            raise ProjectError("interview_source_changed", "Reopen this stage in its original conversation.")
        return items
    owner = edition_scope.thread()
    heads = edition_scope.current(db, scope, items=items)
    owned = edition_scope.materials(scope, items, owner)
    return {key: item for key, item in owned.items()
            if owner and item.get("thread_id") == owner and item["publication"] == "current"
            and (item["native_name"] not in ("brief.md", "gdd.md") or key in (heads["brief"], heads["gdd"]))}


def pending(db, scope, task):
    if interviews._exists(db):
        row = db.execute("""SELECT q.value FROM interview i, json_each(i.data, '$.asked') q
                            WHERE workspace_id=? AND project_id=? AND json_extract(i.data, '$.offer.task_id')=?
                            AND json_extract(i.data, '$.status') IN ('active', 'paused')
                            AND json_extract(q.value, '$.status')='awaiting_answer' LIMIT 1""", (*scope, task)).fetchone()
        if row:
            return json.loads(row[0])["id"]


def retained_edit(db, scope, thread, child, task, point):
    """A read-only note may name a consumed answer, never a dispatchable checkpoint."""
    if not point.startswith("interview-edit:") or not interviews._exists(db):
        return False
    operation = point.removeprefix("interview-edit:")
    return db.execute(
        """SELECT 1 FROM interview_operation WHERE workspace_id=? AND project_id=? AND id=?
           AND json_extract(input, '$.action')='answer' AND json_extract(input, '$.stage_task')=?
           AND json_extract(input, '$.view_guard.thread_id')=? AND json_extract(input, '$.view_guard.child')=?
           AND json_extract(input, '$.view_guard.checkpoint')=json_extract(input, '$.question_id')
           AND json_extract(receipt, '$.operation_id')=id
           AND json_extract(receipt, '$.view_revision')=json_extract(input, '$.view_guard.revision')+1""",
        (*scope, operation, task, thread, child),
    ).fetchone() is not None


def material(db, scope, session, *, ancestry=None):
    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    source = session["source"]
    version = source["version_id"]
    items, _ = artifact_revisions.history(db, scope, project, version)
    if session["offer"].get("moment") == "mechanic":
        from .mechanic_grill import offer
        valid = session["offer"] == offer(db, scope, project, items, session["offer"]["focus"])
    elif session["offer"].get("moment") == "preflight":
        from .delivery_grill import verify
        verify(db, scope, project, session)
        item = items.get(version)
        valid = item and all(item[k] == source[k] for k in ("filename", "native_name", "sha256"))
    else:
        valid = session["offer"] in _offers(db, scope, project, _stage_items(db, scope, items))
    if source != _source(session["offer"], version, project) or not valid:
        raise ProjectError("interview_source_changed", "The original stage or its selected material changed.")
    if ancestry is not None:
        from .gds_sources import _source_id

        # A generated edit cites a design ID. A manual edit names its parent directly.
        # Never traverse a shared brief or use a common GDD to join parallel branches.
        designs = {_source_id(scope[1], "generated", key): key for key, item in items.items()
                   if item["native_name"] == "gdd.md" and item["publication"] in ("current", "manual")}
        current = items[version]
        while current and current["version_id"] not in ancestry:
            ancestry.append(current["version_id"])
            parent = current.get("parent")
            if parent:
                current = items.get(parent["version_id"])
            elif current["native_name"] == "gdd.md":
                current = items.get(designs.get(current["source_id"]))
            else:
                break
    return items[version]["markdown"]


def _view(db, scope, project, offer, worker_id=None):
    from .interview_recovery import task_state

    saved = interviews.lookup(db, scope, offer["id"])
    if saved and saved.get("offer") != offer:
        raise ProjectError("interview_changed", "Review the exact original stage before proceeding.")
    session = saved or dict(id=offer["id"], offer=offer, version=0, status="offered")
    if session.get("in_flight"):
        session["in_flight"] = task_state(db, scope, session["in_flight"]["task_id"], worker_id)
    return {**session, "project_id": scope[1], "project_revision": project["revision"]}


def views(db, scope, project, items, worker_id=None):
    from .interview_memory import stage_history

    result = {offer["task_id"]: _view(db, scope, project, offer, worker_id) for offer in _offers(db, scope, project, items)}
    for session in stage_history(db, scope):
        if session["offer"].get("moment") in ("preflight", "mechanic"):
            continue
        task = session["offer"]["task_id"]
        if session["source"]["revision"] != project["revision"]:
            reason = "project_revision_changed"
        elif task not in result and (session["status"] == "paused" or session.get("asked")):
            reason = "stage_material_unavailable"
        else:
            continue
        result[task] = {**session, "project_id": scope[1], "project_revision": project["revision"],
                        "stale_reason": reason}
    return result


def _source(offer, version, project):
    item = next((i for i in offer["materials"] if i["version_id"] == version), None)
    if not item:
        raise ProjectError("interview_source_changed", "Select a file from the original stage.")
    return {**item, "id": version, "name": item["filename"], "revision": project["revision"]}


def _references(items):
    return [{k: item[k] for k in ("version_id", "sha256", "filename")} for item in items]


def answer_context(db, scope, project, session, decisions):
    """Load only citations on this stage's own prerequisite answers, never inherited decisions."""
    from . import mention_bindings

    context = {}
    for question in session["asked"]:
        key = question.get("candidate_id")
        if question["status"] != "answered" or key not in decisions:
            continue
        operation = question["answer_operation_id"]
        row = db.execute("SELECT input, receipt FROM interview_operation WHERE workspace_id=? AND project_id=? AND id=?",
                         (*scope, operation)).fetchone()
        request, receipt = (json.loads(value) for value in row) if row else ({}, {})
        guard = request.get("view_guard", {})
        if ("answer_references" not in question and "mentions" not in guard
                and not mention_bindings.receipt(db, scope, operation)):
            continue
        if (receipt.get("id") != session["id"] or receipt.get("source") != session["source"]
                or question not in receipt.get("asked", []) or request.get("stage_task") != session["offer"]["task_id"]
                or guard.get("checkpoint") != question["id"] or not mention_bindings.matches(db, scope, operation, guard)
                or any(question[k] != decisions[key][k] for k in ("decision", "answer"))):
            raise ProjectError("interview_changed", "Review the original cited interview answer.")
        items = mention_bindings.content(db, scope, project, operation, workflow=interviews.COMMAND)
        if not items or _references(items) != question.get("answer_references"):
            raise ProjectError("artifact_changed", "Review the original interview citations.")
        context[key] = items
    return context


def _adopt(db, scope, project, session, body):
    source = session["source"]
    question = next((q for q in session["asked"] if q["status"] == "answered" and q["id"] == body["question_id"]), None)
    if (question is None or source["version_id"] != body["version_id"]
            or question["sources"][0]["document_id"] != source["version_id"]):
        raise ProjectError("interview_changed", "Select an answered question and its exact original file.")
    saved = db.execute("SELECT receipt FROM interview_operation WHERE workspace_id=? AND project_id=? AND id=?",
                       (*scope, question["answer_operation_id"])).fetchone()
    receipt = json.loads(saved["receipt"]) if saved else {}
    if receipt.get("id") != session["id"] or question not in receipt.get("asked", []):
        raise ProjectError("interview_changed", "The original answer receipt is unavailable.")
    original = material(db, scope, session)
    citation = question["sources"][0]
    if (citation["sha256"] != source["sha256"]
            or original[citation["start"]:citation["end"]] != citation["excerpt"]):
        raise ProjectError("interview_source_changed", "The cited passage changed.")
    if artifact_revisions._previous(db, scope, body["operation_id"]):
        raise ProjectError("operation_conflict", "A revision already uses this operation.")
    from .grill_dialogue import adoption_text
    content = original + f'\n\n## 访谈决定\n\n{question["decision"]}\n\n{adoption_text(question)}\n'
    revision = artifact_revisions.append_revision(db, scope, project, {
        **artifact_revisions._ref(source), "operation_id": body["operation_id"], "markdown": content,
    })["artifact"]
    return {"question_id": question["id"], "answer_operation_id": question["answer_operation_id"],
            "operation_id": body["operation_id"], "parent": revision["parent"],
            "revision": artifact_revisions._ref(revision), "saved_utc": revision["saved_utc"]}


def _change(db, scope, path, project, session, body):
    from .interview_rounds import initial
    from .projects import DEFAULT_EXECUTOR

    status, action = session["status"], body["action"]
    timestamp = datetime.now(timezone.utc).isoformat()
    updates = {}
    if action == "accept" and status in ("offered", "declined"):
        source = _source(session["offer"], body["version_id"], project)
        updates = {**initial(), "dialogue": True, "source": source, "scope": [{"kind": session["offer"]["stage"]}],
                   "executor": json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR),
                   "revision": project["revision"], "status": "active", "started_utc": timestamp}
    elif action == "decline" and status == "offered":
        updates = {"status": "declined", "started_utc": timestamp, "source": None, "scope": []}
    elif action == "defer" and status == "active" and session["offer"]["moment"] == "stage_end":
        from .interview_rounds import reply
        updates = reply(db, scope, path, session, body)
    elif action == "answer" and status == "active":
        from .interview_rounds import reply

        if not isinstance(body["answer"], str) or body["answer"].strip().casefold() in ("c", "continue", "继续"):
            raise ProjectError("invalid_request", "State a decision or pause the interview.")
        updates = reply(db, scope, path, session, body)
    elif action == "pause" and status == "active":
        updates = {"status": "paused"}
    elif action == "resume" and status == "paused":
        updates = {"status": "active"}
    elif action == "adopt" and status in (*interviews.OPEN, "completed"):
        updates = {"status": "adopted", "adoption": _adopt(db, scope, project, session, body)}
    elif action == "end" and status in (*interviews.OPEN, "completed"):
        updates = {"status": "ended"}
    else:
        raise ProjectError("interview_changed", "Return to the current question or stage invitation.")
    if action in ("pause", "resume") and session.get("in_flight"):
        # Only these two reversible transitions preserve an already registered window.
        updates["flight_version"] = session.get("flight_version", session["version"])
    return {**session, **updates, "version": session["version"] + 1, "updated_utc": timestamp}


def request(db, project, path, scope, body, worker_id):
    keys = {"name", "project_id", "stage_task"}
    if not isinstance(body["stage_task"], str):
        raise ProjectError("invalid_request", "Select an original stage task.")
    focused = body["stage_task"] == "mechanic"
    stage = not focused and not body["stage_task"].startswith("delivery-")
    if focused:
        keys.add("focus")
    reading = set(body) == keys
    if not reading:
        keys.update(("operation_id", "action", "interview_id", "revision", "version"))
        if body.get("action") == "accept":
            keys.add("version_id")
        if body.get("action") == "adopt":
            keys.update(("question_id", "version_id"))
        if body.get("action") == "defer":
            keys.add("question_id")
        if body.get("action") == "answer":
            keys.update(("question_id", "answer"))
            if "view_guard" in body:
                keys.add("view_guard")
                if "question_view" in body:
                    keys.add("question_view")
        _check_request(body, keys)
        operation = _operation(body)
        fingerprint = interviews.pack({**body, "thread_id": edition_scope.thread()}
                                      if stage and edition_scope.scoped() else body)
        if interviews._exists(db):
            row = db.execute("SELECT input, receipt FROM interview_operation WHERE workspace_id=? AND project_id=? AND id=?",
                             (*scope, operation)).fetchone()
            if row:
                if row["input"] != fingerprint:
                    raise ProjectError("operation_conflict", "This operation already belongs to another action.")
                return json.loads(row["receipt"])
    items, _ = artifact_revisions.history(db, scope, project)
    if focused and edition_scope.scoped():
        edition_scope.current(db, scope, items=items)
        owned = edition_scope.materials(scope, items, edition_scope.thread())
        if not isinstance(body["focus"], dict) or body["focus"].get("version_id") not in owned:
            raise ProjectError("interview_source_changed", "Reopen the current GDD in this conversation.")
    if focused:
        from .mechanic_grill import offer as focused_offer
        if "view_guard" in body or body.get("action") not in (None, "accept", "pause", "resume", "answer", "end"):
            raise ProjectError("invalid_request", "Use the original editor to preview mechanic changes.")
        observed = _view(db, scope, project, focused_offer(db, scope, project, items, body["focus"]), worker_id)
    elif body["stage_task"].startswith("delivery-"):
        from . import delivery_grill
        observed = delivery_grill.current(db, scope, project, path, body["stage_task"], worker_id)
        if (not observed or body["stage_task"] != observed["offer"]["task_id"]
                or "view_guard" in body or body.get("action") == "adopt"):
            raise ProjectError("interview_source_changed", "Return to preflight without modifying the selected originals.")
    else:
        publications = _stage_items(db, scope, items)
        observed = views(db, scope, project, publications, worker_id).get(body["stage_task"])
        if edition_scope.scoped():
            guard = body.get("view_guard")
            if ((isinstance(guard, dict) and guard.get("thread_id") != edition_scope.thread())
                    or not observed or observed["offer"] not in _offers(db, scope, project, publications)):
                raise ProjectError("interview_source_changed", "Review this conversation's current publication.")
    if not observed or (not reading and observed.get("stale_reason")):
        raise ProjectError("interview_source_changed", "Choose a completed, eligible stage in this project.")
    if reading:
        return observed
    offer = observed["offer"]
    current = interviews.lookup(db, scope, offer["id"]) or dict(id=offer["id"], offer=offer, status="offered", version=0)
    if (body["interview_id"] != offer["id"] or current.get("offer") != offer
            or type(body["version"]) is not int or body["version"] != current["version"]
            or type(body["revision"]) is not int or body["revision"] != project["revision"]):
        raise ProjectError("interview_changed", "Reload the original stage and interview.")
    interviews._initialize(db)
    if "question_view" in body and not current.get("dialogue"):
        raise ProjectError("interview_changed", "Review the original interview.")
    updated = _change(db, scope, path, project, current, body)
    guard = {}
    if "view_guard" in body:
        from .conversation_state import consume_child
        if not isinstance(body["view_guard"], dict):
            raise ProjectError("invalid_request", "Review the original answer composer.")
        guard = consume_child(db, scope, body["view_guard"], body["stage_task"], body["answer"],
                              answer=body["question_id"], operation=operation)
        if "mentions" in body["view_guard"]:
            from .mention_bindings import content
            question = next(q for q in updated["asked"] if q["id"] == body["question_id"])
            question["answer_references"] = _references(content(db, scope, project, operation))
    interviews.save(db, scope, updated)
    receipt = {**_view(db, scope, project, offer, worker_id), "operation_id": operation, **guard}
    db.execute("INSERT INTO interview_operation VALUES (?, ?, ?, ?, ?)", (*scope, operation, fingerprint, interviews.pack(receipt)))
    return receipt
