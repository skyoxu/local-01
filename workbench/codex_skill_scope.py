"""Verify the task-selected Codex skill and its native activation (AD-4, ADR-0031)."""

from collections import deque
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import stat
import subprocess
from threading import Event, Thread
from time import monotonic
from uuid import UUID

from .native import NativeOutcome
from .paths import ProjectError, attributes, pin_directory, pin_project_file


_MAX_LINE = 2 * 1024 * 1024


class MissingThreadRollout(ValueError):
    pass


class CodexRequestError(ValueError):
    def __init__(self, code, detail):
        super().__init__("The Codex app-server rejected the request.")
        self.code = code
        self.detail = detail


@contextmanager
def codex_app_server(executable, flags, directory, env, *, streaming=False):
    with subprocess.Popen(
        [str(executable), *flags, "app-server", "--stdio"], cwd=directory, env=env, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
    ) as process:
        lines = Queue(maxsize=32)
        closing = Event()
        pending = deque()

        def enqueue(line):
            while not closing.is_set():
                try:
                    lines.put(line, timeout=0.15)
                    return
                except Full:
                    continue

        def receive():
            try:
                while not closing.is_set() and (line := process.stdout.readline(_MAX_LINE + 1)):
                    if len(line) > _MAX_LINE:
                        break
                    enqueue(line)
            finally:
                enqueue(None)

        reader = Thread(target=receive, daemon=True)
        reader.start()
        request_id = 0

        def send(message):
            process.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
            process.stdin.flush()

        def request(method, params, *, capture=False):
            nonlocal request_id
            request_id += 1
            send({"id": request_id, "method": method, "params": params})
            deadline = monotonic() + 15
            while monotonic() < deadline:
                line = lines.get(timeout=max(0.001, deadline - monotonic()))
                if line is None:
                    break
                response = json.loads(line)
                if response.get("id") == request_id:
                    error = response.get("error")
                    if isinstance(error, dict):
                        raise CodexRequestError(error.get("code"), error.get("message"))
                    return response["result"]
                if capture:
                    pending.append(response)
                    if len(pending) > 32:
                        raise ValueError("Too many events before Codex acknowledges the turn.")
            raise ValueError("Missing Codex app-server response.")

        def notifications(stop):
            deadline = monotonic() + 180
            while monotonic() < deadline and not stop.is_set():
                if pending:
                    yield pending.popleft()
                    continue
                try:
                    line = lines.get(timeout=0.15)
                except Empty:
                    continue
                if line is None:
                    break
                yield json.loads(line)

        try:
            request("initialize", {"clientInfo": {"name": "local01", "version": "0.1.0"}})
            send({"method": "initialized"})
            yield (request, notifications, process) if streaming else request
        finally:
            closing.set()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            reader.join(timeout=2)


def _catalog(request, directory):
    catalogs = request("skills/list", {"cwds": [str(directory)], "forceReload": True})["data"]
    if not isinstance(catalogs, list) or len(catalogs) != 1 or catalogs[0]["errors"] != []:
        raise ValueError("Unverified native skill catalog.")
    skills = catalogs[0]["skills"]
    for skill in skills:
        if (not isinstance(skill["name"], str) or type(skill["enabled"]) is not bool
                or not isinstance(skill["path"], str) or not Path(skill["path"]).is_absolute()):
            raise ValueError("Unverified native skill location.")
    return skills


def selected_skill_flags(executable, flags, directory, env, selected):
    try:
        with codex_app_server(executable, flags, directory, env) as request:
            available = _catalog(request, directory)
        other_paths = sorted({skill["path"] for skill in available if Path(skill["path"]) != selected})
        disabled = ",".join("{path=" + json.dumps(path, ensure_ascii=False) + ",enabled=false}" for path in other_paths)
        constrained = [*flags, "-c", "skills.config=[" + disabled + "]"]
        if len(subprocess.list2cmdline([str(executable), *constrained])) > 28_000:
            raise ValueError("Scoped skill settings exceed the Windows command-line budget.")
        with codex_app_server(executable, constrained, directory, env) as request:
            enabled = [skill for skill in _catalog(request, directory) if skill["enabled"]]
        if len(enabled) != 1 or Path(enabled[0]["path"]) != selected or enabled[0]["name"] != selected.parent.name:
            raise ValueError("Codex does not expose exactly the pinned GDS skill.")
        return constrained
    except (Empty, OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError) as error:
        raise NativeOutcome("unavailable", "codex_native_skill_unverified") from error


def cached_search_allowed(executable, flags, directory, env):
    try:
        with codex_app_server(executable, flags, directory, env) as request:
            mode = request("config/read", {"cwd": str(directory), "includeLayers": False})["config"]["web_search"]
            requirements = request("configRequirements/read", {})["requirements"]
        allowed = None if requirements is None else requirements["allowedWebSearchModes"]
        return mode in (None, "cached") and (allowed is None or isinstance(allowed, list) and "cached" in allowed)
    except (Empty, OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError):
        return False


def _date_directories(root, pattern):
    for path in root.iterdir():
        if not re.fullmatch(pattern, path.name):
            continue
        try:
            info = attributes(path)
        except ProjectError:
            # Never traverse Windows junctions or other reparse points.
            continue
        if info is not None and stat.S_ISDIR(info.st_mode):
            yield path


