"""Shared-workspace mailbox registry, independent of the immutable owner (ADR-0035)."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from time import time
from uuid import uuid4

from .invited import Access, LABEL


def address(value):
    if not isinstance(value, str) or not value.isascii():
        raise ValueError("Invalid address.")
    value = value.strip().lower()
    if (len(value) > 254 or not re.fullmatch(rf"[a-z0-9_.+-]{{1,64}}@{LABEL}(?:\.{LABEL})+", value)
            or value.startswith(".") or ".@" in value or ".." in value):
        raise ValueError("Invalid address.")
    return value


def save(path, data):
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(data, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        finally:
            stream.close()
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class Registry:
    """Deny guests on absent or damaged state. Never edit the original gateway configuration."""

    def __init__(self, directory, config):
        self.path = Path(directory) / "invitations.json"
        access = Access(config)
        if len(config["emails"]) != 1:
            raise ValueError("Expected one original owner.")
        self.owner = address(config["emails"][0])
        self.host = access.host
        self.audience = access.audience
        self.identity = dict(owner=self.owner, host=self.host, audience=self.audience)

    @contextmanager
    def edit(self):
        # Also serialize separate launcher processes. Windows releases the lock on exit.
        import msvcrt
        with self.path.with_suffix(".lock").open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            yield self.read()

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict) or data.get("identity") != self.identity:
            raise ValueError("Wrong workspace.")
        rows = data.get("guests")
        if not isinstance(rows, dict):
            raise ValueError("Invalid guest list.")
        for email, item in rows.items():
            if (address(email) != email or email == self.owner or not isinstance(item, dict)
                    or set(item) != {"id", "state", "since"}
                    or not re.fullmatch("[0-9a-f]{32}", str(item["id"]))
                    or item["state"] not in ("pending", "active", "removing")
                    or type(item["since"]) is not int or item["since"] <= 0):
                raise ValueError("Invalid guest record.")
        return rows

    def write(self, rows):
        save(self.path, dict(identity=self.identity, guests=rows))

    def change(self, action, email, expected=None):
        email = address(email)
        if email == self.owner:
            raise ValueError("Owner is fixed.")
        with self.edit() as rows:
            if action == "add" and email not in rows:
                rows[email] = dict(id=uuid4().hex, state="pending", since=int(time()))
            elif action == "remove" and email in rows and expected == rows[email]["id"]:
                rows[email]["state"] = "removing"
            else:
                raise ValueError("Stale or invalid action.")
            self.write(rows)

    def membership(self, email, issued):
        if email == self.owner:
            return "owner"
        try:
            item = self.read().get(email)
            if item and item["state"] == "active" and type(issued) is int and issued >= item["since"]:
                return item["id"]
        except (ValueError, TypeError, OSError, RecursionError):
            pass
        return None


class GuestAccess(Access):
    """Bind the browser and desktop sessions to this specific invitation."""

    def __init__(self, config, registry):
        super().__init__(config)
        self.registry = registry

    def member(self, email, claims):
        grant = self.registry.membership(email, claims["iat"])
        if grant:
            return claims["sub"], email, grant
