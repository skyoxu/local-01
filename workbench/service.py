"""Serve the workspace project operations over authenticated IPv4 loopback (AD-2)."""

from __future__ import annotations
from hashlib import sha256
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os, secrets, socket
from threading import Thread
from uuid import uuid4

from . import kb_service, opencode_api, conversation_state, operation_access, operation_rounds, owner_identity
from . import delivery_owner, delivery_preflight, delivery_selection, artifact_catalog, artifact_lineage, artifact_revisions, browser_scope, navigation, request_policy
from .browser import ASSETS, CONNECT_ROUTE, IDENTITY_ROUTE, TICKET_ROUTE, TICKET_STATUS_ROUTE
from .browser import BrowserSessions, send_asset, send_browser_session
from .design_projection import _object
from .execution import EXECUTION_ROUTES
from .execution_runtime import ExecutionRuntime
from .opencode_research_login import WORKSPACE_ROUTE as OPENCODE_LOGIN_ROUTE
from .gds_registry import CATALOG_ROUTE
from . import handoff_actions, handoff_confirm, handoff_export, handoff_package, handoff_prepare
from .handoff_review import ROUTE as HANDOFF_REVIEW_ROUTE, project_review, request as handoff_review_request
from .intake import INTAKE_ROUTE, MAX_INTAKE_BODY, IntakeSubmission
from .project_chat import SEND_ROUTE as CHAT_SEND_ROUTE
from .project_chat_attachment import MAX_SEND_BODY as MAX_CHAT_SEND_BODY
from .instance import EXECUTOR_ROUTE, HEALTH_ROUTE, LOOPBACK, OPEN_ROUTE, PROJECTS_ROUTE, Instance, Workspace, project_root_for
from .interviews import ROUTE as INTERVIEW_ROUTE, request as interview_request
from .narrative_options import SOURCE_ROUTE as OPTION_SOURCE_ROUTE, read_source as read_option_source
from .paths import ProjectError
from .project_options import HISTORY_ROUTE as OPTION_HISTORY_ROUTE, OPTIONS_ROUTE, history_request, request as project_options_request
from .projects import ProjectIndex
from .service_status import status_for

STOP_ROUTE = "/api/stop"
REMOVE_PROJECT_ROUTE = "/api/projects/remove"
PREFERRED_PORT = 8765
_MAX_BODY = 16 * 1024
_HANDOFF_ACTION_MAX_BODY = 64 * 1024
_BROWSER_ROUTES = {
    ("GET", operation_rounds.STATUS), ("POST", operation_rounds.END),
    ("GET", IDENTITY_ROUTE), ("GET", OPENCODE_LOGIN_ROUTE), ("GET", PROJECTS_ROUTE), ("GET", CATALOG_ROUTE),
    ("POST", PROJECTS_ROUTE), ("POST", OPEN_ROUTE), ("POST", REMOVE_PROJECT_ROUTE), ("POST", navigation.ROUTE), ("POST", conversation_state.ROUTE),
    ("POST", INTAKE_ROUTE), ("POST", EXECUTOR_ROUTE),
    ("POST", OPENCODE_LOGIN_ROUTE), ("POST", OPTIONS_ROUTE), ("POST", OPTION_SOURCE_ROUTE), ("POST", OPTION_HISTORY_ROUTE), ("POST", INTERVIEW_ROUTE),
    ("POST", HANDOFF_REVIEW_ROUTE), ("POST", handoff_actions.RETURN_ROUTE), ("POST", handoff_actions.DEFER_ROUTE),
    ("POST", handoff_prepare.PREPARE_ROUTE), ("POST", handoff_prepare.PREPARED_ROUTE),
    ("POST", handoff_confirm.ROUTE), ("POST", handoff_confirm.RECEIPT_ROUTE), ("POST", handoff_export.ROUTE),
} | {("POST", route) for route in EXECUTION_ROUTES}


class WorkspaceServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, workspace: Workspace, port: int):
        self.workspace = workspace
        self.browser_sessions = BrowserSessions()
        self.command_sessions = owner_identity.CommandSessions()
        self.rounds = operation_rounds.OperationRounds(workspace)
        super().__init__((LOOPBACK, port), WorkspaceHandler)
        self.instance = Instance(workspace.id, uuid4().hex, self.server_port, os.getpid(), secrets.token_urlsafe(32))
        self.execution = ExecutionRuntime(workspace, self.instance.instance_id)
        self.execution.check_saved(self.project_index())

    def service_actions(self):
        self.rounds.sweep()

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def server_close(self) -> None:
        if hasattr(self, "execution"):
            self.execution.close()
        super().server_close()

    def project_index(self) -> ProjectIndex:
        index = ProjectIndex(project_root_for(self.workspace.path), self.workspace.id)
        index.on_publication = self.execution.saved
        return index

