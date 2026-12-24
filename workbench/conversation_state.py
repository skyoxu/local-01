"""Private operator views. Recovery has no execution or dispatch path (AD-8, ADR-0031, ADR-0035)."""

import json
import re
from time import time_ns

from . import artifact_catalog, artifact_mentions, mention_bindings, artifact_revisions, gds_execution_state, guided_grill, operation_access
from . import guide_inputs, project_chat, project_chat_activity, project_chat_branch, project_chat_context
from .design_projection import _object
from .execution_intent import _ID, _TOKEN, _check_request, _json
from .gds_sources import _present
from .paths import ProjectError

ROUTE = "/api/projects/chat/view"
MODES = ("chat", "design", "research")
FIELDS = {"mode", "discussion", "right_open", "panel", "selected", "hidden", "reference", "drafts"}
DRAFT = {"slot", "child", "checkpoint", "text", "versions"}

def _invalid():
    raise ProjectError("invalid_request", "Use the saved conversation and its composer fields.")

def _check_view(view):
    if (not isinstance(view, dict) or set(view) - {"design_inputs"} != FIELDS or view["mode"] not in MODES
            or view["panel"] not in ("summary", "child")
            or any(type(view[k]) is not bool for k in ("discussion", "right_open"))
            or not isinstance(view["hidden"], list) or not isinstance(view["drafts"], list)
            or len(view["drafts"]) > 256 or len(view["hidden"]) > 256):
        _invalid()
    inputs = view.get("design_inputs", {})
    if not isinstance(inputs, dict) or not inputs.keys() <= {"brief", "draft"}:
        _invalid()
    for pin in inputs.values():
        if pin is not None and (not isinstance(pin, dict) or set(pin) != {"version_id", "sha256"}
                                or not all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in pin.values())):
            _invalid()
    seen = set()
    children = list(view["hidden"])
    for name in ("selected", "reference"):
        if view[name] is not None:
            children.append(view[name])
    for draft in view["drafts"]:
        if (not isinstance(draft, dict) or set(draft) != DRAFT or draft["slot"] not in (*MODES, "child")
                or not isinstance(draft["text"], str) or not isinstance(draft["versions"], list)
                or not all(isinstance(v, str) and len(v) == 64 for v in draft["versions"])
                or len(set(draft["versions"])) != len(draft["versions"])):
            _invalid()
        child, point = draft["child"], draft["checkpoint"]
        if draft["slot"] == "child":
            if not isinstance(child, str) or point is not None and not isinstance(point, str):
                _invalid()
            children.append(child)
        elif child is not None or point is not None:
            _invalid()
        key = draft["slot"], child, point
        if key in seen:
            _invalid()
        seen.add(key)
    if (not all(isinstance(c, str) and _TOKEN.fullmatch(c) for c in children)
            or len(set(view["hidden"])) != len(view["hidden"])
            or view["panel"] == "child" and (view["selected"] is None or view["selected"] in view["hidden"])):
        _invalid()
    try:
        _json(view).encode("utf-8")
    except UnicodeError:
        _invalid()
    return set(children)


def _validate_thread(db, scope, thread):
    # Empty string identifies the first, as yet uncreated, main conversation.
    # Null is an explicit new chat, even if the default main thread exists.
    exists = project_chat._exists(db)
    main = project_chat._main_thread(db, scope) if exists else None
    if thread is None:
        return False
    if thread == "" and main is None:
        return True
    if not exists or not isinstance(thread, str) or not _ID.fullmatch(thread):
        raise ProjectError("unknown_chat_thread", "Reopen this conversation from its project.")
    project_chat._read_thread(db, scope, thread)
    if _present(db, "navigation_item") and db.execute(
            "SELECT 1 FROM navigation_item WHERE workspace_id=? AND project_id=? AND item=? AND hidden=1",
            (*scope, thread)).fetchone():
        raise ProjectError("unknown_chat_thread", "This conversation was removed from navigation.")
    return main == thread


