"""Read only native text events from one verified OpenCode session."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection, HTTPException
import json
from socket import SHUT_RDWR
from threading import Event, Thread
from time import monotonic

from .native import NativeOutcome


_MAX_LINE = 64 * 1024
_DELTA = "session.text.delta"
_END = ("session.execution.succeeded", "session.execution.failed", "session.execution.interrupted")
_EVENT_ROUTE = "/api/event?types=" + "&types=".join((_DELTA, *_END))


def wait_for_completion(api, work, session_id, read_result):
    """ADR-0031/34. Wait on the same prompt. A timeout never authorizes another send."""
    # Full-GDD extraction can spend over three minutes reasoning before the first JSON token.
    deadline = monotonic() + (900 if getattr(work, "mechanics", None) is not None else 180)
    while monotonic() < deadline and not work.stop.is_set():
        try:
            api.request("POST", f"/api/experimental/session/{session_id}/wait")
        except TimeoutError:
            if monotonic() < deadline:
                continue
        if work.stop.is_set():
            break
        result = read_result()
        if result is not None:
            return result
        work.stop.wait(0.3)
    raise NativeOutcome("paused", "outcome_unknown")


def _consume(response, session_id, emit, closed):
    current = None
    try:
        while not closed.is_set():
            line = response.readline(_MAX_LINE + 1)
            if not line or len(line) > _MAX_LINE:
                return
            if not line.startswith(b"data:"):
                continue
            event = json.loads(line[5:])
            data = event.get("data") if isinstance(event, dict) else None
            if not isinstance(data, dict) or data.get("sessionID") != session_id:
                continue
            if event.get("type") in _END:
                return
            if event.get("type") != _DELTA:
                continue
            message, ordinal, delta = data.get("assistantMessageID"), data.get("ordinal"), data.get("delta")
            if not isinstance(message, str) or not message or type(ordinal) is not int or not isinstance(delta, str):
                continue
            item = (message, ordinal)
            if current is not None and item != current:
                emit("\n")
            current = item
            emit(delta)
    except (OSError, HTTPException, ValueError):
        # Losing the preview never retries or decides the outcome of the native request.
        return


@contextmanager
def reply_stream(host, port, headers, session_id, emit):
    if emit is None:
        yield
        return
    with closing(HTTPConnection(host, port, timeout=2)) as connection:
        try:
            connection.request("GET", _EVENT_ROUTE, headers={**headers, "Accept": "text/event-stream"})
            socket = connection.sock
            response = connection.getresponse()
            if socket is not None:
                socket.settimeout(195)
        except (OSError, HTTPException):
            response = None
        if response is None:
            yield
            return
        with closing(response):
            if response.status != 200 or response.headers.get_content_type() != "text/event-stream":
                yield
                return
            closed = Event()
            reader = Thread(target=_consume, args=(response, session_id, emit, closed), daemon=True)
            reader.start()
            try:
                yield
            finally:
                reader.join(timeout=0.25)
                closed.set()
                if socket is not None:
                    try:
                        socket.shutdown(SHUT_RDWR)
                    except OSError:
                        pass
                reader.join(timeout=1)
