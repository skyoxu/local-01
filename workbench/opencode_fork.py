"""Pin the completed OpenCode turn and fork its prefix in private storage (AD-3, ADR-0034)."""

from contextlib import ExitStack
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from . import execution_results, execution_runs
from ._private_state import task_directory
from .execution_intent import _ID
from .native import NativeOutcome
from .opencode_native import NativeHTTPError, _native_session, _server, _ready_scope, _SESSION
from .paths import ProjectError


def mismatch():
    return ProjectError("chat_fork_unverified", "The saved OpenCode reply boundary could not be verified.")


def boundary(store, connection, task, reply):
    run = execution_runs.read(connection, store.scope, task)
    if not run or not _ID.fullmatch(task["task_id"]):
        raise mismatch()
    receipt = connection.execute(
        """SELECT * FROM executor_result_write WHERE workspace_id=? AND project_id=? AND task_id=?
           AND operation_id=? AND generation=? AND published=1""",
        (*store.scope, task["task_id"], task["operation_id"], run["generation"]),
    ).fetchone()
    name = execution_results.artifact_key(task["operation_id"], run["generation"]) + ".result.json"
    source = store.private_root / "tasks" / task["task_id"]
    if (not receipt or receipt["owner"] != execution_results._owner(task, run, name)
            or source != Path(task["directory"]) or not _SESSION.fullmatch(task["session_id"] or "")):
        raise mismatch()
    with ExitStack() as locked:
        pinned = locked.enter_context(task_directory(store.private_root, source, create=False))
        data = execution_results._read_bytes(pinned / name, execution_results.MAX_RESULT_BYTES, locked)
        if not data or len(data) != receipt["byte_count"] or sha256(data).hexdigest() != receipt["digest"]:
            raise mismatch()
        result = json.loads(data)
    if result.get("text") != reply:
        raise mismatch()
    idle = [m["id"] for m in result.get("messages", []) if m.get("type") == "idle" and m.get("outcome") == "succeeded"]
    if len(idle) != 1 or not _SESSION.fullmatch(idle[0]):
        raise mismatch()
    return idle[0]


def _transcript(api, session):
    data = api.request("GET", f"/api/experimental/session/{session}/export", timeout=15, max_bytes=64 * 1024 * 1024)
    if data["info"]["id"] != session or not isinstance(data["messages"], list):
        raise mismatch()
    return data


def _body(message):
    return {key: value for key, value in message.items() if key != "id"}


def fork(store, task, anchor, thread_id, stop):
    from .operation_access import check_write
    check_write()
    # Both temporary servers are loopback-only and closed by _server on every exit.
    work = SimpleNamespace(store=store, task=task, stop=stop, offline=True, artifact_key="fork-" + uuid4().hex,
                           track_native=lambda process: None)
    source = store.private_root / "tasks" / task["task_id"]
    target = store.private_root / "tasks" / thread_id
    with task_directory(store.private_root, source, create=False) as directory, _server(work, directory, None) as api:
        _ready_scope(api, None, stop)
        session = _native_session(api, directory, task["session_id"])
        data = _transcript(api, session)
        messages = data["messages"]
        positions = [i for i, msg in enumerate(messages) if msg["id"] == anchor and msg["type"] == "idle"
                     and msg.get("outcome") == "succeeded"]
        if len(positions) != 1:
            raise mismatch()
        # Never import any later message, other session, task database, or authentication material.
        data["messages"] = messages[:positions[0] + 1]
        data["info"].pop("fork", None)
        data["info"].pop("parentID", None)
    check_write()
    with task_directory(store.private_root, target, create=True) as directory, _server(work, directory, None) as api:
        _ready_scope(api, None, stop)
        check_write()
        imported = api.request("POST", "/api/experimental/session/import", data, timeout=20)
        if imported["id"] != session or stop.is_set():
            raise mismatch()
        _native_session(api, directory, session)
        check_write()
        child = api.request("POST", f"/api/session/{session}/fork", {}, timeout=20)
        if (child["id"] == session or not child["id"] or child["fork"]["sessionID"] != session
                or child["fork"]["boundary"] != {"type": "through", "messageID": anchor}):
            raise mismatch()
        new_id = _native_session(api, directory, child["id"])
        copied = _transcript(api, new_id)["messages"]
        if len(copied) != len(data["messages"]) or any(
                _body(a) != _body(b) for a, b in zip(copied, data["messages"])):
            raise mismatch()
        return new_id


NATIVE_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, NativeOutcome, NativeHTTPError, HTTPException)
