"""Cloudflare Access gateway for a disposable synthetic workspace (ADR-0035)."""

from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hmac
import http.client
from http import HTTPStatus
import json
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from uuid import UUID, uuid4

import jwt
from waitress import serve

from .gateway_binding import PROOF, Sharing, proof as origin_proof
from .browser import CONNECT_ROUTE, IDENTITY_ROUTE, PAGE_POLICY, TICKET_ROUTE
from .instance import LOOPBACK, OPEN_ROUTE, PROJECTS_ROUTE, Workspace
from .intake import IntakeContent, IntakeSubmission
from .paths import ProjectError
from .projects import ProjectIndex
from .service import WorkspaceHandler, WorkspaceServer


PORT = 18765
MAX_BODY = 16 * 1024
SAMPLE = "Synthetic Harbor"
SAMPLE_TEXT = "Synthetic puzzle: guide a paper boat through three gates before sunset."
ROUTES = frozenset({
    ("GET", IDENTITY_ROUTE), ("GET", PROJECTS_ROUTE), ("POST", PROJECTS_ROUTE), ("POST", OPEN_ROUTE),
})
STATIC = frozenset({"/", "/workspace.css", "/workspace-request.js", "/project-list.js", "/acceptance.js"})
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
# ADR-0035: this alias shares the original Access application and invitation registry.
WORKER_HOST = "local01.example.invalid"
GDD_HOST = "gdd.example.invalid"
SESSION_JS = "/local01-access.js"
ALLOWED_HEADERS = {
    "content-type", "content-security-policy", "content-disposition",
    "x-local01-workspace", "x-local01-project", "x-local01-confirmation", "x-local01-sha256",
}


class Access:
    """Trust only the signed user identity in a token issued for this exact application."""

    def __init__(self, config):
        if set(config) != {"team_name", "hostname", "audience", "emails", "tunnel_id"}:
            raise ValueError("Unexpected access configuration fields.")
        self.host = config["hostname"]
        team = config["team_name"]
        self.audience = config["audience"]
        emails = config["emails"]
        if not (re.fullmatch(LABEL, team)
                and re.fullmatch(rf"{LABEL}\.{LABEL}\.workers\.dev", self.host)
                and re.fullmatch("[0-9a-f]{64}", self.audience)
                and UUID(config["tunnel_id"]).int
                and isinstance(emails, list) and emails
                and all(re.fullmatch(rf"[a-z0-9_.+-]+@{LABEL}(?:\.{LABEL})+", email) for email in emails)):
            raise ValueError("Invalid access configuration.")
        self.emails = frozenset(emails)
        self.issuer = f"https://{team}.cloudflareaccess.com"
        self.keys = jwt.PyJWKClient(self.issuer + "/cdn-cgi/access/certs", timeout=5, lifespan=300)

    def member(self, email, claims):
        if email in self.emails:
            return claims["sub"], email

    def identify(self, environ):
        host = environ.get("HTTP_X_LOCAL01_PUBLIC_HOST")
        if (environ.get("HTTP_HOST") != f"{LOOPBACK}:{PORT}"
                or not (host == self.host or (self.host == WORKER_HOST and host == GDD_HOST))):
            return None
        token = environ.get("HTTP_CF_ACCESS_JWT_ASSERTION", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
            return None
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not re.fullmatch(r"[\w-]{1,128}", header.get("kid", "")):
                return None
            key = self.keys.get_signing_key(header["kid"]).key
            claims = jwt.decode(token, key, algorithms=["RS256"], issuer=self.issuer, audience=self.audience,
                                options={"require": ["sub", "email", "exp", "iat", "type", "aud", "iss"]})
            email = claims["email"]
            if (claims["type"] == "app" and claims["sub"] and isinstance(email, str)
                    and email.isascii() and isinstance(claims["sub"], str)):
                if type(claims["exp"]) is not int:
                    return None
                environ["local01.times"] = {"exp": claims["exp"], "iat": claims["iat"]}
                return self.member(email.lower(), claims)
        except (jwt.PyJWTError, ValueError, OSError, TypeError, OverflowError):
            pass
        return None


def exchange(instance, method, path, headers, body=None):
    with closing(http.client.HTTPConnection(LOOPBACK, instance.port, timeout=95)) as client:
        client.request(method, path, body=body, headers=headers)
        with client.getresponse() as response:
            return response.status, [(k, v) for k, v in response.getheaders()
                                     if k.lower() in ALLOWED_HEADERS], response.read()


def pair(instance, binding):
    """Consume the launch ticket locally. Only the gateway holds this browser session."""
    issued = instance.request("POST", TICKET_ROUTE, {"source": "gateway", "binding": binding})
    if issued["workspace_id"] != instance.workspace_id or issued["instance_id"] != instance.instance_id:
        raise ValueError("Desktop identity changed.")
    ticket = issued["ticket"]
    status, _, html = exchange(instance, "POST", CONNECT_ROUTE, {
        "Content-Type": "application/x-www-form-urlencoded", "Origin": "null",
    }, b"ticket=" + ticket.encode("ascii"))
    found = re.search(rb'sessionStorage.setItem\("local01.session", "([a-zA-Z0-9_-]{43}\.[a-f0-9]{64})"\);', html)
    if status != 200 or not found:
        raise ValueError("Desktop pairing failed.")
    return found[1].decode("ascii")


class _AcceptanceHandler(WorkspaceHandler):
    def _route(self):
        route = (self.command, self.path)
        if route not in ROUTES and route != ("POST", TICKET_ROUTE):
            self._error(HTTPStatus.NOT_FOUND, "acceptance_only", "This operation is disabled in acceptance.")
            return None
        result = super()._route()
        if self.path == IDENTITY_ROUTE:
            result["role"] = "observer" if self.observing else "operator"
        elif self.path == OPEN_ROUTE and self.observing:
            # Only this disposable server publishes its own known seed. Never project arbitrary intake.
            project = result["project"]
            project["sources"] = []
            if project["name"] == SAMPLE:
                with self.server.project_index().project_observation(SAMPLE, project["id"]) as (db, *_):
                    if db.execute("SELECT 1 FROM intake_source WHERE operation_id=? AND text=?",
                                  ("synthetic-source", SAMPLE_TEXT)).fetchone():
                        project["sources"].append({"text": SAMPLE_TEXT})
        return result


class _AcceptanceServer(WorkspaceServer):
    def project_index(self):
        # Never consult desktop settings or a projects_root override.
        return ProjectIndex(self.workspace.path / "gdd-projects", self.workspace.id)


@contextmanager
def isolated_gateway(access):
    """Only this process owns the temporary instance. Never publish or discover it."""
    with TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "logs", prefix="local01-acceptance-") as path:
        root = Path(path).resolve()
        workspace = Workspace(root, uuid4().hex, root / "unpublished.json")
        with _AcceptanceServer(workspace, 0) as server:
            server.RequestHandlerClass = _AcceptanceHandler
            server.execution.adapters.clear()
            index = server.project_index()
            project = index.create(SAMPLE)["project"]
            index.submit_intake(SAMPLE, project["id"], IntakeSubmission(
                "synthetic-source", project["revision"], IntakeContent.chat(SAMPLE_TEXT),
            ))
            thread = Thread(target=server.serve_forever, args=(0.05,), name="acceptance-only")
            thread.start()
            try:
                yield Gateway(access, server)
            finally:
                server.shutdown()
                thread.join()


