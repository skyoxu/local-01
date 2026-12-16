"""Private prompt acknowledgements for exact native readback (ADR-0034, AD-3, AD-8)."""

from dataclasses import dataclass
from datetime import datetime
import re
from hashlib import sha256
import json

from . import execution_results, execution_runs, opencode_api
from .execution_intent import _json
from .native import NativeOutcome
from .opencode_research import CHATGPT_MODEL


def initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS opencode_ack (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, generation INTEGER NOT NULL, owner TEXT NOT NULL,
           model TEXT NOT NULL, prompt_id TEXT NOT NULL, previous_ids TEXT NOT NULL, urls TEXT,
           PRIMARY KEY (workspace_id,project_id,task_id,operation_id,generation),
           UNIQUE (workspace_id,project_id,task_id,prompt_id))"""
    )

    connection.execute(
        """CREATE TABLE IF NOT EXISTS opencode_intent (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           operation_id TEXT NOT NULL, generation INTEGER NOT NULL, owner TEXT NOT NULL,
           model TEXT NOT NULL, text_sha256 TEXT NOT NULL, previous_ids TEXT NOT NULL, urls TEXT,
           PRIMARY KEY (workspace_id,project_id,task_id,operation_id,generation))"""
    )


def model(work):
    return getattr(work, "bound_model", CHATGPT_MODEL)


def remember(db, scope, task, session, expected):
    # ADR-0039. Preserve the new binding even if no prompt is sent after switching.
    if not session or not opencode_api.verified(expected):
        raise NativeOutcome("paused", "opencode_model_mismatch")
    db.execute("""CREATE TABLE IF NOT EXISTS opencode_session_model(
        workspace_id TEXT,project_id TEXT,task_id TEXT,session_id TEXT,model TEXT NOT NULL,
        PRIMARY KEY(workspace_id,project_id,task_id,session_id))""")
    db.execute("""INSERT INTO opencode_session_model VALUES(?,?,?,?,?)
                ON CONFLICT(workspace_id,project_id,task_id,session_id) DO UPDATE SET model=excluded.model""",
               (*scope,task,session,_json(expected)))


def binding(db, scope, task, session):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='opencode_session_model'").fetchone():
        row = db.execute("""SELECT model FROM opencode_session_model WHERE workspace_id=? AND project_id=?
                         AND task_id=? AND session_id=?""", (*scope,task,session)).fetchone()
        if row:
            return _decode(row["model"])
    return None


def previous(work):
    store = work.store
    with store.index.project_observation(store.name, store.project_id) as (db, _, _, _):
        row = store._owned_attempt(db, work.task)
        current = binding(db, store.scope, row["task_id"], row["session_id"])
        if current:
            return current
        last = db.execute("""SELECT model FROM opencode_intent WHERE workspace_id=? AND project_id=? AND
            task_id=? ORDER BY rowid DESC LIMIT 1""", (*store.scope,row["task_id"])).fetchone()
        if not last:
            return CHATGPT_MODEL
        return _decode(last["model"])


def _decode(raw):
    try:
        candidate = json.loads(raw)
        if opencode_api.verified(candidate) and _json(candidate) == raw:
            return candidate
    except (TypeError, ValueError, RecursionError):
        pass
    raise NativeOutcome("paused", "opencode_model_mismatch")


def prepare(work, text, previous, sources):
    """Save the exact outbound text digest without copying the private prompt into events."""
    store = work.store
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, work.task)
        run = execution_runs.read(connection, store.scope, row)
        name = work.artifact_key + ".input.txt"
        if (run is None or row["status"] not in ("session_ready", "running", "stopping")
                or row["executor"] != "opencode" or not row["session_id"] or run["prompt"] != work.prompt
                or execution_results._owner(row, run, name) != execution_results._owner(work.task, run, name)):
            raise NativeOutcome("paused", "outcome_unknown")
        urls = None if sources is None else _json([source["url"] for source in sources])
        inserted = connection.execute(
            """INSERT INTO opencode_intent VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
            (*execution_results._addresses(store.scope, row, run), execution_results._owner(row, run, name),
             _json(model(work)), sha256(text.encode("utf-8")).hexdigest(), _json(sorted(previous)), urls),
        )
        if not inserted.rowcount:
            raise NativeOutcome("paused", "outcome_unknown")


@dataclass(frozen=True)
class Pending:
    digest: str

    def identify(self, messages, session, previous):
        """Only accept an unambiguous newest-first turn contiguous with the pre-send history."""
        ids = [item["id"] for item in messages]
        fresh = [item for item in messages if item["id"] not in previous]
        if (not fresh or len(ids) >= 100 or len(set(ids)) != len(ids)
                or set(ids[len(fresh):]) != previous or any(not key for key in ids)
                or any(item.get("sessionID") != session for item in fresh)
                or fresh[0].get("type") != "idle" or fresh[-1].get("type") != "user"
                or sum(item.get("type") == "user" for item in fresh) != 1):
            raise NativeOutcome("paused", "outcome_unknown")
        user = fresh[-1]
        answers = [item for item in fresh if item.get("type") == "assistant"]
        if (sum(item.get("finish") == "stop" for item in answers) != int(fresh[0].get("outcome") == "succeeded")
                or any(item.get("parentID", user["id"]) != user["id"] for item in answers)):
            raise NativeOutcome("paused", "outcome_unknown")
        content = user.get("content")
        text = user.get("text")
        if content is not None:
            if (text is not None or not isinstance(content, list) or len(content) != 1
                    or not isinstance(content[0], dict) or content[0].get("type") != "text"):
                raise NativeOutcome("paused", "outcome_unknown")
            text = content[0].get("text")
        if not isinstance(text, str) or sha256(text.encode("utf-8")).hexdigest() != self.digest:
            raise NativeOutcome("paused", "outcome_unknown")
        return user["id"]


