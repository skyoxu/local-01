"""Browser data scope, separate from the trusted desktop CLI (ADR-0031, ADR-0035)."""

from contextlib import ExitStack
from pathlib import Path
import re

from .paths import ProjectError, pin_directory, pin_project_file
from .projects import ProjectIndex


# Only a host-side release can add a verified integration root. No drive wildcard,
# sibling-name inference, request, environment or per-project setting grants access.
REPOSITORIES = (Path(__file__).resolve().parents[1],)
_TASK = re.compile("[a-f0-9]{32}")


def require_workspace(path):
    if (not path.is_absolute() or ".." in path.parts or
            not any(path.is_relative_to(root) for root in REPOSITORIES)):
        raise ProjectError("browser_scope", "This workspace is outside the approved repositories.")
    if ProjectIndex(path).canonical_workspace() != path:
        raise ProjectError("browser_scope", "The workspace identity changed.")


def asset(root, name):
    with ExitStack() as stack:
        for directory in (*reversed(root.parents), root):
            if stack.enter_context(pin_directory(directory)) != directory:
                raise ProjectError("browser_scope", "Unexpected asset directory.")
        file = stack.enter_context(pin_project_file(root / name, protect_contents=True))
        if file.parent != root or file.name != name:
            raise ProjectError("browser_scope", "Unexpected asset file.")
        return file.read_bytes()


def present(value):
    # A task handle is not a file path. The existing project/session ownership
    # checks still run after the handle is translated back on resume.
    if isinstance(value, (list, tuple)):
        return [present(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {key: present(item) for key, item in value.items()}
    if "directory" in result and "task_id" in result:
        result["directory"] = "task:" + str(result["task_id"])
    return result


def bind_resume(body, private_root):
    if "directory" not in body:
        return
    task = body.get("task_id")
    if not isinstance(task, str) or not _TASK.fullmatch(task) or body["directory"] != "task:" + task:
        raise ProjectError("browser_scope", "Reopen this task before continuing.")
    body["directory"] = str(private_root / "tasks" / task)