def acceptance_page(data):
    # Reuse the project navigator and its modal, without loading the desktop controllers.
    head, end, _ = data.partition(b'<section id="project-summary"')
    if not end or head.count(b"</head>") != 1:
        raise ValueError("Unknown workbench layout.")
    head = re.sub(rb'<script [^>]*></script>', b"", head)
    head = head.replace('请用 Windows 启动器连接'.encode(), '正在核对受邀身份…'.encode())
    head = head.replace(b'<fieldset id="project-research-options">', b'<fieldset id="project-research-options" hidden>')
    head = head.replace(b'<link rel="stylesheet" href="/project-chat.css">', b"")
    head = head.replace(b"</head>", (
        b'<script src="/local01-access.js"></script>'
        b'<script src="/workspace-request.js" defer></script>'
        b'<script src="/project-list.js" defer></script>'
        b'<script src="/acceptance.js" defer></script></head>'
    ))
    return head + b'''<section id="project-summary" hidden></section></aside><main class="canvas">
        <h2 id="active-title"></h2><p id="scope-note" class="secondary"></p>
        <section class="intake-source" aria-live="polite"><pre class="source-text" id="sample"></pre></section>
        </main></div></body></html>'''


class BrowserGateway:
    """Authenticate every asset and operation. Subclasses own explicit route and body rules."""

    def __init__(self, access):
        self.access = access
        self.origin = "https://" + access.host
        self.key = secrets.token_bytes(32)
        self.lock = Lock()
        self.sessions = {}

        self.sharing = Sharing()
        self.lease = None

    def new_session(self, user, env, nonce):
        self.check_target()
        binding = self.sharing.binding(self.access, user, env["local01.times"], self.lease)
        session = pair(self.instance, binding)
        with self.lock:
            if len(self.sessions) >= 1024:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[nonce] = session

    def __call__(self, env, start_response):
        def reply(status, data=b"", headers=()):
            start_response(f"{status} {HTTPStatus(status).phrase}", [
                ("Cache-Control", "no-store, private"), ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                ("Content-Length", str(len(data))), *headers,
            ])
            return [data]

        if not self.available():
            return reply(503)
        user = self.access.identify(env)
        if not user:
            return reply(403)
        method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
        asset = method == "GET" and (path in self.assets or path == SESSION_JS)
        if env.get("QUERY_STRING") or (not asset and (method, path) not in self.routes):
            return reply(404)
        origin = "https://" + env["HTTP_X_LOCAL01_PUBLIC_HOST"]
        if env.get("HTTP_ORIGIN", origin) != origin:
            return reply(403)
        if path != "/" and env.get("HTTP_SEC_FETCH_SITE", "same-origin") != "same-origin":
            return reply(403)
        subject = json.dumps([origin, user]).encode("ascii")
        proof = hmac.digest(self.key, subject, "sha256").hex()
        if path == "/acceptance.js" and path in self.assets:
            script = Path(__file__).with_name("cloudflare") / "acceptance.js"
            return reply(200, script.read_bytes(), [("Content-Type", "text/javascript; charset=utf-8"),
                                                   ("Content-Security-Policy", PAGE_POLICY)])
        if path == SESSION_JS:
            nonce = secrets.token_urlsafe(32)
            signature = hmac.digest(self.key, subject + nonce.encode(), "sha256").hex()
            marker = nonce + "." + signature
            try:
                self.new_session(user, env, nonce)
            except (ValueError, KeyError, OSError, ProjectError, http.client.HTTPException):
                return reply(503)
            script = (
                '"use strict";\n'
                'const previousIdentity = sessionStorage.getItem("local01.access");\n'
                f'if (previousIdentity !== "{proof}") sessionStorage.clear();\n'
                f'sessionStorage.setItem("local01.access", "{proof}");\n'
                f'sessionStorage.setItem("local01.session", "{marker}");\n'
            )
            return reply(200, script.encode(), [("Content-Type", "text/javascript; charset=utf-8")])
        if not asset:
            match = re.fullmatch(r"Local01Browser ([A-Za-z0-9_-]{43})\.([0-9a-f]{64})",
                                 env.get("HTTP_AUTHORIZATION", ""))
            if not match or not hmac.compare_digest(match[2], hmac.digest(self.key, subject + match[1].encode(), "sha256").hex()):
                return reply(403)
        body = None
        headers = {"Sec-Fetch-Site": "same-origin"}
        if method == "POST":
            if env.get("HTTP_ORIGIN") != origin or env.get("CONTENT_TYPE", "").lower() != "application/json":
                return reply(403)
            body = env["wsgi.input"].read(self.max_body + 1)
            if not 0 < len(body) <= self.max_body:
                return reply(413)
            try:
                fields = json.loads(body)
            except (ValueError, RecursionError):
                return reply(400)
            if not self.accepts(fields):
                return reply(403)
            headers["Content-Type"] = "application/json"
        try:
            self.check_target()
            instance = self.instance
            if not asset:
                with self.lock:
                    session = self.sessions.get(match[1])
                if session is None:
                    return reply(401)
                headers.update({"Authorization": "Local01Browser " + session, "Origin": instance.url,
                                PROOF: origin_proof(instance, session, method, path)})
            status, outgoing, data = exchange(instance, method, path, headers, body)
            if status == 200 and asset:
                data = self.render(path, data)
            if status == 200 and path == IDENTITY_ROUTE:
                identity = json.loads(data)
                identity["address"] = origin
                data = json.dumps(identity).encode()
            return reply(status, data, outgoing)
        except (ValueError, KeyError, OSError, ProjectError, http.client.HTTPException):
            return reply(503)


class Gateway(BrowserGateway):
    routes, assets, max_body = ROUTES, STATIC, MAX_BODY

    def __init__(self, access, server):
        if not isinstance(server, _AcceptanceServer):
            raise ValueError("A temporary acceptance service is required.")
        super().__init__(access)
        self.server = server
        self.instance = server.instance

    def available(self):
        return True

    def check_target(self):
        if self.server.instance is not self.instance:
            raise ValueError("Acceptance instance changed.")

    def accepts(self, fields):
        return isinstance(fields, dict) and set(fields) == {"name", "project_id", "root_id"}

    def render(self, path, data):
        return acceptance_page(data) if path == "/" else data


def main():
    parser = argparse.ArgumentParser(description="Run an isolated acceptance workspace for the configured Access app.")
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    access = Access(json.loads(args.config.read_text(encoding="utf-8-sig")))
    with isolated_gateway(access) as gateway:
        serve(gateway, host=LOOPBACK, port=PORT, threads=12,
              max_request_body_size=MAX_BODY + 1, expose_tracebacks=False)


if __name__ == "__main__":
    main()