def _child(db, scope, thread, main, key):
    turn = None
    if thread and _present(db, "project_chat_design_context") and project_chat_context.has_turn_kind(db):
        turn = next(iter(project_chat_context._choices(db, scope, thread, key, 1)), None)
    if turn:
        task_id = turn["child_task_id"] or turn["task_id"]
        info = {k: turn[k] for k in ("title", "operation_id", "kind", "sequence")}
    elif (main and _ID.fullmatch(key) and _present(db, "executor_gds")
          and gds_execution_state.read(db, scope, key)
          and (key not in project_chat_context.child_task_ids(db, scope)
               or project_chat_activity.hidden_research(db, scope, key))):
        # The default main chat may answer a project checkpoint, never import the hidden turn.
        task_id, info = key, {"external": True}
    else:
        return None
    task = db.execute(
        "SELECT status,base_revision FROM executor_task WHERE workspace_id=? AND project_id=? AND task_id=?",
        (*scope, task_id)).fetchone()
    if not task: return None
    info.update(task_id=task_id, status=task["status"], base_revision=task["base_revision"])
    workflow = gds_execution_state.public(db, scope, task_id, task["status"])
    if workflow:
        info.update(workflow_id=workflow["workflow_id"], source_id=workflow["source_id"],
                    checkpoint=workflow["checkpoint"]["id"], step=workflow["checkpoint"]["step"])
    if task["status"] == "completed" and (point := guided_grill.pending(db, scope, task_id)):
        info.update(checkpoint=point, step="local01-grill")
    return info

def _inspect(db, project, scope, thread, main, view, prior=None):
    issues, children = [], []
    current_keys = _check_view(view)
    pins = {k: v for k, v in view.get("design_inputs", {}).items()
            if v and (prior is None or v != prior.get("design_inputs", {}).get(k))}
    if pins:
        choices = guide_inputs.choices(db, scope, project, thread=thread)
        for slot, pin in pins.items():
            if not any(pin.items() <= item.items() for item in choices[slot + "s"]):
                if prior is not None:
                    raise ProjectError("artifact_unavailable", "Reselect the exact design input.")
                issues.append("artifact_unavailable")
    keys = current_keys.copy()
    previous = (prior or {}).get("drafts", [])
    old_keys = _check_view(prior) if prior else set()
    if prior is not None:
        # Dropping a missing child's last draft is a mutation too.
        keys.update(d["child"] for d in previous if d["child"])
    if view["reference"] and (not thread or not main and (
            not _present(db, "project_chat_branch") or not project_chat_branch.allowed(db, scope, thread))):
        raise ProjectError("session_mismatch", "Reopen the main conversation to reference a child.")
    for key in sorted(keys):
        item = _child(db, scope, thread, main, key)
        if item is None or key == view["reference"] and item.get("external"):
            if prior is not None:
                old = [d for d in previous if d["child"] == key]
                current = [d for d in view["drafts"] if d["child"] == key]
                if (key not in old_keys or old != current
                        or any(view[k] == key and prior[k] != key for k in ("selected", "reference"))
                        or key in view["hidden"] and key not in prior["hidden"]
                        or view["selected"] == key and view["panel"] == "child" and prior["panel"] != "child"):
                    raise ProjectError("session_mismatch", "Only an unchanged original child draft may remain.")
            issues.append("missing_child")
            continue
        if key not in current_keys:
            continue
        children.append({"id": key, **item})
        if item["status"] == "missing_session":
            issues.append("missing_session")
    owned = {item["id"]: item for item in children}
    for draft in view["drafts"]:
        child, point = draft["child"], draft["checkpoint"]
        task = owned.get(child, {})
        if point is not None and point != task.get("checkpoint"):
            if prior is not None and draft not in previous:
                # A reply can advance the task in the very transaction that consumed its draft.
                existing = any(d["child"] == child and d["checkpoint"] == point for d in previous)
                if existing or not (gds_execution_state.former_question(db, scope, task.get("task_id"), point)
                                    or guided_grill.retained_edit(db, scope, thread, child, task.get("task_id"), point)):
                    raise ProjectError("gds_checkpoint_mismatch", "Review the original question before editing its answer.")
            issues.append("step_changed")
    references, missing = mention_bindings.inspect(db, project, scope, view, prior, artifact_revisions.history)
    issues.extend(missing)
    return dict(children=children, references=references, issues=sorted(set(issues)))

