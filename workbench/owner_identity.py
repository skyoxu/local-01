"""Server-bound delivery sessions for signed-in participants. AD-7/12, ADR-0035."""

from dataclasses import dataclass
from hashlib import sha256
import hmac
import secrets
import re

from .instance import INVOCATION
from .operation_rounds import STATUS
from .paths import ProjectError


@dataclass(frozen=True)
class Entrance:
    workspace: str
    epoch: str
    participant: str
    channel: str
    session: str


class CommandSessions:
    """A command must see its own review before signing."""
    def __init__(self):
        self._key = secrets.token_bytes(32)

    def _sign(self, access, nonce):
        scope = "/".join((access.rounds.workspace_id, access.epoch, access.subject, nonce))
        return hmac.digest(self._key, scope.encode(), "sha256").hex()

    def issue(self, access):
        nonce = secrets.token_hex(32)
        return nonce + self._sign(access, nonce)

    def resolve(self, handler, access):
        values = handler.headers.get_all(INVOCATION)
        if not values or values == ["new"] and handler.command == "GET" and handler.path == STATUS:
            return None
        if len(values) == 1 and re.fullmatch("[0-9a-f]{128}", values[0]):
            nonce, signature = values[0][:64], values[0][64:]
            if hmac.compare_digest(signature, self._sign(access, nonce)):
                return nonce
        raise ProjectError("access_expired", "Reopen this command session.")


def entrance(handler, participation, binding):
    channel = "cli" if handler.browser_token is None else "local" if binding is None else "invited"
    token = handler.browser_token or handler.server.command_sessions.resolve(handler, participation)
    if not token:
        return None
    session = sha256((handler.server.instance.instance_id + "/" + channel + "/" + token).encode()).hexdigest()
    return Entrance(participation.rounds.workspace_id, participation.epoch, participation.subject, channel, session)
