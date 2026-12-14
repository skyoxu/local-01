"""Service-owned workspace reservation. AD-7 and ADR-0035."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Callable
from uuid import uuid4

from .paths import ProjectError, plain_file


STATUS = "/api/operation"
END = STATUS + "/end"
LOCAL = sha256(b"local-workspace-participant").hexdigest()


def require_access(valid):
    if not valid():
        raise ProjectError("access_expired", "Reauthenticate this participant before continuing.")


@dataclass(frozen=True)
class Participation:
    rounds: "OperationRounds"
    epoch: str
    subject: str
    valid: Callable[[], bool]

    def check(self, *, write=False):
        with self.rounds.lock:
            require_access(self.valid)
            if self.epoch != self.rounds.epoch:
                raise ProjectError("round_ended", "This round ended. Sign in again.")
            operator = self.subject == LOCAL or self.rounds.operator == self.subject
            if write and not operator:
                raise ProjectError("observer_only", "Read-only observer. Only the operator can make changes.")
            return operator

    @contextmanager
    def commit(self):
        with self.rounds.lock:
            self.check(write=True)
            yield

    def end(self):
        with self.commit():
            self.rounds._save(uuid4().hex, None)


class OperationRounds:
    """The workspace instance owns this lock. Keep it outside slow external calls."""

    def __init__(self, workspace):
        self.lock = RLock()
        self.path = workspace.record.with_suffix(".round.json")
        self.workspace_id = workspace.id
        if not plain_file(self.path, single_link=True):
            self._save(uuid4().hex, None)
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if (set(data) != {"workspace", "epoch", "operator"} or data["workspace"] != workspace.id
                    or not re.fullmatch("[0-9a-f]{32}", data["epoch"])
                    or data["operator"] is not None and not re.fullmatch("[0-9a-f]{64}", data["operator"])):
                raise ValueError
            self.epoch, self.operator = data["epoch"], data["operator"]
            # A legacy desktop reservation is not a remote login. Keep the current epoch.
            if self.operator == LOCAL:
                self._save(self.epoch, None)
        except (OSError, TypeError, ValueError, RecursionError) as error:
            raise ProjectError("round_unavailable", "Check the workspace reservation before reopening.") from error

    def _save(self, epoch, operator):
        path = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                    dir=self.path.parent, delete=False) as stream:
                path = type(self.path)(stream.name)
                json.dump(dict(workspace=self.workspace_id, epoch=epoch, operator=operator), stream)
                stream.flush()
                os.fsync(stream.fileno())
            plain_file(self.path, single_link=True)
            os.replace(path, self.path)
            self.epoch, self.operator = epoch, operator
        except OSError as error:
            raise ProjectError("round_unavailable", "Could not save the workspace reservation.") from error
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    def enter(self, epoch, subject=LOCAL, valid=lambda: True):
        if not isinstance(subject, str) or not re.fullmatch("[0-9a-f]{64}", subject):
            raise ProjectError("access_expired", "A verified participant is required.")
        participant = Participation(self, epoch, subject, valid)
        with self.lock:
            participant.check()
            if subject != LOCAL and self.operator is None:
                self._save(epoch, subject)
            return participant