def _saved(db, identity):
    if _present(db, "conversation_view"):
        row = db.execute("""SELECT revision,view FROM conversation_view
                            WHERE workspace_id=? AND project_id=? AND subject=? AND slot=?""", identity).fetchone()
        if row:
            return row["revision"], json.loads(row["view"])
    return 0, None


def _put(db, identity, revision, view):
    db.execute("""CREATE TABLE IF NOT EXISTS conversation_view (
               workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, subject TEXT NOT NULL,
               slot TEXT NOT NULL, revision INTEGER NOT NULL, view TEXT NOT NULL,
               PRIMARY KEY(workspace_id,project_id,subject,slot))""")
    db.execute("""INSERT INTO conversation_view VALUES(?,?,?,?,?,?)
               ON CONFLICT(workspace_id,project_id,subject,slot)
               DO UPDATE SET revision=excluded.revision,view=excluded.view""", (*identity, revision, _json(view)))


def consume_child(db, scope, guard, task, text, *, answer=None, operation=None):
    """AD-8. Called after operation replay checks and inside the registration transaction."""
    if guard is None:
        return {}
    access = operation_access.participation()
    if not access or not isinstance(guard, dict) or set(guard) - {"mentions", "delivery_generation", "main_reply", "button_answer"} != {"thread_id", "revision", "child", "checkpoint"}:
        _invalid()
    thread, child, point = guard["thread_id"], guard["child"], guard["checkpoint"]
    if not isinstance(child, str) or not _TOKEN.fullmatch(child) or type(guard["revision"]) is not int:
        _invalid()
    main = _validate_thread(db, scope, thread)
    item = _child(db, scope, thread, main, child)
    if not item:
        raise ProjectError("session_mismatch", "Reopen the original child conversation.")
    if "main_reply" in guard and (guard["main_reply"] is not True or not operation or not answer
                                  or item.get("external") or item.get("step") == "local01-grill"):
        _invalid()
    owner = item["task_id"]
    if answer is None and not item.get("external"):
        # Discussions attach to the design handoff, replies to its delegated workflow.
        owner = project_chat_context._choices(db, scope, thread, child, 1)[0]["task_id"]
    if task != owner or answer is not None and point != answer or point is not None and point != item.get("checkpoint"):
        raise ProjectError("session_mismatch", "Review the original child and question before sending.")
    identity = (*scope, access.subject, thread)
    revision, view = _saved(db, identity)
    if revision != guard["revision"] or not view:
        raise ProjectError("operation_conflict", "The original child view changed.")
    # ADR-0043. A button answers this exact question without consuming the editor or its references.
    if "button_answer" in guard:
        if (guard["button_answer"] is not True or not answer or not operation or not text.strip()
                or "mentions" in guard or "delivery_generation" in guard or item.get("external")):
            _invalid()
        if item.get("step") != "local01-grill":
            point_data = json.loads(gds_execution_state.read(db, scope, task)["checkpoint"])
            if point_data.get("choices") or point_data.get("review_preview") or not point_data.get("question"):
                _invalid()
        return {"view_revision": revision}
    if answer is not None and item.get("step") != "local01-grill":
        workflow = gds_execution_state.read(db, scope, task)
        if json.loads(workflow["checkpoint"]).get("pending_reply") == text:
            if "mentions" in guard:
                raise ProjectError("artifact_changed", "Retry only the saved reply.")
            # The service already holds this exact retry. Today's draft is independent.
            return {"view_revision": revision}
    draft = next((d for d in view["drafts"] if d["slot"] == "child" and d["child"] == child
                  and d["checkpoint"] == point), None)
    if not draft and not text and "mentions" not in guard:
        return {"view_revision": revision}
    if not draft or draft["text"] != text:
        raise ProjectError("operation_conflict", "The saved child draft changed. Keep local input and refresh.")
    mention_bindings.bind(db, scope, guard, draft, operation, "child", text, task=item)
    view["drafts"].remove(draft)
    _put(db, identity, revision + 1, view)
    return {"view_revision": revision + 1}


