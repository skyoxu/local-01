"""Bounded native reply previews for the owning browser's execution details (AD-3, AD-4)."""

from collections import OrderedDict
import json
from threading import Lock

from .execution_intent import _ROLE, _check_request


ROUTE = "/api/projects/execution/answer-previews"
_MAX_REPLIES = 16
_MAX_CHARS = 12_000


class AnswerPreviews:
    def __init__(self):
        self._lock = Lock()
        self._replies = OrderedDict()
        self._questions = {}

    def run(self, adapter, work, directory):
        from .project_chat import ROLE as CHAT_ROLE

        if work.workflow is not None and work.task["executor"] == "opencode":
            # Keep structured output out of the generic native reply stream and all durable events.
            # Codex structured turns must keep their dedicated schema and native rollout checks.
            key = self._key(work.store.scope, work.task)

            def collect(delta):
                if not isinstance(delta, str):
                    return
                with self._lock:
                    raw = self._questions.get(key, "")
                    if len(raw) < _MAX_CHARS:
                        self._questions[key] = raw + delta[:_MAX_CHARS - len(raw)]
            work.reply_delta = collect
            try:
                return adapter(work, directory)
            finally:
                with self._lock:
                    self._questions.pop(key, None)
        if work.task["role"] in (_ROLE, CHAT_ROLE) and work.workflow is None:
            work.reply_delta = lambda delta: self.append(work.store.scope, work.task, delta)
        result = adapter(work, directory)
        if work.reply_delta is not None and isinstance(result, dict):
            self.finish(work.store.scope, work.task, result.get("text"))
        return result

    def append(self, scope, task, delta):
        if not isinstance(delta, str) or not delta:
            return
        key = self._key(scope, task)
        with self._lock:
            before = self._replies.get(key, "")
            if len(before) == _MAX_CHARS:
                return
            self._replies[key] = before + delta[:_MAX_CHARS - len(before)]
            self._replies.move_to_end(key)
            if len(self._replies) > _MAX_REPLIES:
                self._replies.popitem(last=False)

    @staticmethod
    def _key(scope, task):
        return (*scope, task["role"], task["task_id"], task["operation_id"], task["run"]["generation"])

    def finish(self, scope, task, text):
        if not isinstance(text, str) or not text:
            return
        key = self._key(scope, task)
        with self._lock:
            if key in self._replies:
                self._replies[key] = text[:_MAX_CHARS]

    def current(self, scope, task):
        with self._lock:
            key = self._key(scope, task)
            raw = self._questions.get(key)
            if not raw:
                return self._replies.get(key)
        return _question(raw)

    def read(self, store, body):
        _check_request(body, {"name", "project_id"})
        with store.index.project_observation(store.name, store.project_id):
            with self._lock:
                answers = [{"task_id": task, "operation_id": operation, "generation": generation, "text": answer}
                           for (workspace, project, role, task, operation, generation), answer in self._replies.items()
                           if (workspace, project, role) == (*store.scope, _ROLE)]
        return {"workspace_id": store.workspace_id, "project_id": store.project_id, "answers": answers}


def _question(text):
    """AD-9. Decode only a top-level question, including a partial UTF-8 JSON string."""
    decoder = json.JSONDecoder()
    rest = text.lstrip()
    if not rest.startswith("{"):
        return None
    try:
        while rest:
            label, end = decoder.raw_decode(rest[1:].lstrip())
            tail = rest[1:].lstrip()[end:].lstrip()
            if not isinstance(label, str) or not tail.startswith(":"):
                return None
            value = tail[1:].lstrip()
            if label == "question" and value.startswith('"'):
                try:
                    question, _ = decoder.raw_decode(value)
                except json.JSONDecodeError:
                    try:
                        question = json.loads(value + '"')
                    except json.JSONDecodeError:
                        question = json.loads(value[:value.rindex("\\")] + '"')
                return question[:600].encode("utf-8", "ignore").decode("utf-8") or None
            _, end = decoder.raw_decode(value)
            rest = value[end:].lstrip()
            if not rest.startswith(","):
                return None
    except (ValueError, RecursionError):
        return None
    return None
