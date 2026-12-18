"""Inspect only the original OpenCode request, never resume or post (AD-8, ADR-0034)."""

from contextlib import ExitStack
from http.client import HTTPException
from types import SimpleNamespace
from uuid import uuid4

from . import execution_results, opencode_native as native, opencode_receipts, operation_access
from .native import NativeOutcome
from .native_task import NativeTask


_INCOMPLETE = object()


def _read(work, directory, prompt_id, previous, urls):
    session = work.task["session_id"]
    selected = native._selected_skill(work, directory)
    probe = SimpleNamespace(offline=True, store=work.store, task=work.task, stop=work.stop,
                            artifact_key="inspect-" + uuid4().hex, track_native=lambda process: None)
    with native._server(probe, directory, selected) as api:
        native._native_session(api, directory, session)
        native.opencode_research.verify_binding(api.request("GET", f"/api/session/{session}"), session, opencode_receipts.model(work))
        body = native._ready_scope(api, selected, work.stop)
        messages = native._messages(api, session)
        if isinstance(prompt_id, opencode_receipts.Pending):
            prompt_id = prompt_id.identify(messages, session, previous)
        result = native._parse_messages(messages, session, previous, prompt_id)
        if result is None and getattr(work, "mechanics", None) is not None:
            from .mechanism_repeat import incomplete
            if incomplete(messages, previous, prompt_id, session):
                return _INCOMPLETE
        return native._verified_result(work, result, body, urls) if result is not None else None


def _failure(store, task, outcome):
    with operation_access.commit():
        if outcome.diagnostic in {"provider_free_limit", "provider_content_filtered", "model_call_failed",
                                   "native_cancelled"}:
            with store.index.project_transaction(store.name, store.project_id) as (connection, _):
                row = store._owned_attempt(connection, task)
                if row["status"] != "paused":
                    return store._card(connection, row)
                store._update(connection, row["task_id"], status=outcome.status, diagnostic=outcome.diagnostic)
                return store._record(connection, row["task_id"])
        if outcome.diagnostic == "outcome_unknown":
            return task
        return execution_results.review(store, task, {"target": "original_session", "reason": outcome.diagnostic,
                                                       "expected": None, "observed": None})


def reconcile(runtime, store, task):
    """Return the unchanged or rejected card, or None to inspect the newly staged result."""
    try:
        with operation_access.commit():
            ack = opencode_receipts.lookup(store, task, include_model=True)
            if ack is None:
                return task
            prompt, prompt_id, previous, urls, expected = ack
            work = NativeTask(store, task, prompt, runtime.stop, recovered=True)
            work.bound_model = expected
            runtime._configure(work)
        with work.directory() as directory, ExitStack() as locked:
            original = execution_results._read_bytes(directory / (work.artifact_key + ".input.txt"), 8192, locked)
            if original != prompt.encode("utf-8"):
                raise NativeOutcome("paused", "input_mismatch")
            operation_access.check_write()
            result = _read(work, directory, prompt_id, previous, urls)
            with operation_access.commit():
                if result is _INCOMPLETE:
                    from .mechanism_repeat import offer
                    return offer(store, task)
                if result is None:
                    return task
                if work.mechanics:
                    from .mechanics_fragments import recover_result
                    result = recover_result(result, prompt_id)
                execution_results.stage(work, directory, result)
                return None
    except NativeOutcome as error:
        return _failure(store, task, error)
    except (native.NativeHTTPError, HTTPException, OSError, ValueError, KeyError, TypeError):
        return _failure(store, task, NativeOutcome("paused", "executor_connection_failed"))
