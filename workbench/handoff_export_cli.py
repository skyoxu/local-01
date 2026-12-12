"""Publish the authenticated, frozen H1 archive without replacing local files."""

from hashlib import sha256
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import handoff_export, handoff_package
from .paths import ProjectError, pin_directory, pin_project_file, plain_file, workspace_path


def add_command(commands):
    export = commands.add_parser(handoff_export.COMMAND, help="Save the ZIP for an exact existing H1.")
    export.add_argument("name", help="Initialized project name.")
    export.add_argument("confirmation_id", help="Exact confirmation ID from the H1 receipt.")
    export.add_argument("--project-id", required=True, help="Exact initialized project ID.")
    export.add_argument("--output", required=True, type=Path, help="Destination for the complete ZIP.")


def _existing(path, payload):
    if not plain_file(path, single_link=True):
        return False
    with pin_project_file(path, protect_contents=True) as pinned, pinned.open("rb") as source:
        if source.read(len(payload) + 1) != payload:
            raise ProjectError("export_destination_exists", "Choose another output path. The existing file differs.", path)
    return True


def _publish(path, payload):
    path = workspace_path(path)
    with pin_directory(path.parent) as folder:
        if folder != path.parent:
            raise ProjectError("unsafe_path", "Choose an output directory without indirect path components.", path)
        if _existing(path, payload):
            return "already_present"
        temporary = None
        try:
            with NamedTemporaryFile(dir=folder, prefix=".local01-handoff-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            # A same-directory rename on Windows is atomic and fails if the target exists.
            try:
                temporary.rename(path)
                temporary = None
            except FileExistsError:
                if not _existing(path, payload):
                    raise
                return "already_present"
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return "exported"


def run(instance, args):
    selection = {"name": args.name, "project_id": args.project_id, "confirmation_id": args.confirmation_id}
    payload, headers = instance.download("POST", handoff_export.ROUTE, selection, handoff_package.MEDIA_TYPE)
    identity = {key: selection[key] for key in ("project_id", "confirmation_id")}
    expected = {**identity, "workspace_id": instance.workspace_id}
    digest = sha256(payload).hexdigest()
    if (headers.get(handoff_export.DIGEST_HEADER) != digest
            or any(headers.get(header) != expected[key] for key, header in handoff_export.IDENTITY_HEADERS.items())):
        raise ProjectError("invalid_handoff_download", "The download did not match the selected H1 or its digest.")
    try:
        status = _publish(args.output, payload)
    except OSError as error:
        raise ProjectError("export_destination_io", "Could not publish the complete handoff ZIP.", args.output) from error
    return {"status": status, **expected, "output": str(args.output), "sha256": digest, "size_bytes": len(payload)}
