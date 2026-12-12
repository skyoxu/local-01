"""Materialize exact selected GDS bytes inside a private task (AD-4, ADR-0031)."""

from contextlib import ExitStack
from pathlib import PurePosixPath

from .native import NativeOutcome
from .paths import pin_directory, pin_project_file, plain_file


def stage_skill(directory, parents, workflow):
    paths = set()
    with ExitStack() as stack:
        root = directory
        for component in (*parents, workflow.workflow.id):
            root /= component
            root.mkdir(exist_ok=True)
            root = stack.enter_context(pin_directory(root))
        for name, data in workflow.files.items():
            relative = PurePosixPath(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise NativeOutcome("unavailable", "executor_scope_unverified")
            with ExitStack() as files:
                folder = root
                for component in relative.parts[:-1]:
                    folder /= component
                    folder.mkdir(exist_ok=True)
                    folder = files.enter_context(pin_directory(folder))
                path = folder / relative.name
                if not plain_file(path, single_link=True):
                    with path.open("xb") as stream:
                        stream.write(data)
                with pin_project_file(path) as pinned:
                    if pinned.read_bytes() != data:
                        raise NativeOutcome("unavailable", "executor_scope_unverified")
                paths.add(path)
        with ExitStack() as scan:
            seen = _staged_files(root, scan)
        if seen != paths or root / "SKILL.md" not in seen:
            raise NativeOutcome("unavailable", "executor_scope_unverified")
        return root / "SKILL.md"


def _staged_files(root, stack):
    files = set()
    for path in root.iterdir():
        if path.is_dir():
            pinned = stack.enter_context(pin_directory(path))
            files.update(_staged_files(pinned, stack))
        elif plain_file(path, single_link=True):
            files.add(path)
    return files
