"""Publish an exclusive project copy from a validated material response (ADR-0031/35)."""

from hashlib import sha256
import os
from pathlib import Path

from . import material_fetch, operation_access
from .paths import ProjectError, attributes, pin_directory, pin_project_file, plain_file


def changed():
    raise ProjectError("material_changed", "The project or file changed. Review the saved copy.")


def _free(folder, name):
    item = Path(name)
    for n in range(1, 1001):
        candidate = f"{item.stem} ({n}){item.suffix}"
        if not plain_file(folder / candidate, single_link=True):
            return candidate
    changed()


def _save(project, name, data):
    """Called inside the verified operation and pinned project transaction only."""
    material_fetch.filename(name)
    if not data or len(data) > material_fetch.MAX_BYTES:
        material_fetch.fail("material_size")
    directory = project / "downloads"
    if attributes(directory) is None:
        operation_access.check_write()
        directory.mkdir(exist_ok=False)
    with pin_directory(directory) as folder:
        if folder != directory:
            changed()
        selected = _free(folder, name) if plain_file(folder / name, single_link=True) else name
        path = folder / selected
        operation_access.check_write()
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        with pin_project_file(path, protect_contents=True) as pinned:
            if (pinned != path or not plain_file(path, single_link=True)
                    or path.stat().st_size != len(data) or path.read_bytes() != data):
                changed()
        return {"file": selected, "bytes": len(data), "sha256": sha256(data).hexdigest()}
