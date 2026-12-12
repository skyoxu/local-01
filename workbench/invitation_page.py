"""Short-lived, separately paired invitation console on loopback only (ADR-0035)."""

import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
from tempfile import NamedTemporaryFile
from threading import Event, Lock, Thread
import time

from waitress import create_server

from ._private_state import instance_directory
from .browser import CONNECT_ROUTE, TICKET_LIFETIME, bootstrap_form
from .instance import DEFAULT_WORKSPACE, LOOPBACK
from .invitation_sync import SyncError
from .invitation_credentials import registry, client


UI = Path(__file__).with_name("cloudflare")
IDLE = 1800
PYTHON = DEFAULT_WORKSPACE / "logs/local01/remote/venv/Scripts/pythonw.exe"


class Console:
    def __init__(self, book, provider=client):
        self.book, self.provider = book, provider
        self.ticket, self.session = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.paired = Event()
        self.lock = Lock()
        self.until = time.monotonic() + TICKET_LIFETIME
        self.setup = None

    def state(self, note=""):
        ready = True
        try:
            self.provider(self.book)
        except SyncError:
            ready = False
        return dict(owner=self.book.owner, host=self.book.host, guests=self.book.read(),
                    ready=ready, note=note)

    def handle(self, args):
        action = args["action"]
        if action == "list":
            return self.state()
        if action == "setup":
            if not self.setup or self.setup.poll() is not None:
                self.setup = subprocess.Popen([str(PYTHON), "-B", "-m", "workbench.invitation_credentials"],
                                              cwd=DEFAULT_WORKSPACE)
            return self.state("setup_open")
        if action in ("add", "remove"):
            self.book.change(action, args["email"], args.get("id"))
        elif action != "sync":
            raise ValueError
        try:
            self.provider(self.book).sync(self.book)
        except SyncError as exc:
            return self.state(exc.args[0])
        return self.state("synced")

    def __call__(self, env, respond):
        nonce = secrets.token_urlsafe(20)

        def send(status="403 Forbidden", body=b"", mime="text/plain"):
            policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                      "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            respond(status, [("Content-Type", mime + "; charset=utf-8"), ("Cache-Control", "no-store"),
                             ("Content-Security-Policy", policy), ("Referrer-Policy", "no-referrer"),
                             ("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff")])
            return [body]

        host = env.get("HTTP_HOST", "")
        path = env["PATH_INFO"]
        if (env.get("REMOTE_ADDR") != LOOPBACK or host != self.host or env.get("QUERY_STRING")
                or env.get("HTTP_X_FORWARDED_FOR") or env.get("HTTP_CF_ACCESS_JWT_ASSERTION")):
            return send()
        origin = env.get("HTTP_ORIGIN")
        method = env["REQUEST_METHOD"]
        with self.lock:
            if time.monotonic() >= self.until:
                return send()
            if path == CONNECT_ROUTE and method == "POST" and origin == "null" and not self.paired.is_set():
                if not hmac.compare_digest(env["wsgi.input"].read(1025), ("ticket=" + self.ticket).encode()):
                    return send()
                self.paired.set()
                self.until = time.monotonic() + IDLE
                page = ('<!doctype html><meta charset="utf-8"><title>邀请管理</title>'
                        f'<script nonce="{nonce}">sessionStorage.setItem("invite","{self.session}");'
                        'location.replace("/");</script>')
                return send("200 OK", page.encode(), "text/html")
            if not self.paired.is_set():
                return send()
            if method == "GET" and path == "/":
                body = (UI / "invitations.html").read_text(encoding="utf-8").replace("__NONCE__", nonce)
                return send("200 OK", body.encode(), "text/html")
            if (path != "/manage" or method != "POST" or origin != "http://" + host
                    or env.get("HTTP_SEC_FETCH_SITE") != "same-origin"
                    or env.get("CONTENT_TYPE") != "application/json"
                    or not hmac.compare_digest(env.get("HTTP_X_INVITE_SESSION", "").encode(), self.session.encode())):
                return send()
            self.until = time.monotonic() + IDLE
            try:
                result = self.handle(json.loads(env["wsgi.input"].read(1025)))
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                result = {"note": "invalid"}
            except OSError:
                result = {"note": "busy"}
            return send("200 OK", json.dumps(result).encode(), "application/json")


def launch(console):
    server = create_server(console, host=LOOPBACK, port=0, threads=3, max_request_body_size=1024,
                           expose_tracebacks=False, asyncore_loop_timeout=0.25)
    console.host = f"{LOOPBACK}:{server.effective_port}"
    Thread(target=server.run, daemon=True).start()
    try:
        with NamedTemporaryFile(dir=instance_directory(), mode="w", encoding="utf-8", newline="\n",
                                suffix=".html", delete_on_close=False) as file:
            file.write(bootstrap_form("http://" + console.host, console.ticket))
            file.close()
            os.startfile(file.name)
            if not console.paired.wait(TICKET_LIFETIME):
                return
        while time.monotonic() < console.until:
            time.sleep(1)
    finally:
        server.close()


if __name__ == "__main__":
    launch(Console(registry()))
