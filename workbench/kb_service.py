"""ADR-0031/35/53. Operator-only reference reads over a saved working GDD."""

import json
import re
from uuid import uuid4

from .design_projection import _object
from .execution_intent import _check_request
from .paths import ProjectError


COMMAND = "kb-review"
ROUTE = "/api/kb/review"
SCOPE = "/api/kb/scope"
_ACTIONS = ("review", "open", "visual", "visual-open", "group", "graph")
_REF = re.compile(r"[a-z0-9][a-z0-9._-]*@[0-9]+\.[0-9]+\.[0-9]+")
_MATERIAL = re.compile(r"(?:gdi|glb|ogm|genres|a2z):[a-zA-Z0-9@_./-]+")
_FIELDS = {"name", "project_id", "revision", "request_id", "focus", "action"}


def _invalid():
    raise ProjectError("invalid_request", "Select a saved detail and a known reference action.")


def command_scope(index, body):
    # A normal project open can initialize a recoverable project. This read must never do so.
    if set(body) != {"name"} or not isinstance(body["name"], str):
        _invalid()
    with index.project_observation(body["name"]) as (_, row, path, identity):
        return dict(name=path.name, project_id=identity, revision=row["revision"], workspace_id=index.workspace_id)


def _validate(body):
    action = body.get("action")
    if action not in _ACTIONS:
        _invalid()
    opening = action in ("open", "visual-open")
    options = {"text"} if action == "visual" else {"offset"} if action == "graph" else set()
    _check_request(body, _FIELDS | ({"key"} if opening else set()), options)
    if "offset" in body and (type(body["offset"]) is not int or body["offset"] < 0):
        _invalid()
    if (not isinstance(body["request_id"], str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", body["request_id"])
            or type(body["revision"]) is not int or not isinstance(body["focus"], dict)
            or not isinstance(body["focus"].get("version_id"), str)):
        _invalid()
    if opening:
        key = body["key"]
        if (not isinstance(key, str) or len(key) > 512 or ".." in key or "//" in key
                or not (_REF.fullmatch(key) or action == "open" and _MATERIAL.fullmatch(key))):
            _invalid()
    if "text" in body and (not isinstance(body["text"], str) or not body["text"].strip()
                           or len(body["text"]) > 1024 or not body["text"].isprintable()):
        _invalid()


def _line(store, body):
    from . import artifact_catalog, artifact_revisions, gdd_editions, mechanic_grill
    with store.index.project_observation(store.name, store.project_id) as (db, project, path, _):
        artifact_catalog.require_visible(store.index, path)
        if body["revision"] != project["revision"]:
            raise ProjectError("invalid_revision", "Reopen the selected project revision.")
        items, _ = artifact_revisions.history(db, store.scope, project)
        selected = body["focus"]["version_id"]
        if gdd_editions.editions(items).get(selected, (None, None))[1] != selected:
            raise ProjectError("artifact_changed", "Open the current working GDD.")
        return mechanic_grill.verified_line(db, store.scope, items, body["focus"],
                                            grouped=body["action"]=="group", graph=body["action"]=="graph")


def request(store, body):
    from . import kb_reader, kb_review, operation_access
    _validate(body)
    operation_access.check_write()
    quote, excerpts = _line(store, body)
    action = body["action"]
    if action == "graph":
        from . import kb_graph
        result = kb_graph.lookup(excerpts, body.get("offset", 0))
    elif action == "group":
        from . import kb_capabilities
        result = kb_capabilities.lookup(excerpts)
    elif action == "review":
        result = kb_review.review(quote, kb_reader.gdd, excerpts)
    elif action == "open":
        result = kb_reader.gdd(dict(id=body["request_id"], command="open", key=body["key"]))
    elif action == "visual":
        result = kb_reader.v1(text=body.get("text", quote))
    else:
        result = kb_reader.v1(ref=body["key"])
    # Neither a project transaction nor the round lock spans a reader call.
    if (quote, excerpts) != _line(store, body):
        raise ProjectError("artifact_changed", "The selected line or extraction changed.")
    operation_access.check_write()
    return dict(**body, workspace_id=store.workspace_id, quote=quote, result=result)


def add_command(commands):
    parser = commands.add_parser(COMMAND, help="Compare a saved verified mechanic with offline references.")
    parser.add_argument("name")
    parser.add_argument("--focus-json", required=True, help="Version, hash, result, group, fact, kind and line.")
    parser.add_argument("--action", choices=_ACTIONS, default="review")
    parser.add_argument("--key", help="Pinned reference for open or visual-open.")
    parser.add_argument("--text", help="Optional search text for visual.")


def run(instance, args):
    try:
        focus = json.loads(args.focus_json, object_pairs_hook=_object)
    except (ValueError, RecursionError):
        _invalid()
    scope = instance.request("POST", SCOPE, dict(name=args.name))
    if scope.pop("workspace_id") != instance.workspace_id or scope["name"].casefold() != args.name.casefold():
        _invalid()
    body = dict(**scope, action=args.action, request_id=uuid4().hex, focus=focus)
    for field in ("key", "text"):
        if getattr(args, field) is not None:
            body[field] = getattr(args, field)
    _validate(body)
    reply = instance.request("POST", ROUTE, body, timeout=30)
    if (reply.get("workspace_id") != instance.workspace_id or any(reply.get(k) != v for k, v in body.items())
            or not isinstance(reply.get("quote"), str) or not isinstance(reply.get("result"), dict)):
        raise ProjectError("artifact_changed", "The reply does not match this project and mechanic.")
    return reply
