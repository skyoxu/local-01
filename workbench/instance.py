"""Discover and authenticate the one loopback service for a Windows workspace (AD-2)."""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
import tomllib

from ._private_state import instance_directory
from .paths import ProjectError, plain_file, validate_name
from .projects import ProjectIndex


LOOPBACK = "127.0.0.1"
PROJECT_DIRECTORY = "gdd-projects"
DEFAULT_WORKSPACE = Path(__file__).resolve().parents[1]
ROUND_HEADER = "X-Local01-Command-Round"
INVOCATION = "X-Local01-Command-Session"
HEALTH_ROUTE = "/api/health"
PROJECTS_ROUTE = "/api/projects"
OPEN_ROUTE = "/api/projects/open"
EXECUTOR_ROUTE = "/api/projects/executor"


@dataclass(frozen=True)
class Instance:
    workspace_id: str
    instance_id: str
    port: int
    pid: int
    token: str

    @property
    def url(self) -> str:
        return f"http://{LOOPBACK}:{self.port}"

    def command(self, *, observe=False, expected=None):
        """Bind only this CLI invocation. Discovery, pairing and later commands stay independent (ADR-0035)."""
        from .operation_rounds import STATUS
        fields = {name: getattr(self, name) for name in Instance.__annotations__}
        client = Instance(**fields) if expected is None else CommandInstance(**fields, epoch=expected)
        with client._response("GET", STATUS, None, 12, opening=True) as response:
            status = json.load(response)
        if status["role"] != "operator" and not observe:
            raise ProjectError("observer_only", "Read-only observer. Only the operator can run this command.")
        return CommandInstance(**fields, epoch=status["epoch"], observing=status["role"] == "observer",
                               session=status.get("command_session"))

    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"}

    @contextmanager
    def _response(self, method, route, body, timeout, *, opening=False):
        headers = self._headers()
        if opening:
            headers[INVOCATION] = "new"
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        with closing(http.client.HTTPConnection(LOOPBACK, self.port, timeout=timeout)) as connection:
            connection.request(method, route, body=payload, headers=headers)
            with connection.getresponse() as response:
                if response.status >= 400:
                    error = json.load(response)["error"]
                    path = error.get("path")
                    raise ProjectError(error["code"], error["message"], Path(path) if path else None,
                                       details=error.get("details"))
                yield response

    def request(self, method: str, route: str, body: dict | None = None, *, timeout: float = 12) -> dict:
        with self._response(method, route, body, timeout) as response:
            return json.load(response)

    def download(self, method, route, body, media_type, *, timeout=12):
        with self._response(method, route, body, timeout) as response:
            if response.status != 200 or response.headers.get_content_type() != media_type or response.length is None:
                raise ProjectError("invalid_handoff_download", "The local service did not send a complete handoff ZIP.")
            return response.read(), response.headers


@dataclass(frozen=True)
class CommandInstance(Instance):
    epoch: str
    observing: bool = False
    session: str | None = field(default=None, repr=False)

    def __post_init__(self):
        if not isinstance(self.epoch, str) or not re.fullmatch("[0-9a-f]{32}", self.epoch):
            raise ProjectError("round_ended", "This round could not be verified. Sign in again.")

    def _headers(self):
        headers = {**super()._headers(), ROUND_HEADER: self.epoch}
        if self.session:
            headers[INVOCATION] = self.session
        return headers

    def request(self, *args, **kwargs):
        result = super().request(*args, **kwargs)
        if self.observing:
            result["role"] = "observer"
        return result

    def check_operator(self):
        from .operation_rounds import STATUS
        status = self.request("GET", STATUS)
        if status["role"] != "operator" or status["epoch"] != self.epoch:
            raise ProjectError("observer_only", "Only the current operator can launch sign-in.")


