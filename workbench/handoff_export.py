"""Re-export an exact historical H1 for a signed-in participant (AD-7/12, ADR-0032/35)."""

from dataclasses import dataclass
from hashlib import sha256
import re

from . import handoff_confirm, handoff_package, handoff_prepare, operation_access
from .paths import ProjectError


ROUTE = "/api/projects/handoff/export"
COMMAND = "export-handoff"
IDENTITY_HEADERS = {
    "workspace_id": "X-Local01-Workspace",
    "project_id": "X-Local01-Project",
    "confirmation_id": "X-Local01-Confirmation",
}
DIGEST_HEADER = "X-Local01-SHA256"
_CONFIRMATION = re.compile(r"[a-f0-9]{32}")


@dataclass(frozen=True)
class Download:
    payload: bytes
    scope: tuple[str, str]
    confirmation_id: str

    def headers(self):
        workspace_id, project_id = self.scope
        return {
            IDENTITY_HEADERS["workspace_id"]: workspace_id,
            IDENTITY_HEADERS["project_id"]: project_id,
            IDENTITY_HEADERS["confirmation_id"]: self.confirmation_id,
            DIGEST_HEADER: sha256(self.payload).hexdigest(),
            "Content-Disposition": f'attachment; filename="handoff-{self.confirmation_id}.zip"',
        }


def request(index, body):
    if body.keys() != handoff_prepare.PROJECT_FIELDS | {"confirmation_id"}:
        raise ProjectError("invalid_request", "Send the selected project and exact confirmation ID.")
    owner = operation_access.verified_owner()
    scope = handoff_prepare.project_scope(index, body)
    confirmation_id = body["confirmation_id"]
    if not isinstance(confirmation_id, str) or not _CONFIRMATION.fullmatch(confirmation_id):
        raise ProjectError("invalid_confirmation_reference", "Use the exact confirmation ID from the H1 receipt.")
    with index.project_observation(body["name"], scope[1]) as (connection, *_):
        receipt, snapshot, originals = handoff_confirm.frozen_confirmation(connection, scope, confirmation_id)
    payload = handoff_package.build(receipt, snapshot, originals)
    if operation_access.verified_owner() != owner:
        raise ProjectError("owner_unverified", "The delivery participant changed during export.")
    return Download(payload, scope, confirmation_id)