def prepare_send(db, scope, thread, main, submission, kind, guard, filename, selection):
    """Bind the operator's observed slot before allocating any task. Legacy sends own no view."""
    if guard is None:
        return None
    access = operation_access.participation()
    if not access or not isinstance(guard, dict):
        _invalid()
    if kind == "child_chat":
        return consume_child(db, scope, guard, thread.removeprefix("child:"), submission.content.text,
                             operation=submission.operation_id)
    discussion = kind == "chat" and guard.get("discussion_slot") in ("design", "research")
    if "discussion_child" in guard and (not discussion or not isinstance(guard["discussion_child"], str)):
        _invalid()
    if set(guard) - {"mentions", "delivery_generation", "discussion_child"} != ({"thread_id", "revision", "discussion_slot"} if discussion else {"thread_id", "revision"}):
        _invalid()
    slot = thread if thread else ("" if main else None)
    if guard["thread_id"] != slot or type(guard["revision"]) is not int:
        raise ProjectError("operation_conflict", "Reopen the exact composer before sending.")
    _validate_thread(db, scope, slot)
    identity = (*scope, access.subject, "new" if slot is None else slot)
    revision, view = _saved(db, identity)
    if discussion and (view or {}).get("mode") != guard["discussion_slot"]:
        _invalid()
    slot = guard["discussion_slot"] if discussion else kind
    draft = next((d for d in (view or {}).get("drafts", []) if d["slot"] == slot), None)
    text = (draft or {}).get("text", "")
    if filename:
        label = re.compile(r"^\s*(?:文件名|filename)\s*[:：](.*)$", re.I)
        lines = text.split("\n")
        names = [match[1].strip() for line in lines if (match := label.match(line))]
        if names != [filename]:
            raise ProjectError("operation_conflict", "The original filename changed.")
        text = "\n".join(line for line in lines if not label.match(line))
    if revision != guard["revision"] or submission.content.text != text:
        raise ProjectError("operation_conflict", "The saved composer changed. Keep local input and refresh.")
    if kind == "design" and selection and "brief" in selection and "mentions" in guard:
        target = (view or {}).get("design_inputs", {}).get("draft")
        if target:
            selection = {**selection, "draft": target["version_id"]}
    mention_bindings.bind(db, scope, guard, draft, submission.operation_id, kind, text, selection=selection)
    return identity, revision, view, slot


def acknowledge(db, observed, turn, reference):
    if observed is None:
        return {}
    if turn["kind"] == "child_chat":
        return observed
    identity, revision, view, slot = observed
    if identity[-1] in ("", "new") and _present(db, "conversation_position"):
        # Preserve the original timestamp and cursor. A later choice in any
        # project must keep its priority, even when this receipt arrives late.
        thread_slot = None if identity[-1] == "new" else ""
        db.execute("""UPDATE conversation_position SET thread=?
                      WHERE workspace_id=? AND project_id=? AND subject=? AND thread IS ?""",
                   (turn["thread_id"], *identity[:3], thread_slot))
    if view is None:
        # TXT-only sends can be the first write. Reserve the same revision on
        # registration as a text send, even if its response never reaches the tab.
        view = dict(mode="chat", discussion=False, right_open=True, panel="summary",
                    selected=None, hidden=[], reference=None, drafts=[])
    view["drafts"] = [d for d in view["drafts"] if d["slot"] != slot]
    if reference and view["reference"] == reference:
        view["reference"] = None
    if identity[-1] != turn["thread_id"]:
        _put(db, identity, revision + 1, None)
        identity, revision = (*identity[:3], turn["thread_id"]), 0
    _put(db, identity, revision + 1, view)
    return {"view_revision": revision + 1}


def position(db, scope, subject):
    """Private operator metadata for restoring an existing view (AD-7, AD-8)."""
    if not subject or not _present(db, "conversation_position"):
        return None
    row = db.execute("""SELECT thread, selected_ns, cursor FROM conversation_position
                        WHERE workspace_id=? AND project_id=? AND subject=?""", (*scope, subject)).fetchone()
    if not row:
        return None
    return {"thread_id": row["thread"], "selected": str(row["selected_ns"]), "cursor": row["cursor"]}