@contextmanager
def _rollout(env, session_id):
    if str(UUID(session_id)) != session_id:
        raise ValueError("The native session ID is not canonical.")
    home = Path(env.get("CODEX_HOME", str(Path.home() / ".codex")))
    if not home.is_absolute():
        raise ValueError("The Codex history directory is not absolute.")
    root = home / "sessions"
    with ExitStack() as stack:
        for directory in reversed(root.parents):
            stack.enter_context(pin_directory(directory))
        if attributes(root) is None:
            raise MissingThreadRollout("The pinned Codex home has no sessions directory.")
        stack.enter_context(pin_directory(root))
        records = []
        for year in _date_directories(root, r"[0-9]{4}"):
            with pin_directory(year) as pinned_year:
                for month in _date_directories(pinned_year, r"[0-9]{2}"):
                    with pin_directory(month) as pinned_month:
                        for day in _date_directories(pinned_month, r"[0-9]{2}"):
                            with pin_directory(day) as pinned_day:
                                records.extend(pinned_day.glob(f"rollout-*-{session_id}.jsonl"))
        if not records:
            raise MissingThreadRollout("No exact Codex session rollout was found.")
        if len(records) != 1:
            raise ValueError("Ambiguous exact Codex session rollout.")
        record = records[0]
        for folder in reversed(record.parent.relative_to(root).parents):
            if folder.parts:
                stack.enter_context(pin_directory(root / folder))
        stack.enter_context(pin_directory(record.parent))
        with pin_project_file(record) as path, path.open("rb") as stream:
            yield stream


def verify_saved_thread(executable, flags, directory, env, session_id):
    """Check only the exact thread and directory. A generic native error is inconclusive."""
    try:
        with codex_app_server(executable, flags, directory, env) as request:
            result = request("thread/read", {"threadId": session_id, "includeTurns": False})
        thread = result["thread"]
        if (thread["id"] != session_id or not isinstance(thread["cwd"], str)
                or Path(thread["cwd"]) != directory or thread.get("turns")):
            raise NativeOutcome("unavailable", "session_mismatch")
    except CodexRequestError as error:
        if error.code == -32600 and error.detail == f"thread not loaded: {session_id}":
            try:
                with _rollout(env, session_id):
                    pass
            except MissingThreadRollout:
                raise NativeOutcome("missing_session", "codex_history_missing") from error
            except (OSError, ValueError, ProjectError):
                pass
        raise NativeOutcome("paused", "outcome_unknown") from error
    except (Empty, OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError) as error:
        raise NativeOutcome("paused", "outcome_unknown") from error


@dataclass(frozen=True)
class RolloutBoundary:
    device: int
    inode: int
    size: int

    @classmethod
    def from_stream(cls, stream):
        info = os.fstat(stream.fileno())
        return cls(info.st_dev, info.st_ino, info.st_size)


def capture_rollout_boundary(env, session_id):
    try:
        with _rollout(env, session_id) as stream:
            return RolloutBoundary.from_stream(stream)
    except (OSError, ValueError, TypeError, AttributeError, ProjectError) as error:
        raise NativeOutcome("unavailable", "codex_native_skill_unverified") from error


def _turn_activation(stream, expected, offset):
    retained = None
    current_turn = None
    starts = 0
    active = {}
    while line := stream.readline(_MAX_LINE + 1):
        if len(line) > _MAX_LINE:
            raise ValueError("Oversized native rollout item.")
        event = json.loads(line)
        kind, payload = event["type"], event["payload"]
        if kind == "event_msg" and payload.get("type") == "task_started":
            start = stream.tell() - len(line)
            fresh = start >= offset
            starts += int(fresh)
            turn_id = payload["turn_id"]
            if str(UUID(turn_id)) != turn_id:
                raise ValueError("The rollout turn ID is not canonical.")
            active = {"turn": turn_id, "fresh": fresh, "context": False, "skill": False}
        elif active and kind == "turn_context" and payload.get("turn_id") == active["turn"]:
            active["context"] = True
        elif active.get("context") and kind == "response_item" and payload.get("role") == "user":
            active["skill"] |= any(part.get("type") == "input_text" and part.get("text") == expected
                                   for part in payload.get("content", ()))
        elif (active.get("context") and kind == "event_msg" and payload.get("type") == "task_complete"
              and payload.get("turn_id") == active["turn"]):
            if active["fresh"]:
                current_turn = active
            elif active["skill"] and retained is None:
                retained = active["turn"]
            active = {}
    if starts != 1 or current_turn is None:
        raise ValueError("No single completed native turn followed the saved execution boundary.")
    activation = current_turn["turn"] if current_turn["skill"] else retained
    if activation is None:
        raise ValueError("The pinned skill body was absent from the selected native turns.")
    return {"activation": "new" if current_turn["skill"] else "retained",
            "turn_id": current_turn["turn"], "activation_turn_id": activation}


def verify_native_skill(env, session_id, selected, body, boundary=None):
    try:
        expected = (f"<skill>\n<name>{selected.parent.name}</name>\n<path>{selected}</path>\n"
                    + body.decode("utf-8").strip() + "\n\n</skill>")
        with _rollout(env, session_id) as stream:
            current = RolloutBoundary.from_stream(stream)
            if boundary is not None and (
                current.device != boundary.device or current.inode != boundary.inode or current.size <= boundary.size
            ):
                raise ValueError("The original native rollout did not advance.")
            activation = _turn_activation(stream, expected, 0 if boundary is None else boundary.size)
        return {"proof": "codex_native_rollout", "skill_sha256": sha256(body).hexdigest(), **activation}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ProjectError) as error:
        raise NativeOutcome("paused", "codex_native_skill_unverified") from error
