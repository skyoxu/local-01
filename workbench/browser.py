"""Pair a Windows-launched browser with its verified workspace service (AD-2)."""

from dataclasses import dataclass
from html import escape
import hmac
from http import HTTPStatus
import json
from pathlib import Path
import re
import secrets
from threading import Lock
from time import monotonic


from . import browser_scope
from .paths import ProjectError


TICKET_ROUTE = "/api/browser/ticket"
TICKET_STATUS_ROUTE = "/api/browser/ticket/status"
CONNECT_ROUTE = "/browser/connect"
IDENTITY_ROUTE = "/api/browser/identity"
TICKET_LIFETIME = 45
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_WEB_ROOT = Path(__file__).resolve().parent / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/workspace.css": ("workspace.css", "text/css; charset=utf-8"),
    "/project-materials.js": ("project-materials.js", "text/javascript; charset=utf-8"),
    "/project-chat-resume.js": ("project-chat-resume.js", "text/javascript; charset=utf-8"),
    "/conversation-dispatch.js": ("conversation-dispatch.js", "text/javascript; charset=utf-8"),
    "/conversation-state.js": ("conversation-state.js", "text/javascript; charset=utf-8"),
    "/project-chat-actions.js": ("project-chat-actions.js", "text/javascript; charset=utf-8"),
    "/project-chat-view.js": ("project-chat-view.js", "text/javascript; charset=utf-8"),
    "/project-chat.js": ("project-chat.js", "text/javascript; charset=utf-8"),
    "/project-chat-composer.js": ("project-chat-composer.js", "text/javascript; charset=utf-8"),
    "/project-chat-grill.js": ("project-chat-grill.js", "text/javascript; charset=utf-8"),
    "/project-chat-children.js": ("project-chat-children.js", "text/javascript; charset=utf-8"),
    "/project-chat-activities.js": ("project-chat-activities.js", "text/javascript; charset=utf-8"),
    "/project-chat-guide.js": ("project-chat-guide.js", "text/javascript; charset=utf-8"),
    "/project-chat.css": ("project-chat.css", "text/css; charset=utf-8"),
    "/workspace-request.js": ("workspace-request.js", "text/javascript; charset=utf-8"),
    "/workspace.js": ("workspace.js", "text/javascript; charset=utf-8"),
    "/project-list.js": ("project-list.js", "text/javascript; charset=utf-8"),
    "/execution.js": ("execution.js", "text/javascript; charset=utf-8"),
    "/project-options.js": ("project-options.js", "text/javascript; charset=utf-8"),
    "/interview-history.js": ("interview-history.js", "text/javascript; charset=utf-8"),
    "/interview-recovery.js": ("interview-recovery.js", "text/javascript; charset=utf-8"),
    "/interview-related.js": ("interview-related.js", "text/javascript; charset=utf-8"),
    "/interview.js": ("interview.js", "text/javascript; charset=utf-8"),
    "/research-resume.js": ("research-resume.js", "text/javascript; charset=utf-8"),
    "/execution-cursors.js": ("execution-cursors.js", "text/javascript; charset=utf-8"),
    "/execution-controls.js": ("execution-controls.js", "text/javascript; charset=utf-8"),
    "/execution-history.js": ("execution-history.js", "text/javascript; charset=utf-8"),
    "/gds.js": ("gds.js", "text/javascript; charset=utf-8"),
    "/execution-session-history.js": ("execution-session-history.js", "text/javascript; charset=utf-8"),
    "/mechanics.js": ("mechanics.js", "text/javascript; charset=utf-8"),
    "/pillars.js": ("pillars.js", "text/javascript; charset=utf-8"),
    "/pillar-results.js": ("pillar-results.js", "text/javascript; charset=utf-8"),
    "/rule-checks.js": ("rule-checks.js", "text/javascript; charset=utf-8"),
    "/handoff-review-view.js": ("handoff-review-view.js", "text/javascript; charset=utf-8"),
    "/handoff-review.js": ("handoff-review.js", "text/javascript; charset=utf-8"),
    "/handoff-decisions.js": ("handoff-decisions.js", "text/javascript; charset=utf-8"),
    "/handoff-confirmation.js": ("handoff-confirmation.js", "text/javascript; charset=utf-8"),
    "/handoff-confirmation-records.js": ("handoff-confirmation-records.js", "text/javascript; charset=utf-8"),
    "/handoff-export.js": ("handoff-export.js", "text/javascript; charset=utf-8"),
}
PAGE_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


@dataclass
class Pairing:
    expires: float
    epoch: str
    binding: object
    session: str | None = None
    authenticated: bool = False


