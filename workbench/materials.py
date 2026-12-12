"""Explicit project material commands. Never dispatch a model or execute a file (ADR-0031, ADR-0035)."""

from contextlib import contextmanager
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
from secrets import token_bytes
from threading import Lock
import time

from . import material_fetch
from .paths import ProjectError, pin_directory, pin_project_file, plain_file, attributes


ROUTE = "/api/projects/materials"
_SECRET = token_bytes(32)
_WRITES = Lock()


def changed():
    raise ProjectError("material_changed", "The project or file changed. Review the saved copy.")


@contextmanager
def _project(index, body):
    with index.project_observation(body["name"], body["project_id"]) as (_, _, project, _):
        if index._removed_from_workbench(project):
            changed()
        yield project


def _version(folder, name):
    if not plain_file(folder / name, single_link=True):
        changed()
    with pin_project_file(folder / name, protect_contents=True) as path:
        if path != folder / name or path.stat().st_size > material_fetch.MAX_BYTES:
            changed()
        return sha256(path.read_bytes()).hexdigest()


def _free(folder, name, *, old=False):
    item = Path(name)
    label = "previous " if old else ""
    for n in range(1, 1001):
        candidate = f"{item.stem} ({label}{n}){item.suffix}"
        if not plain_file(folder / candidate, single_link=True):
            return candidate
    changed()


def _signature(session, project_id, proof):
    payload = json.dumps([session, project_id, proof], sort_keys=True, separators=(",", ":")).encode()
    return hmac.digest(_SECRET, payload, "sha256").hex()


def _save(folder, session, project_id, name, data):
    exists = plain_file(folder / name, single_link=True)
    selected = _free(folder, name) if exists else name
    path = folder / selected
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    result = {"file": selected, "bytes": len(data)}
    if exists and (folder / name).stat().st_size <= material_fetch.MAX_BYTES:
        proof = dict(original=name, copy=selected, before=_version(folder, name),
                     after=sha256(data).hexdigest(), expires=int(time.time()) + 300)
        result["confirmation"] = {**proof, "signature": _signature(session, project_id, proof)}
    return result


def _replace(folder, session, project_id, confirmation):
    if not isinstance(confirmation, dict):
        changed()
    proof = confirmation.copy()
    signature = proof.pop("signature", None)
    if (not isinstance(signature, str) or not signature.isascii()
            or not hmac.compare_digest(signature, _signature(session, project_id, proof))
            or time.time() > proof["expires"]):
        changed()
    name, copy = proof["original"], proof["copy"]
    if _version(folder, name) != proof["before"] or _version(folder, copy) != proof["after"]:
        changed()
    previous = _free(folder, name, old=True)
    # On Windows rename refuses to overwrite existing paths. Keep both versions.
    os.rename(folder / name, folder / previous)
    try:
        os.rename(folder / copy, folder / name)
    except OSError:
        if not (folder / name).exists():
            os.rename(folder / previous, folder / name)
        raise
    return {"file": name, "previous": previous}


def request(index, body, session):
    action = body.get("action")
    expected = {"name", "project_id", "action", "confirmation" if action == "replace" else "url"}
    if (not session or action not in ("read", "save", "replace") or set(body) != expected or
            not all(isinstance(body[key], str) and body[key] for key in ("name", "project_id"))):
        raise ProjectError("invalid_request", "Select a project and one material action.")
    project_id = body["project_id"]
    result = {"project_id": project_id}
    with _project(index, body):
        pass
    # Do not hold a database transaction across a slow public request.
    if action == "read":
        return {**result, **material_fetch.fetch(body["url"], read=True)}
    if action == "save":
        name, data = material_fetch.fetch(body["url"])
        material_fetch.filename(name)
    with _WRITES, _project(index, body) as project:
        directory = project / "downloads"
        if action == "save" and attributes(directory) is None:
            directory.mkdir(exist_ok=False)
        with pin_directory(directory) as folder:
            if folder != directory:
                changed()
            if action == "replace":
                return {**result, **_replace(folder, session, project_id, body["confirmation"])}
            return {**result, **_save(folder, session, project_id, name, data)}
