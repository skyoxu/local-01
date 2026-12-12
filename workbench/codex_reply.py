"""Run a scoped plain Codex turn and surface only its own assistant text deltas."""

from pathlib import Path
from queue import Empty
import subprocess
from uuid import UUID

from .codex_skill_scope import codex_app_server
from .native import NativeOutcome


_ALLOWED_ITEMS = {"userMessage", "agentMessage", "reasoning"}


def _thread_id(value):
    return isinstance(value, str) and str(UUID(value)) == value


def _reply_text(events, thread_id, turn_id, emit):
    current = None
    final = None
    for event in events:
        method = event.get("method")
        if method and "id" in event:
            # An app-server permission request is never auto-approved.
            raise NativeOutcome("paused", "codex_scope_unverified")
        params = event.get("params")
        if not isinstance(params, dict) or params.get("threadId") != thread_id:
            continue
        if method == "turn/completed":
            turn = params["turn"]
            if turn["id"] != turn_id:
                continue
            if turn["status"] == "completed":
                return final
            if turn["status"] == "failed":
                raise NativeOutcome("unavailable", "codex_turn_failed")
            break
        if params.get("turnId") != turn_id:
            continue
        if method in ("item/started", "item/completed"):
            item = params["item"]
            if item["type"] not in _ALLOWED_ITEMS:
                raise NativeOutcome("paused", "codex_scope_unverified")
            if item["type"] != "agentMessage":
                continue
            if method == "item/started":
                current = item["id"]
            else:
                final = item["text"]
                current = None
        elif method == "item/agentMessage/delta" and current is not None and params.get("itemId") == current:
            emit(params["delta"])
    raise NativeOutcome("paused", "outcome_unknown")


def run_reply_turn(executable, flags, work, directory, env, prior):
    handed_off = False
    try:
        work.check_stop()
        with codex_app_server(executable, flags, directory, env, streaming=True) as (request, events, process):
            work.track_native(process)
            work.check_stop()
            thread = {"cwd": str(directory), "sandbox": "read-only"}
            if prior is not None:
                thread.update(threadId=prior, excludeTurns=True)
            response = request("thread/resume" if prior is not None else "thread/start", thread)
            session_id = response["thread"]["id"]
            if not _thread_id(session_id) or prior not in (None, session_id):
                raise NativeOutcome("unavailable", "session_mismatch")
            if (Path(response["cwd"]).resolve() != directory.resolve()
                    or response["sandbox"].get("type") != "readOnly" or response["sandbox"].get("networkAccess", False)):
                raise NativeOutcome("unavailable", "codex_scope_unverified")
            work.transition("session_ready", session_id=session_id)
            params = {
                "threadId": session_id, "input": [{"type": "text", "text": work.model_prompt, "text_elements": []}],
                "cwd": str(directory), "sandboxPolicy": {"type": "readOnly", "networkAccess": False},
            }
            if work.output_schema is not None:
                params["outputSchema"] = work.output_schema
            work.before_send(running=True)
            handed_off = True
            turn_id = request("turn/start", params, capture=True)["turn"]["id"]
            if not isinstance(turn_id, str) or not turn_id:
                raise ValueError("Missing Codex turn receipt.")
            text = _reply_text(events(work.stop), session_id, turn_id, work.reply_delta)
            return {"text": text, "thread_id": session_id, "exit_code": 0}
    except (Empty, OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError) as error:
        if handed_off:
            raise NativeOutcome("paused", "outcome_unknown") from error
        work.check_stop()
        raise NativeOutcome("unavailable", "codex_scope_unverified") from error