@dataclass(frozen=True)
class Acknowledged:
    prompt_id: str
    digest: str

    def without_date_notice(self, fresh):
        """ADR-0034. OpenCode 2.5 can insert a date notice immediately before the acknowledged prompt."""
        system = fresh[-1]
        user = fresh[-2] if len(fresh) >= 2 else {}
        meta = system.get("metadata")
        timestamp = system.get("time")
        created = timestamp.get("created") if isinstance(timestamp, dict) else None
        try:
            day = datetime.fromtimestamp(created / 1000) if type(created) is int else None
        except (OverflowError, OSError, ValueError):
            day = None
        if (not day or system.get("type") != "system" or any(m.get("type") == "system" for m in fresh[:-1])
                or set(system) - {"id", "sessionID", "time", "type", "metadata", "description", "text"}
                or system.get("description") != "Instructions updated: core/date"
                or not isinstance(meta, dict) or set(meta) != {"notice", "instructionSources", "instructionDelta"}
                or meta["notice"] != "instructions"
                or meta.get("instructionSources") != ["core/date"]
                or not isinstance(meta.get("instructionDelta"), dict) or set(meta["instructionDelta"]) != {"core/date"}
                or not re.fullmatch("[0-9a-f]{64}", str(meta["instructionDelta"]["core/date"]))
                or user.get("type") != "user" or user.get("id") != self.prompt_id or not isinstance(user.get("text"), str)):
            raise NativeOutcome("paused", "outcome_unknown")
        weekday = "Mon Tue Wed Thu Fri Sat Sun".split()[day.weekday()]
        month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[day.month - 1]
        if system.get("text") != f"Today's date is now: {weekday} {month} {day.day:02} {day.year}":
            raise NativeOutcome("paused", "outcome_unknown")
        return fresh[:-1]

    def identify(self, fresh):
        # Some older transcripts contain the acknowledged user ID only.
        user = next((item for item in fresh if item.get("type") == "user" and item["id"] == self.prompt_id), {})
        texts = [user["text"]] if "text" in user else []
        content = user.get("content")
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            parts = [item.get("text") for item in content if isinstance(item, dict) and item.get("type") == "text"]
            if parts:
                if any(not isinstance(item, str) for item in parts):
                    raise NativeOutcome("paused", "outcome_unknown")
                texts.append("".join(parts))
        elif content is not None:
            raise NativeOutcome("paused", "outcome_unknown")
        if any(not isinstance(text, str) or sha256(text.encode("utf-8")).hexdigest() != self.digest for text in texts):
            raise NativeOutcome("paused", "outcome_unknown")
        return self.prompt_id


def _message(connection, address):
    def read(table):
        return connection.execute(
            f"""SELECT * FROM {table} WHERE workspace_id=? AND project_id=? AND task_id=?
                AND operation_id=? AND generation=?""", address,
        ).fetchone()

    ack, intent = read("opencode_ack"), read("opencode_intent")
    if ack is None:
        return (intent, Pending(intent["text_sha256"])) if intent else (None, None)
    if intent is None:
        return ack, ack["prompt_id"]
    if any(ack[key] != intent[key] for key in ("owner", "model", "previous_ids", "urls")):
        raise NativeOutcome("paused", "session_mismatch")
    return ack, Acknowledged(ack["prompt_id"], intent["text_sha256"])


def record(work, prompt_id, previous, sources):
    """Persist only after the native prompt endpoint acknowledged the exact session."""
    store = work.store
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, work.task)
        run = execution_runs.read(connection, store.scope, row)
        name = work.artifact_key + ".input.txt"
        if (run is None or not run["uncertain"] or row["status"] not in ("running", "stopping")
                or row["executor"] != "opencode" or not row["session_id"] or run["prompt"] != work.prompt
                or execution_results._owner(row, run, name) != execution_results._owner(work.task, run, name)
                or prompt_id in previous):
            raise NativeOutcome("paused", "outcome_unknown")
        urls = None if sources is None else _json([source["url"] for source in sources])
        inserted = connection.execute(
            """INSERT INTO opencode_ack VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
            (*execution_results._addresses(store.scope, row, run), execution_results._owner(row, run, name),
             _json(model(work)), prompt_id, _json(sorted(previous)), urls),
        )
        if not inserted.rowcount:
            raise NativeOutcome("paused", "outcome_unknown")
        return _message(connection, execution_results._addresses(store.scope, row, run))[1]


def lookup(store, task, *, include_model=False):
    with store.index.project_transaction(store.name, store.project_id) as (connection, _):
        row = store._owned_attempt(connection, task)
        run = execution_runs.read(connection, store.scope, row)
        ack, message = _message(connection, execution_results._addresses(store.scope, row, run))
        if ack is None:
            return None
        name = execution_results.artifact_key(row["operation_id"], run["generation"]) + ".input.txt"
        if (not run["uncertain"] or row["status"] != "paused" or not row["session_id"]
                or ack["owner"] != execution_results._owner(row, run, name)
                or ack["owner"] != execution_results._owner(task, run, name)):
            raise NativeOutcome("paused", "session_mismatch")
        expected = _decode(ack["model"])
        result = (run["prompt"], message, set(json.loads(ack["previous_ids"])),
                  json.loads(ack["urls"]) if ack["urls"] is not None else None)
        return (*result, expected) if include_model else result
