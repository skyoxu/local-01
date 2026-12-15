"""Verify ownership of a private native result before restoring only its receipt (AD-3, ADR-0031)."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import execution_runs
from ._private_state import task_directory
from .execution_intent import _json
from .paths import ProjectError, attributes, pin_project_file, plain_file


MAX_RESULT_BYTES = 16 * 1024 * 1024
REVIEW = "write_outcome_review"
_OWNER = ("workspace_id", "project_id", "task_id", "operation_id", "role", "base_revision",
          "executor", "directory", "session_id")


@dataclass(frozen=True)
class Observation:
    payload: dict | None = None
    prompt: str | None = None
    difference: dict | None = None


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_result_write (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, generation INTEGER NOT NULL, owner TEXT NOT NULL,
           digest TEXT NOT NULL, byte_count INTEGER NOT NULL, published INTEGER NOT NULL DEFAULT 0,
           PRIMARY KEY (workspace_id, project_id, task_id, operation_id, generation))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_result_review (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, generation INTEGER NOT NULL, difference TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, task_id, operation_id, generation))"""
    )


def artifact_key(operation_id, generation):
    operation = sha256(operation_id.encode("ascii")).hexdigest()
    return f"{operation}.r{generation}" if generation else operation


def _addresses(scope, task, run):
    generation = run["generation"] if run is not None else -1
    return (*scope, task["task_id"], task["operation_id"], generation)


def _owner(task, run, name):
    return _json({**{key: task[key] for key in _OWNER}, "generation": run["generation"],
                  "input_sha256": sha256(run["prompt"].encode("utf-8")).hexdigest(), "target": name})


def _write_result(directory, name, data):
    with NamedTemporaryFile(dir=directory, prefix=".executor-", suffix=".tmp", delete=False) as output:
        temporary = Path(output.name)
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    # Windows rename never overwrites a racing result. Keep failed staging
    # evidence private for local inspection; no web-triggered unlink.
    os.rename(temporary, directory / name)


def _permit_staging(work, row, run):
    # A stop blocks publication, not private retention of the original, already sent result.
    permitted = ("paused",) if work.recovered else ("running", "stopping")
    if (run is None or not run["uncertain"] or run["prompt"] != work.prompt
            or row["session_id"] is None or row["status"] not in permitted
            or any(row[key] != work.task[key] for key in _OWNER)):
        raise ProjectError("result_owner_missing", "The result does not belong to this original dispatch.")


def stage(work, directory, value):
    data = _json(value).encode("utf-8")
    if len(data) > MAX_RESULT_BYTES:
        raise ProjectError("result_too_large", "The original execution result exceeds the local size limit.")
    name = work.artifact_key + ".result.json"
    store = work.store
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, work.task)
        run = execution_runs.read(connection, store.scope, row)
        _permit_staging(work, row, run)
        connection.execute(
            """INSERT INTO executor_result_write
               (workspace_id,project_id,task_id,operation_id,generation,owner,digest,byte_count)
               VALUES (?,?,?,?,?,?,?,?)""",
            (*_addresses(store.scope, row, run), _owner(row, run, name), sha256(data).hexdigest(), len(data)),
        )
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, work.task)
        _permit_staging(work, row, execution_runs.read(connection, store.scope, row))
        _write_result(directory, name, data)


def _read_bytes(path, limit, locked):
    if not plain_file(path, single_link=True):
        return None
    pinned = locked.enter_context(pin_project_file(path, protect_contents=True))
    with pinned.open("rb") as stream:
        return stream.read(limit + 1)


def _difference(name, reason, expected=None, observed=None):
    return Observation(difference={"target": name, "reason": reason, "expected": expected, "observed": observed})


@contextmanager
def inspect(store, task):
    """Verify and hold the original input and result through the receipt transaction."""
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        run = execution_runs.read(connection, store.scope, row)
        receipt = connection.execute(
            """SELECT * FROM executor_result_write WHERE workspace_id=? AND project_id=? AND task_id=?
               AND operation_id=? AND generation=?""",
            _addresses(store.scope, row, run),
        ).fetchone()
        review = review_details(connection, store.scope, row, run) or {}
    with ExitStack() as locked:
        if review.get("reason") == "search_dispatch_unverified":
            # Removing a legacy intent cannot prove the old provider call was never sent.
            yield Observation(difference=review)
            return
        require_input = review.get("reason") == "input_mismatch" or review.get("require_input", False)
        observed = _inspect_files(store, row, run, receipt, locked, require_input)
        yield observed


