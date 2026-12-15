"""Service-owned workspace reservation. AD-7 and ADR-0035."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
from time import monotonic, time
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Callable
from uuid import uuid4

from .paths import ProjectError, plain_file


REMOTE_TIMEOUT = 180
STATUS = "/api/operation"
END = STATUS + "/end"
LOCAL = sha256(b"local-workspace-participant").hexdigest()


def require_access(valid):
    if not valid():
        raise ProjectError("access_expired", "Reauthenticate this participant before continuing.")


@dataclass
class RemotePage:
    """First admission fixes this pairing's rights. Only a new page can claim a vacancy."""
    joined: bool = False
    reservation: object | None = None


@dataclass(frozen=True)
class Participation:
    rounds: "OperationRounds"
    epoch: str
    subject: str
    valid: Callable[[], bool]
    page: RemotePage | None = None

    def check(self, *, write=False):
        with self.rounds.lock:
            require_access(self.valid)
            if self.epoch != self.rounds.epoch:
                raise ProjectError("round_ended", "This round ended. Sign in again.")
            if self.subject != LOCAL:
                self.rounds._expire()
                if (self.page and self.page.reservation is not None
                        and self.page.reservation is not self.rounds.reservation):
                    raise ProjectError("round_ended", "Remote reservation expired. Reopen the workbench.")
            operator = self.subject == LOCAL or (self.rounds.operator == self.subject
                       and self.page is not None and self.page.reservation is self.rounds.reservation)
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
        self.reservation = None
        self.last_seen = self.persisted = 0.0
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
            elif self.operator is not None:
                # Legacy records have no heartbeat. Their last atomic write is the only evidence.
                age = max(0.0, time() - self.path.stat().st_mtime)
                self.last_seen = self.persisted = monotonic() - age
                self.reservation = object()
                self._expire()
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
            if operator != getattr(self, "operator", None):
                self.reservation = object() if operator is not None else None
            self.epoch, self.operator = epoch, operator
            self.last_seen = self.persisted = monotonic()
        except OSError as error:
            raise ProjectError("round_unavailable", "Could not save the workspace reservation.") from error
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    def _expire(self):
        if self.operator is not None and monotonic() - self.last_seen >= REMOTE_TIMEOUT:
            self._save(self.epoch, None)

    def sweep(self):
        # Never hold up the HTTP accept loop behind an in-progress commit.
        if self.operator is not None and self.lock.acquire(blocking=False):
            try:
                self._expire()
            except ProjectError:
                # Retain the reservation on storage failure. Admission retries and fails closed.
                pass
            finally:
                self.lock.release()

    def enter(self, epoch, subject=LOCAL, valid=lambda: True, page=None):
        if not isinstance(subject, str) or not re.fullmatch("[0-9a-f]{64}", subject):
            raise ProjectError("access_expired", "A verified participant is required.")
        if subject != LOCAL and page is None:
            page = RemotePage()
        participant = Participation(self, epoch, subject, valid, page)
        with self.lock:
            participant.check()
            if subject == LOCAL:
                return participant
            if not page.joined:
                if self.operator is None:
                    self._save(epoch, subject)
                if self.operator == subject:
                    page.reservation = self.reservation
                page.joined = True
            # Only a new, authenticated HTTP request counts. Background work and
            # repeated commit checks must not keep a disconnected editor alive.
            if page.reservation is not None and page.reservation is self.reservation:
                now = monotonic()
                if now - self.persisted >= 30:
                    self._save(epoch, subject)
                else:
                    self.last_seen = now
            return participant
