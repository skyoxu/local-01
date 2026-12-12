"""Pin the per-workspace OpenCode OAuth store separately from task profiles (ADR-0034)."""

from contextlib import contextmanager
from pathlib import Path
import re

from .native import NativeOutcome
from .paths import attributes, pin_directory, plain_file


STORE_ENV = "LOCAL01_OPENCODE_CREDENTIAL_DB"
DATABASE = "credential.sqlite3"
_WORKSPACE_ID = re.compile(r"[a-f0-9]{64}")


@contextmanager
def profile(root: Path, workspace_id: str):
    if not isinstance(workspace_id, str) or not _WORKSPACE_ID.fullmatch(workspace_id):
        raise NativeOutcome("unavailable", "opencode_shared_auth_scope")
    with pin_directory(root) as pinned_root:
        locations = pinned_root / "opencode-chatgpt"
        locations.mkdir(exist_ok=True)
        with pin_directory(locations) as pinned_locations:
            directory = pinned_locations / workspace_id
            directory.mkdir(exist_ok=True)
            with pin_directory(directory) as pinned:
                for name in (DATABASE, DATABASE + "-wal", DATABASE + "-shm"):
                    path = pinned / name
                    if attributes(path) is not None and not plain_file(path, single_link=True):
                        raise NativeOutcome("unavailable", "opencode_shared_auth_scope")
                yield pinned