def _inspect_files(store, row, run, receipt, locked, require_input=False):
    if receipt is not None and run is not None and not run["uncertain"]:
        return _difference(artifact_key(row["operation_id"], run["generation"]) + ".result.json", "owner_mismatch")
    if receipt is not None and receipt["published"]:
        return Observation()

    generation = run["generation"] if run else 0
    key = artifact_key(row["operation_id"], generation)
    name = key + ".result.json"
    directory = store.private_root / "tasks" / row["task_id"]
    if Path(row["directory"]) != directory:
        return _difference(name, "unverified_directory")
    if receipt is not None and (run is None or receipt["owner"] != _owner(row, run, name)):
        return _difference(name, "owner_mismatch")

    try:
        if any(attributes(path) is None for path in (directory.parent, directory)):
            if require_input and receipt is None:
                return _difference(name, "input_mismatch")
            return _difference(name, "target_missing") if receipt is not None else Observation()
        pinned = locked.enter_context(task_directory(store.private_root, directory, create=False))
        output = _read_bytes(pinned / name, MAX_RESULT_BYTES, locked)
        if receipt is None:
            if output is not None:
                return _difference(name, "unregistered_target")
            intent = pinned / (key + ".research-query.json")
            if run and not run["uncertain"] and attributes(intent) is not None:
                try:
                    marker = json.loads(_read_bytes(intent, 4096, locked) or b"null")
                except (ValueError, RecursionError):
                    marker = None
                if not (isinstance(marker, dict) and marker.get("dispatch") == "intent_recorded"
                        and marker.get("guard") == "before_send"):
                    return _difference(intent.name, "search_dispatch_unverified")
            source = pinned / (key + ".input.txt")
            if (run and (require_input or attributes(source) is not None)
                    and _read_bytes(source, 8192, locked) != run["prompt"].encode("utf-8")):
                return _difference(name, "input_mismatch")
            return Observation()
        expected = {"bytes": receipt["byte_count"], "sha256": receipt["digest"]}
        if output is None:
            return _difference(name, "target_missing", expected)
        if len(output) > MAX_RESULT_BYTES:
            return _difference(name, "target_too_large", expected, {"minimum_bytes": len(output)})
        observed = {"bytes": len(output), "sha256": sha256(output).hexdigest()}
        if observed != expected:
            return _difference(name, "target_changed", expected, observed)
        prompt = run["prompt"]
        written_input = _read_bytes(pinned / (key + ".input.txt"), 8192, locked)
        if written_input != prompt.encode("utf-8"):
            return _difference(name, "input_mismatch")
    except (OSError, ProjectError):
        return _difference(name, "unsafe_or_unreadable_target")

    try:
        payload = json.loads(output)
    except (UnicodeError, ValueError):
        return _difference(name, "invalid_result")
    if not isinstance(payload, dict):
        return _difference(name, "invalid_result")
    return Observation(payload=payload, prompt=prompt)


def review(store, task, difference):
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        run = execution_runs.read(connection, store.scope, row)
        card = store._card(connection, row)
        retryable = execution_runs.can_retry_unsent(card)
        if row["status"] != "paused" and not retryable:
            return card
        existing = review_details(connection, store.scope, row, run)
        if retryable:
            difference = {**difference, "resume": [row["status"], row["diagnostic"]]}
        if existing and run is not None and not run["uncertain"]:
            if row["diagnostic"] == REVIEW and "resume" in existing:
                difference = {**difference, "resume": existing["resume"]}
            if difference["reason"] != "input_mismatch" and (existing["reason"] == "input_mismatch" or existing.get("require_input")):
                difference = {**difference, "require_input": True}
        if existing == difference and row["diagnostic"] == REVIEW:
            return store._card(connection, row)
        connection.execute(
            """INSERT INTO executor_result_review VALUES (?,?,?,?,?,?)
               ON CONFLICT(workspace_id,project_id,task_id,operation_id,generation) DO UPDATE
               SET difference=excluded.difference""",
            (*_addresses(store.scope, row, run), _json(difference)),
        )
        store._update(connection, row["task_id"], status="paused", diagnostic=REVIEW)
        return store._record(connection, row["task_id"])


def clear_unsent_review(store, task):
    """A clean reinspection restores explicit retry, never sends from a review action."""
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        run = execution_runs.read(connection, store.scope, row)
        if (row["status"] != "paused" or row["diagnostic"] != REVIEW or run is None or run["uncertain"]
                or execution_runs.observe_process(run) in ("active", "unknown")
                or not task.get("write_review") or review_details(connection, store.scope, row, run) != task["write_review"]):
            return store._card(connection, row)
        status, diagnostic = task["write_review"].get("resume", ["paused", execution_runs.NOT_SENT])
        if not execution_runs.can_retry_unsent({**task, "status": status, "diagnostic": diagnostic}):
            return store._card(connection, row)
        store._update(connection, row["task_id"], status=status, diagnostic=diagnostic)
        return store._record(connection, row["task_id"])


def review_details(connection, scope, task, run):
    saved = connection.execute(
        """SELECT difference FROM executor_result_review WHERE workspace_id=? AND project_id=? AND task_id=?
           AND operation_id=? AND generation=?""",
        _addresses(scope, task, run),
    ).fetchone()
    return json.loads(saved["difference"]) if saved is not None else None


def publish(connection, scope, task, run):
    connection.execute(
        """UPDATE executor_result_write SET published=1 WHERE workspace_id=? AND project_id=? AND task_id=?
           AND operation_id=? AND generation=?""",
        _addresses(scope, task, run),
    )


def permit_publication(connection, scope, row, run, *, recovered, revalidated=False):
    if not recovered:
        execution_runs.allow_publication(run)
        return
    if execution_runs.observe_process(run) in ("active", "unknown"):
        raise ProjectError("task_pending", "Wait for the original native process before restoring its receipt.")
    pending = connection.execute(
        """SELECT published FROM executor_result_write WHERE workspace_id=? AND project_id=? AND task_id=?
           AND operation_id=? AND generation=?""",
        _addresses(scope, row, run),
    ).fetchone()
    expected = "invalid_result" if revalidated else "paused"
    if pending is None or pending["published"] or row["status"] != expected:
        raise ProjectError("operation_conflict", "Only a single verified pending result can restore this receipt.")