class WorkspaceHandler(BaseHTTPRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, format, *args) -> None:
        return

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def _dispatch(self) -> None:
        expected_host = f"{LOOPBACK}:{self.server.server_port}"
        if self.headers.get_all("Host") != [expected_host]:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_host", "Use the workbench loopback address.")
            return
        if self.command == "POST" and self.path == CONNECT_ROUTE:
            send_browser_session(self)
            return
        origins = self.headers.get_all("Origin") or []
        if origins and origins != [self.server.instance.url]:
            self._error(HTTPStatus.FORBIDDEN, "invalid_origin", "Use the workbench from its own origin.")
            return
        if self.command == "GET" and self.path in ASSETS:
            send_asset(self)
            return
        self.browser_token = None
        if not self._authenticate(origins):
            return

        routed = False
        try:
            if self.browser_token is not None:
                browser_scope.require_workspace(self.server.workspace.path)
            with operation_access.operation(self):
                routed = True
                result = self._route()
        except ProjectError as error:
            if not routed and self.command == "POST":
                self._discard_rejected_body()
            status = status_for(error)
            message = str(error)
            if error.path is not None:
                message = message.removesuffix(f" Path: {error.path}")
            self._error(status, error.code, message, None if self.browser_token else error.path, details=error.details)
            return
        if isinstance(result, handoff_export.Download):
            self._send(HTTPStatus.OK, result.payload, handoff_package.MEDIA_TYPE, headers=result.headers())
        elif result is not None:
            self._reply(HTTPStatus.OK, browser_scope.present(result) if self.browser_token else result)

    def _discard_rejected_body(self):
        # ADR-0035: avoid resetting a late Windows POST before the client receives the denial.
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or self.headers.get_all("Transfer-Encoding"):
            return
        try:
            size = int(lengths[0])
            if 0 < size <= 64 * 1024:
                self.connection.settimeout(1)
                self.rfile.read(size)
        except (OSError, ValueError):
            pass

    def _authenticate(self, origins: list[str]) -> bool:
        authorizations = self.headers.get_all("Authorization") or []
        supplied = authorizations[0] if len(authorizations) == 1 else ""
        expected = f"Bearer {self.server.instance.token}"
        if hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
            return True
        scheme, _, token = supplied.partition(" ")
        if scheme != "Local01Browser" or not self.server.browser_sessions.verify(token):
            self._error(HTTPStatus.UNAUTHORIZED, "not_authenticated", "Connect through the local workbench.")
            return False
        if (self.command, self.path) not in _BROWSER_ROUTES:
            self._error(HTTPStatus.FORBIDDEN, "browser_operation", "This operation is unavailable in the browser.")
            return False
        fetch_sites = self.headers.get_all("Sec-Fetch-Site") or []
        if (fetch_sites and fetch_sites != ["same-origin"]) or (self.command == "POST" and not origins):
            self._error(HTTPStatus.FORBIDDEN, "invalid_origin", "Use the workbench from its own origin.")
            return False
        self.browser_token = token
        return True

    def _route(self) -> dict | handoff_export.Download | None:
        if self.command == "GET":
            if self.path == operation_rounds.STATUS:
                return operation_access.status(cli=self.browser_token is None,
                                               opening=self.headers.get_all(owner_identity.INVOCATION) == ["new"])
            if self.path == OPENCODE_LOGIN_ROUTE:
                return self.server.execution.login.status()
            if self.path == IDENTITY_ROUTE:
                if self.browser_token is not None:
                    self.server.browser_sessions.acknowledge(self.browser_token)
                instance = self.server.instance
                return {
                    "address": instance.url,
                    "instance_id": instance.instance_id,
                    "workspace_id": instance.workspace_id,
                }
            if self.path == HEALTH_ROUTE:
                instance = self.server.instance
                return {
                    "status": "ready",
                    "workspace_id": instance.workspace_id,
                    "instance_id": instance.instance_id,
                    "pid": instance.pid,
                }
            if self.path == CATALOG_ROUTE:
                return {**self.server.execution.gds.catalog(), "opencode_public_research": True}
            if self.path == PROJECTS_ROUTE:
                index = self.server.project_index()
                visible = self.browser_token is not None or not operation_access.participation().check()
                result = {"projects": index.scan(visible_only=visible)}
                if self.browser_token is not None:
                    result["root_id"] = self._root_binding(index)
                    navigation.attach(index, result["projects"])
                    result["model_catalog"] = opencode_api.catalog()
                return result
        elif self.command == "POST":
            if getattr(self, "observing", False):
                from . import observations
                return observations.query(self)
            if self.path == kb_service.SCOPE and self.browser_token is None:
                return kb_service.command_scope(self.server.project_index(), self._json_object(4096, object_pairs_hook=_object))
            if self.path == TICKET_ROUTE:
                return operation_access.issue(self)
            if self.path == operation_rounds.END:
                return operation_access.end(self)
            if self.path == TICKET_STATUS_ROUTE:
                ticket = self._string_parameter("ticket")
                return {"connected": self.server.browser_sessions.used(ticket)}
            if self.path == STOP_ROUTE:
                Thread(target=self.server.shutdown, daemon=True).start()
                return {"status": "stopping"}
            if self.path == HANDOFF_REVIEW_ROUTE:
                body = self._json_object(_MAX_BODY, object_pairs_hook=_object)
                project_id = body.get("project_id")
                if self.browser_token is not None and (not isinstance(project_id, str) or not project_id.strip()):
                    raise ProjectError("invalid_request", "Send the ID of the selected project.")
                return handoff_review_request(self.server.project_index(), body)
            if self.path in handoff_actions.ROUTES:
                return handoff_actions.request(
                    self.server.project_index(), self._json_object(_HANDOFF_ACTION_MAX_BODY, object_pairs_hook=_object),
                    project_review, handoff_actions.ROUTES[self.path],
                )
            if self.path in (handoff_prepare.PREPARE_ROUTE, handoff_prepare.PREPARED_ROUTE):
                request = handoff_prepare.prepare if self.path == handoff_prepare.PREPARE_ROUTE else handoff_prepare.read
                return request(self.server.project_index(), self._json_object(_MAX_BODY, object_pairs_hook=_object))
            if self.path in (handoff_confirm.ROUTE, handoff_confirm.RECEIPT_ROUTE):
                request = handoff_confirm.request if self.path == handoff_confirm.ROUTE else handoff_confirm.read_receipt
                return request(self.server.project_index(), self._json_object(_MAX_BODY, object_pairs_hook=_object))
            if self.path == handoff_export.ROUTE:
                return handoff_export.request(self.server.project_index(), self._json_object(_MAX_BODY, object_pairs_hook=_object))
            if self.path == OPENCODE_LOGIN_ROUTE:
                if self._json_object(4096):
                    raise ProjectError("invalid_request", "Send an empty request for the Local 01 sign-in.")
                return self.server.execution.login.open_workspace()
            if self.path in EXECUTION_ROUTES:
                limit = MAX_CHAT_SEND_BODY if self.path == CHAT_SEND_ROUTE else 64 * 1024
                strict = self.path in {delivery_preflight.ROUTE} | delivery_owner.ROUTES | delivery_selection.ROUTES | artifact_catalog.ROUTES | artifact_catalog.OPERATOR_ROUTES | {artifact_lineage.REUSE_ROUTE, artifact_revisions.ROUTE}
                limit = artifact_revisions.MAX_BODY if self.path == artifact_revisions.ROUTE else limit
                body = self._json_object(limit, object_pairs_hook=_object if strict else None)
                return self.server.execution.dispatch(self.path, self.server.project_index(), body)
            if self.path == INTERVIEW_ROUTE:
                return interview_request(self.server.project_index(), self._json_object(_MAX_BODY),
                                         worker_id=self.server.instance.instance_id)
            if self.path == OPTIONS_ROUTE:
                return project_options_request(self.server.project_index(), self._json_object(_MAX_BODY))
            if self.path == OPTION_SOURCE_ROUTE:
                return read_option_source(self.server.project_index(), self._json_object(_MAX_BODY))
            if self.path == OPTION_HISTORY_ROUTE:
                return history_request(self.server.project_index(), self._json_object(_MAX_BODY))
            if self.path == EXECUTOR_ROUTE:
                body = self._json_object(_MAX_BODY)
                fields = ("name", "project_id", "executor")
                if set(body) != set(fields) or any(not isinstance(body[field], str) for field in fields):
                    raise ProjectError("invalid_request", "Send the selected project and its executor.")
                return self.server.project_index().set_executor(body["name"], body["project_id"], body["executor"])
            if self.path == INTAKE_ROUTE:
                body = self._json_object(MAX_INTAKE_BODY)
                submission = IntakeSubmission.from_payload(body)
                return self.server.project_index().submit_intake(
                    body["name"], body["project_id"], submission, include_design_inputs=self.browser_token is not None,
                )
            if self.path == conversation_state.ROUTE:
                return conversation_state.request(self)
            if self.path == navigation.ROUTE:
                body = self._json_object(_MAX_BODY, object_pairs_hook=_object)
                index = self.server.project_index()
                self._check_root_binding(index, body.get("root_id"))
                return navigation.change(index, body)
            if self.path == REMOVE_PROJECT_ROUTE:
                body = self._json_object(_MAX_BODY, object_pairs_hook=_object)
                fields = {"name", "root_id", "directory_id"}
                if set(body) != fields or any(not isinstance(body[field], str) or not body[field] for field in fields):
                    raise ProjectError("invalid_request", "Send the project selected for removal.")
                index = self.server.project_index()
                self._check_root_binding(index, body["root_id"])
                return index.remove_from_workbench(body["name"], body["directory_id"])
            if self.path in (PROJECTS_ROUTE, OPEN_ROUTE):
                index = self.server.project_index()
                expected_project = None
                body = self._json_object(_MAX_BODY)
                create = self.path == PROJECTS_ROUTE
                fields = {"name"} if self.browser_token is None else {"name", "root_id", "project_id"}
                research_fields = ("skip_research", "start_research")
                allowed = fields | (set(research_fields) if create else set())
                if (not fields <= body.keys() <= allowed or not isinstance(body["name"], str)
                        or any(type(body.get(field, False)) is not bool for field in research_fields)):
                    raise ProjectError("invalid_request", "Send the project name and its creation options.")
                if self.browser_token is not None:
                    if (not isinstance(body["root_id"], str)
                            or (body["project_id"] is not None and not isinstance(body["project_id"], str))):
                        raise ProjectError("invalid_request", "Rescan the workbench before selecting a project.")
                    self._check_root_binding(index, body["root_id"])
                    expected_project = body["project_id"]
                visible_only = self.browser_token is not None
                if create:
                    options = {field: body[field] for field in research_fields if field in body}
                    return index.create(body["name"], visible_only=visible_only, **options)
                return index.open(body["name"], expected_id=expected_project, visible_only=visible_only)
        self._error(HTTPStatus.NOT_FOUND, "not_found", "The local operation does not exist.")
        return None

    def _check_root_binding(self, index: ProjectIndex, root_id: str) -> None:
        if root_id != self._root_binding(index):
            raise ProjectError("root_changed", "The project directory changed. Rescan and select a project.")

    @staticmethod
    def _root_binding(index: ProjectIndex) -> str:
        return sha256(os.path.normcase(index.canonical_workspace()).encode("utf-8")).hexdigest()

    def _string_parameter(self, name: str) -> str:
        invalid_request = f"Send a JSON object containing the {name} string."
        body = self._json_object(_MAX_BODY)
        if set(body) != {name} or not isinstance(body[name], str):
            raise ProjectError("invalid_request", invalid_request)
        return body[name]

    def _json_object(self, limit: int, *, object_pairs_hook=None) -> dict:
        lengths = self.headers.get_all("Content-Length") or []
        if (self.headers.get_content_type() != "application/json"
                or self.headers.get_all("Transfer-Encoding") or len(lengths) != 1):
            raise ProjectError("invalid_request", "Send a UTF-8 JSON object with its content length.")
        try:
            size = int(lengths[0])
            if not 1 <= size <= limit:
                raise ValueError
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError
            body = json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs_hook)
        except (ValueError, OSError, RecursionError) as error:
            raise ProjectError("invalid_request", "Send a valid UTF-8 JSON object within the request size limit.") from error
        if not isinstance(body, dict):
            raise ProjectError("invalid_request", "Send a UTF-8 JSON object.")
        if self.browser_token is not None:
            opencode_api.bind(self, body)
            request_policy.check_request(body)
            browser_scope.bind_resume(body, self.server.workspace.record.parent)
        operation_access.before_command(self)
        return body

    def _error(self, status: HTTPStatus, code: str, message: str, path=None, *, details=None) -> None:
        detail = {"code": code, "message": message}
        if path is not None:
            detail["path"] = str(path)
        if details is not None:
            detail["details"] = details
        self._reply(status, {"error": detail})

    def _reply(self, status: HTTPStatus, result: dict) -> None:
        payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
        try:
            self._send(status, payload, "application/json; charset=utf-8")
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            if self.path != kb_service.ROUTE:  # An aborted lookup has no write or receipt to replay.
                raise

    def _send(self, status: HTTPStatus, payload: bytes, media_type: str, policy: str | None = None, *, headers=None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if policy is not None:
            self.send_header("Content-Security-Policy", policy)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)


def serve(workspace_path: str) -> int:
    workspace = Workspace.select(workspace_path)
    with workspace.claim() as acquired:
        if not acquired:
            return 0
        from . import kb_reader_io
        kb_reader_io.configure(workspace.path)
        try:
            server = WorkspaceServer(workspace, PREFERRED_PORT)
        except OSError as error:  # An occupied exclusive port can report either Windows error.
            if error.winerror not in (10013, 10048):
                raise
            server = WorkspaceServer(workspace, 0)
        with server:
            workspace.publish(server.instance)
            try:
                server.serve_forever()
            finally:
                workspace.record.unlink(missing_ok=True)
    return 0