class BrowserSessions:
    """Issue single-use pairing tickets and authenticate this service's tab sessions."""

    def __init__(self):
        self._lock = Lock()
        self._pending = {}
        self._connected = {}
        self._key = secrets.token_bytes(32)

    def issue(self, epoch, binding) -> str:
        with self._lock:
            now = monotonic()
            self._connected = {key: row for key, row in self._connected.items()
                               if row[0] == epoch and (row[1] is None or row[1].elapsed > now)}
            self._pending = {
                ticket: record for ticket, record in self._pending.items() if record.expires > now
            }
            ticket = secrets.token_urlsafe(32)
            self._pending[ticket] = Pairing(now + TICKET_LIFETIME, epoch, binding)
            return ticket

    def used(self, ticket: str) -> bool:
        with self._lock:
            record = self._pending.get(ticket)
            return bool(record and record.authenticated and record.expires > monotonic())

    def connect(self, ticket: str) -> str | None:
        with self._lock:
            record = self._pending.get(ticket)
            if record is None or record.session is not None or record.expires <= monotonic():
                return None
            record.session = session = secrets.token_urlsafe(32)
            self._connected[session] = (record.epoch, record.binding)
            return f"{session}.{self._signature(session)}"

    def binding(self, verified_token):
        with self._lock:
            value = self._connected.get(verified_token.partition(".")[0])
            if value is None:
                raise ProjectError("access_expired", "Reconnect to the workspace.")
            return value

    def acknowledge(self, verified_token: str) -> None:
        session, _, _ = verified_token.partition(".")
        with self._lock:
            now = monotonic()
            for record in self._pending.values():
                if record.session == session and record.expires > now:
                    record.authenticated = True
                    return

    def verify(self, token: str) -> bool:
        session, _, supplied = token.partition(".")
        return (
            _TOKEN.fullmatch(session) is not None and session in self._connected
            and re.fullmatch(r"[a-f0-9]{64}", supplied) is not None
            and hmac.compare_digest(supplied, self._signature(session))
        )

    def _signature(self, session: str) -> str:
        return hmac.digest(self._key, session.encode("ascii"), "sha256").hex()


def bootstrap_form(url: str, ticket: str) -> str:
    action = escape(url + CONNECT_ROUTE, quote=True)
    safe_ticket = escape(ticket, quote=True)
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<title>Connect to Local 01</title>
<form id="connect" method="post" action="{action}">
  <input type="hidden" name="ticket" value="{safe_ticket}">
  <button type="submit">Open Local 01</button>
</form>
<script>document.getElementById("connect").submit()</script>
</html>
"""


def send_browser_session(handler) -> None:
    if handler.headers.get_all("Origin") != ["null"]:
        handler._error(HTTPStatus.FORBIDDEN, "invalid_origin", "Open the Windows workbench launcher.")
        return
    if (handler.headers.get_content_type() != "application/x-www-form-urlencoded"
            or handler.headers.get("Transfer-Encoding")
            or handler.headers.get_all("Content-Length") != ["50"]):
        handler._error(HTTPStatus.BAD_REQUEST, "invalid_ticket", "Open the Windows workbench launcher again.")
        return
    body = handler.rfile.read(50)
    prefix = b"ticket="
    if len(body) != 50 or not body.startswith(prefix) or not body.isascii():
        handler._error(HTTPStatus.BAD_REQUEST, "invalid_ticket", "Open the Windows workbench launcher again.")
        return
    ticket = body[len(prefix):].decode("ascii")
    session = handler.server.browser_sessions.connect(ticket)
    if session is None:
        handler._error(HTTPStatus.UNAUTHORIZED, "invalid_ticket", "Open the Windows workbench launcher again.")
        return
    nonce = secrets.token_urlsafe(24)
    page = f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>Opening Local 01</title>
<p>Allow JavaScript on this loopback address to open the workbench.</p>
<script nonce="{nonce}">
sessionStorage.setItem("local01.session", {json.dumps(session)});
location.replace("/");
</script>
</html>
"""
    handler._send(
        HTTPStatus.OK, page.encode("utf-8"), "text/html; charset=utf-8",
        f"default-src 'none'; script-src 'nonce-{nonce}'; base-uri 'none'; frame-ancestors 'none'",
    )


def send_asset(handler) -> None:
    name, media_type = ASSETS[handler.path]
    try:
        payload = browser_scope.asset(_WEB_ROOT, name)
    except (ProjectError, OSError):
        handler._error(HTTPStatus.FORBIDDEN, "browser_scope", "Asset unavailable.")
        return
    handler._send(HTTPStatus.OK, payload, media_type, PAGE_POLICY)
