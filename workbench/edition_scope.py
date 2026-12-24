"""Propagate the requested edition into its transaction and its scheduled work (ADR-0055)."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

from .paths import ProjectError


# An empty composer (None or "") is distinct from a standalone command with no conversation.
STANDALONE = object()
_thread = ContextVar("working_version", default=STANDALONE)


def thread():
    return _thread.get()


def scoped():
    return thread() is not STANDALONE


@contextmanager
def bind(value):
    if value is not None and not isinstance(value, str):
        raise ProjectError("unknown_chat_thread", "Open a saved main conversation.")
    token = _thread.set(value)
    try:
        yield
    finally:
        _thread.reset(token)


def dispatch(method):
    """The native worker pool propagates the same context with copy_context()."""
    @wraps(method)
    def call(runtime, route, index, body):
        from . import delivery_selection, delivery_owner, delivery_preflight, interviews
        from . import rule_checks, gdd_focus, evidence_runtime, mechanics
        review = delivery_selection.ROUTES | delivery_owner.ROUTES | {delivery_preflight.ROUTE}
        evidence = {rule_checks.CHECK_ROUTE, rule_checks.CHECK_VIEW_ROUTE, rule_checks.CHECK_ORIGINAL_ROUTE,
                    gdd_focus.ROUTE, evidence_runtime.RETRY, mechanics.MECHANICS_ROUTE}
        if route not in review | evidence | {interviews.NEXT_ROUTE, interviews.RECOVERY_ROUTE}:
            return method(runtime, route, index, body)
        if "thread_id" not in body:
            if (route in review | evidence and isinstance(body.get("name"), str)
                    and isinstance(body.get("project_id"), str)):
                # Standalone projects have no chat owner. Once versioned, every caller names the thread.
                with index.project_observation(body["name"], body["project_id"]) as (db, _, _, _):
                    if versioned(db, (runtime.workspace.id, body["project_id"])):
                        raise ProjectError("unknown_chat_thread", "Reopen the active conversation before reviewing it.")
            return method(runtime, route, index, body)
        fields = dict(body)
        with bind(fields.pop("thread_id")):
            return method(runtime, route, index, fields)

    return call


def standalone(db, scope, items):
    """A standalone command may still use unowned inputs. A Studio conversation cannot adopt them."""
    from . import gds_sources, operation_access

    if operation_access.browser_action() or any(
            i.get("thread_id") and i["native_name"] in ("brief.md", "gdd.md") for i in items.values()):
        return False
    return not (gds_sources._present(db, "working_version") and db.execute(
        "SELECT 1 FROM working_version WHERE workspace_id=? AND project_id=? LIMIT 1", scope).fetchone())


def references(db, scope, request):
    """Preserve standalone command pins without ever falling back for a working edition."""
    from contextlib import nullcontext
    from . import operation_access

    owner = request.get("thread_id")
    if not owner and not operation_access.browser_action() and not versioned(db, scope):
        return nullcontext()
    return bind(owner)


def versioned(db, scope):
    from . import project_chat_context, gds_sources
    if gds_sources._present(db, "working_version") and db.execute(
            "SELECT 1 FROM working_version WHERE workspace_id=? AND project_id=? LIMIT 1", scope).fetchone():
        return True
    return project_chat_context.has_turn_kind(db) and bool(db.execute(
        "SELECT 1 FROM project_chat_turn WHERE workspace_id=? AND project_id=? AND kind='design' LIMIT 1",
        scope).fetchone())


def current(db, scope, *, items=None):
    from . import artifact_revisions, working_versions
    from .conversation_state import _validate_thread

    _validate_thread(db, scope, thread())
    if not thread():
        return working_versions.heads({}, None)
    if items is None:
        project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
        items, _ = artifact_revisions.history(db, scope, project)
    return working_versions.heads(items, thread())


def require_source(db, scope, source):
    """Check again where the evidence is actually read, registered or retried."""
    from .gds_sources import _source_id

    if scoped():
        root = current(db, scope)["gdd"]
        if not root or _source_id(scope[1], "generated", root) != source:
            raise ProjectError("gds_source_mismatch", "Open the current GDD in this conversation.")


def materials(scope, items, owner):
    """Active draft and companion publications only. Public research remains project-wide."""
    from .working_versions import heads
    from .artifact_mentions import _design

    head = heads(items, owner)
    root = items.get(head["gdd"])
    group = root and root["result_id"]
    source = root and _design(scope, root)
    return {key: item for key, item in items.items() if
            item["native_name"] == "domain-research.md" or
            key in (head["brief"], head["gdd"]) or
            owner and item.get("thread_id") == owner and item["publication"] == "current" and (
                group and item["result_id"] == group or source and item.get("source_id") == source
                and item["native_name"] not in ("brief.md", "gdd.md"))}


def source_id(db, scope, project, owner):
    from . import artifact_revisions, working_versions
    from .gds_sources import _source_id

    items, _ = artifact_revisions.history(db, scope, project)
    root = working_versions.heads(items, owner)["gdd"]
    return _source_id(scope[1], "generated", root) if root else None
