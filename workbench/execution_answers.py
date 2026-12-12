"""Bounded native reply previews for the owning browser's execution details (AD-3, AD-4)."""

from collections import OrderedDict
from threading import Lock

from .execution_intent import _ROLE, _check_request


ROUTE = "/api/projects/execution/answer-previews"
_MAX_REPLIES = 16
_MAX_CHARS = 12_000


class AnswerPreviews:
    def __init__(self):
        self._lock = Lock()
        self._replies = OrderedDict()

    def run(self, adapter, work, directory):
        from .project_chat import ROLE as CHAT_ROLE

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
            return self._replies.get(self._key(scope, task))

    def read(self, store, body):
        _check_request(body, {"name", "project_id"})
        with store.index.project_observation(store.name, store.project_id):
            with self._lock:
                answers = [{"task_id": task, "operation_id": operation, "generation": generation, "text": answer}
                           for (workspace, project, role, task, operation, generation), answer in self._replies.items()
                           if (workspace, project, role) == (*store.scope, _ROLE)]
        return {"workspace_id": store.workspace_id, "project_id": store.project_id, "answers": answers}
