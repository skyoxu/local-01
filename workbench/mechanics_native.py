"""Native mechanics transports. A part never occupies a whole-task recovery slot (ADR-0047)."""
from hashlib import sha256
import json

from . import mechanics_segments as plan, opencode_receipts, opencode_research
from .native import NativeOutcome
from .opencode_prompt import schema_suffix


def record(directory, work, number, kind, data):
    name = f"{work.artifact_key}.segment-{number}.{kind}.json"
    with (directory / name).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False)


def opencode(work, directory, api, session, endpoint, parts):
    from . import opencode_native as native
    sessions, replies = set(), []
    for number, prompt in enumerate(parts, 1):
        work.check_stop()
        if number > 1:
            session = opencode_research.select_chatgpt(
                api, None, work.stop, plan.model_probe(work, native._available), native.NativeHTTPError,
                research=False, api_key=bool(endpoint), expected=work.bound_model, existing=False,
                create_session=lambda: native._native_session(api, directory, None))
        if session in sessions or native._messages(api, session) or native._ready_scope(api, None, work.stop):
            raise NativeOutcome("paused", "executor_scope_unverified")
        sessions.add(session)
        text = prompt + schema_suffix(plan.mechanics_fragments.literal_schema(False))
        if len(text.encode()) > min(work.mechanics_limit, plan.capacity(
                getattr(work, "mechanics_model", None), native.opencode_api.model_limits())):
            raise NativeOutcome("unavailable", "mechanics_input_too_large")
        digest = sha256(text.encode()).hexdigest()
        record(directory, work, number, "intent", dict(session=session, model=work.bound_model,
               digest=digest, count=len(parts), source=work.mechanics.metadata))
        work.before_send(running=True)
        response = api.request("POST", f"/api/session/{session}/prompt", {"text":text, "resume":True})
        key = response.get("id") if isinstance(response, dict) else None
        if not isinstance(key, str) or not native._SESSION.fullmatch(key) or response.get("sessionID") != session:
            raise NativeOutcome("paused", "outcome_unknown")
        record(directory, work, number, "ack", dict(session=session, prompt=key, digest=digest))
        result = native._await_result(api, work, session, set(), opencode_receipts.Acknowledged(key, digest))
        verified = native._verified_result(work, result, None, None)
        record(directory, work, number, "result", verified)
        replies.append(verified["text"])
    work.check_stop()
    return plan.combine(parts, replies)


class CodexPart:
    def __init__(self, work, prompt, number, sessions):
        self.parent = work
        self.sessions = sessions
        self.task = dict(work.task, session_id=None)
        self.artifact_key = f"{work.artifact_key}.segment-{number}"
        self.output_schema = plan.mechanics_fragments.literal_schema(False)
        self.model_prompt = prompt

    def __getattr__(self, key):
        return getattr(self.parent, key)

    def transition(self, status, *, session_id=None):
        if status == "session_ready":
            if not session_id or session_id in self.sessions:
                raise NativeOutcome("paused", "session_mismatch")
            self.task["session_id"] = session_id
            self.sessions.add(session_id)
        if len(self.sessions) == 1:
            self.parent.transition(status, session_id=session_id)


def codex(work, directory, parts, invoke):
    sessions, replies = set(), []
    for number, prompt in enumerate(parts, 1):
        work.check_stop()
        part = CodexPart(work, prompt, number, sessions)
        result = invoke(part, directory)
        if len(sessions) != number or result["thread_id"] != part.task["session_id"]:
            raise NativeOutcome("paused", "session_mismatch")
        replies.append(result["text"])
    work.check_stop()
    return plan.combine(parts, replies)
