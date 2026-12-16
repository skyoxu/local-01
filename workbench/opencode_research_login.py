"""Launch native consent for the shared Local 01 ChatGPT account (ADR-0034)."""

from contextlib import contextmanager
import json
import msvcrt
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess
import sys
from threading import Lock

from . import operation_access
from ._private_state import instance_directory
from .execution_intent import CHAT_ROLE, _ID, _check_request, _operation
from .gds_research import RESEARCH_ID, RESEARCH_UNAVAILABLE
from .native import NativeOutcome
from .opencode_native import _environment, _installed_executable
from .opencode_research import CHAT_LOGIN_REQUIRED, LOGIN_REQUIRED
from .opencode_shared_auth import profile
from .paths import ProjectError, attributes, plain_file


COMMAND = "opencode-research-login"
ROUTE = "/api/projects/execution/opencode-research-login"
CHAT_COMMAND = "opencode-chat-login"
CHAT_ROUTE = "/api/projects/chat/opencode-login"
WORKSPACE_COMMAND = "opencode-login"
WORKSPACE_ROUTE = "/api/opencode/login"


_ROUND_ENV = "LOCAL01_LOGIN_ROUND"


def inherited_round():
    return os.environ.get(_ROUND_ENV)


class LoginWindow:
    def __init__(self, workspace):
        self.workspace = workspace
        self.lock = Lock()
        self.running = None

    def launch(self, store, body, *, chat=False):
        _check_request(body, {"name", "project_id", "task_id", "operation_id"})
        task_id = body["task_id"]
        operation = _operation(body)
        if not isinstance(task_id, str) or not _ID.fullmatch(task_id):
            raise ProjectError("opencode_login_scope", "Select the saved OpenCode task.")
        with operation_access.commit():
            task = store.read({"name": store.name, "project_id": store.project_id, "task_id": task_id, "cursor": 0})["task"]
        if task["operation_id"] != operation:
            raise ProjectError("operation_conflict", "Refresh the task before opening sign-in.")
        require_login_task(task, chat=chat)
        scope = {"workspace_id": store.workspace_id, "project_id": store.project_id, "task_id": task_id,
                 "operation_id": operation}
        return {**scope, **self.open_workspace()}

    def status(self):
        with self.lock:
            operation_access.check_write()
            state = self._probe()
            operation_access.check_write()
            return {"workspace_id": self.workspace.id, "status": state}

    def _probe(self):
        from . import opencode_api
        config = opencode_api.catalog()
        if config["mode"] != "subscription":
            return "config_error" if config["error"] else "api_configured"
        if self.running is not None and self.running.poll() is None:
            return "pending"
        try:
            with (
                _installed_executable() as executable,
                profile(instance_directory(), self.workspace.id) as directory,
                _login_lock(directory),
            ):
                env = _environment(directory, token_urlsafe(32), None, directory)
                operation_access.check_write()
                connected = _has_login([str(executable), "auth"], directory, env)
        except ProjectError as error:
            if error.code in {"access_expired", "round_ended", "observer_only"}:
                raise
            return "pending" if error.code == "opencode_login_active" else "unknown"
        except (OSError, NativeOutcome, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return "unknown"
        return "connected" if connected else "disconnected"

    def open_workspace(self):
        _require_subscription()
        with self.lock, operation_access.commit():
            if self.running is not None and self.running.poll() is None:
                raise ProjectError("opencode_login_active", "Complete or close the existing OpenCode sign-in window.")
            executable = Path(sys.executable)
            if executable.name.lower() == "pythonw.exe":
                executable = executable.with_name("python.exe")
            # ADR-0035. The local child is a continuation, not a new login to the next round.
            access = operation_access.participation()
            environment = os.environ.copy()
            if access is not None:
                access.check(write=True)
                environment[_ROUND_ENV] = access.epoch
            checkout = Path(__file__).resolve().parents[1]
            try:
                self.running = subprocess.Popen(
                    [str(executable), "-B", str(checkout / "local01_cli.py"), "--workspace", str(self.workspace.path),
                     WORKSPACE_COMMAND],
                    cwd=checkout, env=environment, creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
            except OSError as error:
                raise ProjectError("opencode_login_incomplete", "Could not open the native ChatGPT sign-in window.") from error
            return {"workspace_id": self.workspace.id, "status": "login_window_started"}


def require_login_task(task, *, chat=False):
    status, diagnostic = task.get("status"), task.get("diagnostic")
    if chat:
        waiting = ((status, diagnostic) == ("paused", CHAT_LOGIN_REQUIRED)
                   and (task.get("run") or {}).get("dispatch_state") == "not_sent")
        legacy = (status, diagnostic) == ("unavailable", "provider_free_limit") and bool(task.get("session_id"))
        if task.get("executor") == "opencode" and task.get("role") == CHAT_ROLE and (waiting or legacy):
            return
        raise ProjectError("opencode_login_scope", "Select a blocked OpenCode conversation.")
    legacy_unsent = (not task.get("session_id") and (task.get("run") or {}).get("dispatch_state") == "not_sent"
                     and (status, diagnostic) in (("retryable", RESEARCH_UNAVAILABLE),
                                                  ("unavailable", "executor_not_installed")))
    if (task.get("executor") != "opencode" or (task.get("gds") or {}).get("workflow_id") != RESEARCH_ID
            or not (legacy_unsent or (status, diagnostic) == ("retryable", LOGIN_REQUIRED))):
        raise ProjectError("opencode_login_scope", "Select a blocked OpenCode public research task.")


def open_login(instance, task, *, chat=False):
    require_login_task(task, chat=chat)
    root = instance_directory()
    path = root / "tasks" / task["task_id"]
    if Path(task["directory"]) != path:
        raise ProjectError("opencode_login_scope", "The saved task does not match the private login directory.")
    return {**open_workspace_login(instance), "task_id": task["task_id"]}


@contextmanager
def _login_lock(directory):
    path = directory / "login.lock"
    if attributes(path) is not None and not plain_file(path, single_link=True):
        raise ProjectError("opencode_shared_auth_scope", "The Local 01 sign-in lock could not be verified.")
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ProjectError("opencode_login_active", "Complete or close the existing Local 01 sign-in window.") from error
        try:
            yield
        finally:
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def _has_login(command, directory, env):
    listing = subprocess.run(
        [*command, "list", "--format", "json", "--standalone", "--log-level", "none"],
        cwd=directory, env=env, capture_output=True, check=True, timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    providers = json.loads(listing.stdout)
    if not isinstance(providers, list):
        raise ValueError("Invalid OpenCode auth list")
    return any(p["id"] == "openai" and _connected(p["connections"]) for p in providers)


def _require_subscription():
    from . import opencode_api
    if opencode_api.catalog()["mode"] != "subscription":
        raise ProjectError("opencode_mode", "ChatGPT sign-in requires subscription mode.")


def open_workspace_login(instance):
    _require_subscription()
    workspace_id = instance.workspace_id
    instance.check_operator()
    try:
        with (
            _installed_executable() as executable,
            profile(instance_directory(), workspace_id) as directory,
            _login_lock(directory),
        ):
            env = _environment(directory, token_urlsafe(32), None, directory)
            command = [str(executable), "auth"]
            instance.check_operator()
            connected = _has_login(command, directory, env)
            instance.check_operator()
            if connected:
                return {"status": "login_already_connected", "workspace_id": workspace_id}
            result = subprocess.run([*command, "login", "openai", "--standalone", "--method", "chatgpt-browser"],
                                    cwd=directory, env=env, check=False)
    except NativeOutcome as error:
        raise ProjectError(error.diagnostic, "The Local 01 OpenCode sign-in profile could not be verified.") from error
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        raise ProjectError("opencode_login_incomplete", "Could not check the Local 01 ChatGPT sign-in.") from error
    instance.check_operator()
    if result.returncode:
        raise ProjectError("opencode_login_incomplete", "Native OpenCode sign-in was not completed.")
    return {"status": "login_completed", "workspace_id": workspace_id}


def _connected(connections):
    return isinstance(connections, list) and len(connections) == 1 and (
        isinstance(connections[0], dict) and connections[0].get("type") == "credential" and connections[0].get("method") == "oauth"
        and not connections[0].get("status")
    )
