"""Apply workspace authority before any operation, including CLI requests. ADR-0035."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
from threading import local
from contextvars import ContextVar

from . import operation_rounds as rounds, owner_identity
from .browser import IDENTITY_ROUTE, TICKET_ROUTE, TICKET_STATUS_ROUTE
from .gateway_binding import ticket_binding, verify_forwarding
from .instance import HEALTH_ROUTE, PROJECTS_ROUTE, ROUND_HEADER
from .paths import ProjectError


_current = ContextVar("operation", default=None)
_browser = ContextVar("workbench_browser_action", default=False)


def browser_action():
    """Propagate only the entry type, never the browser ticket, to the approved background job."""
    return _browser.get()


def participation():
    return _current.get()


# A pooled worker inherits the caller, never a parent thread's in-progress decision.
_decision = local()


@contextmanager
def commit():
    access = participation()
    if access is None:
        yield
        return
    previous = getattr(_decision, "pending", None)
    with access.commit():
        _decision.pending = access
        try:
            yield
        finally:
            _decision.pending = previous


def before_sql_commit():
    owner = getattr(_decision, "owner", None)
    if owner:
        if verified_owner() != owner:
            raise ProjectError("owner_unverified", "The delivery participant changed.")
        return
    pending = getattr(_decision, "pending", None)
    if pending is not None:
        pending.check(write=True)


@contextmanager
def owner_commit():
    # Only the two manual delivery handlers enter this boundary. No operator grant.
    access = participation()
    if access is None or not getattr(_decision, "delivery", False):
        raise ProjectError("owner_unverified", "Open a signed-in delivery session.")
    with access.rounds.lock:
        _decision.owner = verified_owner()
        try:
            yield _decision.owner
        finally:
            _decision.owner = None


def owner_session():
    return _decision.entrance.session


def verified_owner():
    """Keep the v1 receipt field, using the service-verified participant (ADR-0035)."""
    access = participation()
    if access is not None and getattr(_decision, "request", None) is access:
        access.check()
        entry = _decision.entrance
        if (entry and entry.workspace == access.rounds.workspace_id and entry.epoch == access.epoch
                and entry.participant == access.subject and entry.session):
            return access.subject
    raise ProjectError("owner_unverified", "Reopen a paired browser or a current command session.")


def delivery_actions():
    from . import delivery_owner, handoff_export
    return delivery_owner.ROUTES | {handoff_export.ROUTE}


def issue(handler):
    binding = ticket_binding(handler._json_object(4096))
    server = handler.server
    ticket = server.browser_sessions.issue(server.rounds.epoch, binding)
    return {"ticket": ticket, "workspace_id": server.workspace.id, "instance_id": server.instance.instance_id}


@contextmanager
def operation(handler):
    server = handler.server
    route = (handler.command, handler.path)
    if route in (("GET", HEALTH_ROUTE), ("POST", TICKET_ROUTE), ("POST", TICKET_STATUS_ROUTE)):
        yield
        return
    binding = None
    if handler.browser_token is None:
        epochs = handler.headers.get_all(ROUND_HEADER)
        if epochs is not None and len(epochs) != 1:
            raise ProjectError("invalid_request", "Specify exactly one command round.")
        access = server.rounds.enter(epochs[0] if epochs else server.rounds.epoch)
    else:
        epoch, binding = server.browser_sessions.binding(handler.browser_token)
        verify_forwarding(handler, binding)
        if binding is None:
            access = server.rounds.enter(epoch)
        else:
            access = server.rounds.enter(epoch, binding.subject, binding.valid, binding.page)
    _decision.entrance = owner_identity.entrance(handler, access, binding)
    _decision.delivery = handler.command == "POST" and handler.path in delivery_actions()
    _decision.server = server
    _decision.request = access
    token = _current.set(access)
    browser = _browser.set(handler.browser_token is not None)
    try:
        with ExitStack() as stack:
            handler.boundaries = stack
            reads = {("GET", IDENTITY_ROUTE), ("GET", rounds.STATUS), ("GET", PROJECTS_ROUTE)}
            if handler.command == "POST":
                from .observations import ROUTES
                reads.update(("POST", path) for path in ROUTES)
            if _decision.delivery:
                verified_owner()
                handler.observing = False
            else:
                handler.observing = not access.check(write=route not in reads)
            if route == ("POST", "/api/stop"):
                stack.enter_context(commit())
            yield
            if handler.observing or _decision.delivery:
                access.check()
    finally:
        _decision.request = _decision.server = _decision.entrance = None
        _decision.delivery = False
        _browser.reset(browser)
        _current.reset(token)


def check_write():
    access = participation()
    if access is not None:
        access.check(write=True)


def before_command(handler):
    # Never wait for a native probe or the login queue with the round lock held.
    from . import evidence_runtime, execution_runs, kb_service, opencode_research_login as login, project_chat_branch
    if getattr(handler, "observing", False) or getattr(_decision, "delivery", False):
        participation().check()
    # Retry acquires recovery_lock before its own write boundary, like control.
    elif handler.path in {kb_service.ROUTE, execution_runs.CONTROL_ROUTE, evidence_runtime.RETRY,
                          project_chat_branch.ROUTE, login.ROUTE, login.CHAT_ROUTE, login.WORKSPACE_ROUTE}:
        check_write()
    elif participation() is not None:
        handler.boundaries.enter_context(commit())


def status(*, cli=False, opening=False):
    access = participation()
    operator = access.check()
    # A workspace-local cache partition, never an authorization value. Survives re-pairing.
    partition = sha256(f"local01:tab:v1:{access.rounds.workspace_id}:{access.subject}".encode()).hexdigest()
    metadata = {"epoch": access.epoch} if cli else ({"storage_id": partition} if operator else {})
    if cli and opening:
        metadata["command_session"] = _decision.server.command_sessions.issue(access)
    # The role controls editor access. Only invited logins compete for the shared slot.
    metadata["role"] = "operator" if operator else "observer"
    if not cli and access.subject == rounds.LOCAL:
        metadata["local"] = True
    try:
        signer = verified_owner()
    except ProjectError as error:
        if error.code != "owner_unverified":
            raise
        return dict(metadata, can_confirm=False, confirmation_block=error.code)
    return dict(metadata, signer_id=signer, can_confirm=True, confirmation_block=None)


def end(handler):
    if handler._json_object(128) != {"action": "end"}:
        raise ProjectError("invalid_request", "Explicitly end this operation round.")
    participation().end()
    return {"status": "ended"}