@dataclass(frozen=True)
class Workspace:
    path: Path
    id: str
    record: Path

    @classmethod
    def select(cls, path: os.PathLike[str] | str) -> Workspace:
        workspace = ProjectIndex(path).canonical_workspace()
        if not workspace.is_dir():
            raise ProjectError("invalid_workspace", "Choose an existing workspace directory and retry.", workspace)
        project_root_for(workspace)
        workspace_id = hashlib.sha256(os.path.normcase(workspace).encode("utf-8")).hexdigest()
        store = instance_directory()
        return cls(workspace, workspace_id, store / f"{workspace_id}.json")

    def find_instance(self) -> Instance | None:
        try:
            if not plain_file(self.record, single_link=True):
                return None
            with self.record.open(encoding="utf-8") as stream:
                record = json.loads(stream.read(4096))
            if record["workspace_id"] != self.id:
                return None
            if not re.fullmatch(r"[a-f0-9]{32}", record["instance_id"]):
                return None
            if not re.fullmatch(r"[A-Za-z0-9_-]{43}", record["token"]):
                return None
            if type(record["port"]) is not int or not 1 <= record["port"] <= 65535:
                return None
            if type(record["pid"]) is not int or record["pid"] <= 0:
                return None
            instance = Instance(**record)
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return instance if self.verify_instance(instance) else None

    def verify_instance(self, instance: Instance) -> bool:
        try:
            health = instance.request("GET", HEALTH_ROUTE, timeout=1)
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, ProjectError):
            return False
        return health == {
            "status": "ready",
            "workspace_id": self.id,
            "instance_id": instance.instance_id,
            "pid": instance.pid,
        }

    @contextmanager
    def claim(self):
        """Elect one owner for a canonical workspace within this Windows desktop session."""
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateMutexW
        create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        create.restype = wintypes.HANDLE
        wait = kernel.WaitForSingleObject
        wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        wait.restype = wintypes.DWORD
        release = kernel.ReleaseMutex
        release.argtypes = (wintypes.HANDLE,)
        release.restype = wintypes.BOOL
        close = kernel.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL

        name = f"Local\\Local01-Workbench-{self.id}"
        handle = create(None, False, name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            result = wait(handle, 0)
            acquired = result in (0x00, 0x80)
            if not acquired and result != 0x102:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                yield acquired
            finally:
                if acquired:
                    release(handle)
        finally:
            close(handle)

    def publish(self, instance: Instance) -> None:
        plain_file(self.record, single_link=True)
        with NamedTemporaryFile(mode="wt", encoding="utf-8", newline="\n",
                                dir=self.record.parent, delete=False) as stream:
            path = Path(stream.name)
            try:
                json.dump(asdict(instance), stream)
                stream.close()
                os.replace(path, self.record)
            finally:
                path.unlink(missing_ok=True)



def project_root_for(workspace: Path) -> Path:
    config = workspace / "local01.toml"
    selected = PROJECT_DIRECTORY
    if plain_file(config, single_link=True):
        try:
            with config.open("rb") as stream:
                content = stream.read(65_537)
            if len(content) > 65_536:
                raise ValueError("Configuration exceeds 64 KiB.")
            selected = tomllib.loads(content.decode("utf-8")).get("projects_root", selected)
        except (OSError, ValueError) as error:
            raise ProjectError("invalid_config", f"Could not read the project root configuration: {error}", config) from error
    if not isinstance(selected, str) or not selected:
        raise ProjectError("invalid_config", "Specify a relative projects_root.", config)
    relative = Path(selected)
    if relative.anchor or not relative.parts:
        raise ProjectError("invalid_config", "Specify a relative projects_root.", config)
    for path_part in relative.parts:
        validate_name(path_part)
    root = ProjectIndex(workspace / relative).canonical_workspace()
    if not root.is_relative_to(workspace) or root == workspace:
        raise ProjectError("unsafe_path", "The project directory must stay inside this workspace.")
    return root


def find_instance(workspace: os.PathLike[str] | str) -> Instance | None:
    """Return a verified same-user instance for the selected workspace, if available."""
    return Workspace.select(workspace).find_instance()


def ensure_instance(workspace: os.PathLike[str] | str = DEFAULT_WORKSPACE) -> Instance:
    """Return a verified instance, starting a windowless owner if needed."""
    selected = Workspace.select(workspace)
    existing = selected.find_instance()
    if existing is not None:
        return existing
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    process = subprocess.Popen(
        [str(executable), "-B", "-m", "workbench", "_serve", str(selected.path)],
        cwd=DEFAULT_WORKSPACE,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    deadline = time.monotonic() + 8
    with process.stderr as diagnostics:
        while time.monotonic() < deadline:
            instance = selected.find_instance()
            if instance is not None:
                return instance
            status = process.poll()
            if status not in (None, 0):
                try:
                    error = json.loads(diagnostics.read())["error"]
                    raise ProjectError(error["code"], error["message"])
                except (ValueError, KeyError, TypeError):
                    raise ProjectError("service_unavailable", f"The workspace service exited with status {status}.")
            time.sleep(0.05)
    raise ProjectError(
        "service_unavailable", "Could not verify the workspace service. Check workspace access and retry.",
        selected.path,
    )