def _remember(db, scope, thread):
    db.execute("""CREATE TABLE IF NOT EXISTS conversation_position (
                  workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, subject TEXT NOT NULL,
                  thread TEXT, selected_ns INTEGER NOT NULL, cursor INTEGER,
                  PRIMARY KEY(workspace_id,project_id,subject))""")
    db.execute("""INSERT INTO conversation_position VALUES (?,?,?,?,?,NULL)
                  ON CONFLICT(workspace_id,project_id,subject)
                  DO UPDATE SET thread=excluded.thread, selected_ns=excluded.selected_ns""",
               (*scope, operation_access.participation().subject, thread, time_ns()))


def _advance(index, body, scope):
    _check_request(body, {"name", "project_id", "root_id", "cursor"})
    cursor = body["cursor"]
    if type(cursor) is not int or not 0 <= cursor < 2**53:
        _invalid()
    with index.project_transaction(body["name"], scope[1], include_path=True) as (db, _, path):
        artifact_catalog.require_visible(index, path)
        prior = position(db, scope, operation_access.participation().subject)
        if not prior or cursor and (not _present(db, "executor_event") or not db.execute(
                "SELECT 1 FROM executor_event WHERE workspace_id=? AND project_id=? AND cursor=?",
                (*scope, cursor)).fetchone()):
            _invalid()
        if prior["cursor"] is None or cursor > prior["cursor"]:
            db.execute("""UPDATE conversation_position SET cursor=?
                          WHERE workspace_id=? AND project_id=? AND subject=?""",
                       (cursor, *scope, operation_access.participation().subject))
        return {"workspace_id": scope[0], "project_id": scope[1], "cursor": max(prior["cursor"] or 0, cursor)}


def request(handler):
    body = handler._json_object(512 * 1024, object_pairs_hook=_object)
    index = handler.server.project_index()
    required = {"name", "project_id", "root_id", "thread_id"}
    write = "view" in body
    handler._check_root_binding(index, body.get("root_id"))
    scope = index.workspace_id, body.get("project_id")
    if "cursor" in body:
        return _advance(index, body, scope)
    remember = body.get("remember") is True
    _check_request(body, required | ({"view", "revision"} | ({"settle_child"} & body.keys()) if write else {"remember"} if remember else set()),
                   set() if write or remember else {"locate_task"})
    thread = body["thread_id"]
    context = (index.project_transaction(body["name"], scope[1], include_path=True) if write or remember
               else index.project_observation(body["name"], scope[1]))
    with context as (db, project, path, *_):
        artifact_catalog.require_visible(index, path)
        main = _validate_thread(db, scope, thread)
        if remember:
            _remember(db, scope, thread)
        if "locate_task" in body:
            return {**body, "workspace_id": scope[0], "owner": artifact_mentions.locate(db, scope, thread, main, body["locate_task"])}
        identity = (*scope, operation_access.participation().subject, "new" if thread is None else thread)
        revision, view = _saved(db, identity)
        details = dict(children=[], references=[], issues=[])
        if write:
            expected = body["revision"]
            if type(expected) is not int or not 0 <= expected < 2**53 or body["view"] is None:
                _invalid()
            if expected != revision and not (expected == revision - 1 and _json(body["view"]) == _json(view)):
                raise ProjectError("operation_conflict", "A newer view was saved. Keep local input and refresh.")
            if "settle_child" in body:
                from .child_bridge import settle
                return settle(db, identity, revision, view, body, required)
            if _json(view) != _json(body["view"]):
                details = _inspect(db, project, scope, thread, main, body["view"], view or {})
                if main and body["view"]["mode"] == "design" and (view or {}).get("mode") != "design":
                    project_chat_activity.guidance(db, project, scope, entered=True)
                revision += 1
                view = body["view"]
                _put(db, identity, revision, view)
            elif view:
                details = _inspect(db, project, scope, thread, main, view)
        elif view:
            details = _inspect(db, project, scope, thread, main, view)
        # Older clients could create the first thread via a separate New Chat.
        # Expose only this operator's stranded default input, never as sendable work.
        if main and thread and not write:
            _, original = _saved(db, (*identity[:3], ""))
            if original and original["drafts"]:
                details["retained"] = original["drafts"]
        return {**{k: body[k] for k in required}, "workspace_id": scope[0], "revision": revision,
                "view": view, **details}
