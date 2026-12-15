"""Private pairing metadata for verified gateway sessions. AD-7 and ADR-0035."""

from dataclasses import dataclass, field
from hashlib import sha256
import hmac
import json
import mmap
from pathlib import Path
import re
import secrets
import time

from .operation_rounds import LOCAL, RemotePage
from .paths import ProjectError, plain_file


PROOF = "X-Local01-Forwarded-Session"


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode("ascii")).hexdigest()


def _mapping(tag):
    return mmap.mmap(-1, 1, tagname="Local\\Local01-Share-" + tag)


class Sharing:
    """A Windows kernel mapping disappears with the gateway. No token file or new listener."""

    def __init__(self):
        self.tag = secrets.token_hex(32)
        self.marker = _mapping(self.tag)
        self.marker[0] = 1

    def close(self):
        if not self.marker.closed:
            self.marker[0] = 0
            self.marker.close()

    def binding(self, access, user, claims, lease):
        expires = claims["exp"]
        elapsed = time.monotonic() + (expires - time.time())
        if lease is not None:
            expires, elapsed = min(expires, lease.end), min(elapsed, lease.elapsed_end)
        subject = _digest(["invited", access.issuer, access.audience, *user[:2]])
        grant = None
        if len(user) == 3 and user[2] != "owner":
            registry = access.registry
            grant = [str(registry.path), _digest(registry.identity), _digest(user[1]), user[2], claims["iat"]]
        return dict(subject=subject, tag=self.tag, expires=expires, elapsed=elapsed, grant=grant)


@dataclass(frozen=True)
class Binding:
    subject: str
    tag: str
    expires: float
    elapsed: float
    grant: list | None
    page: RemotePage = field(default_factory=RemotePage, init=False, compare=False, repr=False)

    def valid(self):
        try:
            if (not re.fullmatch("[a-f0-9]{64}", self.subject) or self.subject == LOCAL
                    or not re.fullmatch("[a-f0-9]{64}", self.tag)
                    or not time.time() < self.expires or not time.monotonic() < self.elapsed):
                return False
            with _mapping(self.tag) as marker:
                if marker[0] != 1:
                    return False
            if self.grant is None:
                return True
            path, identity, member, invitation, issued = self.grant
            registry = Path(path)
            if registry.name != "invitations.json" or not plain_file(registry, single_link=True):
                return False
            data = json.loads(registry.read_text(encoding="utf-8"))
            if _digest(data["identity"]) != identity:
                return False
            for email, item in data["guests"].items():
                if _digest(email) == member:
                    return (set(item) == {"state", "id", "since"} and item["state"] == "active"
                            and item["id"] == invitation and type(item["since"]) is int
                            and type(issued) is int and issued >= item["since"] > 0)
        except (OSError, ProjectError, TypeError, AttributeError, ValueError, KeyError, RecursionError):
            pass
        return False


def ticket_binding(body):
    if body == {"source": "launcher"}:
        return None
    if set(body) == {"source", "binding"} and body["source"] == "gateway":
        try:
            binding = Binding(**body["binding"])
            if binding.valid():
                return binding
        except TypeError:
            pass
    raise ProjectError("access_expired", "A current launcher or verified gateway is required.")


def proof(instance, session, method, path):
    message = json.dumps([instance.instance_id, session, method, path]).encode("ascii")
    return hmac.digest(instance.token.encode("ascii"), message, "sha256").hex()


def verify_forwarding(handler, binding):
    supplied = handler.headers.get_all(PROOF) or []
    if binding is None and not supplied:
        return
    if binding and len(supplied) == 1:
        expected = proof(handler.server.instance, handler.browser_token, handler.command, handler.path)
        if hmac.compare_digest(supplied[0].encode(), expected.encode()):
            return
    raise ProjectError("access_expired", "The gateway session could not be verified.")
