"""Explicit interactive delivery confirmation via the same scoped service. AD-7/12, ADR-0032/35."""

from http.client import HTTPException
import json
import sys
from pathlib import Path
from uuid import uuid4

from . import delivery_owner, delivery_selection
from .paths import ProjectError
from .save_evidence import digest


COMMANDS = ("delivery-status", "confirm-delivery", "delivery-receipt", "export-delivery")


def add_commands(commands):
    status = commands.add_parser(COMMANDS[0], help="Read the selection, evidence, signer eligibility and signed history.")
    confirm = commands.add_parser(COMMANDS[1], help="Review and confirm a passing selection in the current signed-in session.")
    receipt = commands.add_parser(COMMANDS[2], help="Read one delivery confirmation operation without submitting.")
    export = commands.add_parser(COMMANDS[3], help="Export the exact signed snapshot shown by delivery-status.")
    export.add_argument("--generation", type=int, required=True, help="Current generation from delivery-status.")
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--operation-id")
    for parser in (status, confirm, receipt, export):
        parser.add_argument("name")
        parser.add_argument("--project-id", required=True)
        parser.add_argument("--thread-id", help="Main conversation owning the current working GDD.")
    export.add_argument("snapshot_id")
    confirm.add_argument("--review-id", required=True, help="Review ID shown by delivery-status.")
    confirm.add_argument("--confirm", action="store_true")
    confirm.add_argument("--operation-id")
    receipt.add_argument("operation_id")


def run(instance, args):
    project = dict(name=args.name, project_id=args.project_id)
    if getattr(args, "thread_id", None):
        project.update(thread_id=args.thread_id)
    expected = dict(workspace_id=instance.workspace_id, project_id=args.project_id)
    if args.command == "export-delivery":
        return _export(instance, args, project, expected)
    if args.command == "delivery-receipt":
        result = instance.request("POST", delivery_owner.RECEIPT, dict(project, operation_id=args.operation_id))
        if (result.get("operation_id") != args.operation_id or not expected.items() <= result.items()
                or result["receipt"] and not expected.items() <= result["receipt"].items()):
            raise ProjectError("operation_conflict", "Recheck the receipt and its original project.")
        return result
    if args.command == "confirm-delivery" and not (args.confirm and sys.stdin.isatty() and sys.stderr.isatty()):
        raise ProjectError("confirmation_required", "Use --confirm in an interactive terminal.")
    view = instance.request("POST", delivery_selection.READ, project)
    if not expected.items() <= view.items():
        raise ProjectError("project_changed", "Check the original selection.")
    if args.command == "delivery-status":
        return view
    owner = view["owner"]
    if not owner["can_confirm"]:
        raise ProjectError(owner.get("reason", "review_changed"), "Reopen the session and check delivery-status.")
    if args.review_id != view["preflight"].get("review_id"):
        raise ProjectError("review_changed", "Review the current delivery-status before H1.")
    command = "CONFIRM " + args.review_id
    summary = dict(project=project, root=view["root"], members=owner["members"], decisions=owner["decisions"],
                   differences=owner["changes"], signer=owner["signer_id"], sections=owner["sections"],
                   pins=view["pins"], evidence=view["preflight"])
    print(json.dumps(summary, ensure_ascii=False, indent=2), file=sys.stderr)
    print(f"Type {command} to record H1 for this exact version: ", file=sys.stderr, end="", flush=True)
    try:
        accepted = input() == command
    except (KeyboardInterrupt, EOFError):
        accepted = False
    if not accepted:
        raise ProjectError("confirmation_cancelled", "H1 was not recorded.")
    operation = args.operation_id or uuid4().hex
    request = dict(project, operation_id=operation, review_id=args.review_id, confirmed=True,
                   seen=owner["seen"], generation=view["generation"], combination_id=view["combination_id"])
    try:
        result = instance.request("POST", delivery_owner.CONFIRM, request)
        expected.update(status="confirmed", decision="H1", creator=owner["signer_id"],
                        combination_id=view["combination_id"], members_sha256=digest(owner["members"]))
        if not expected.items() <= result.items() or not result["snapshot_id"]:
            raise ValueError
        return result
    except ProjectError as error:
        if error.code != "project_io":
            raise
    except (KeyboardInterrupt, OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise ProjectError("outcome_unknown", "Read delivery-receipt before another submission.",
                       details=dict(operation_id=operation, project_id=args.project_id))


def _export(instance, args, project, expected):
    from hashlib import sha256
    from io import BytesIO
    from types import SimpleNamespace
    from . import delivery_export, handoff_export, handoff_export_cli, handoff_package, handoff_reader

    operation = args.operation_id or uuid4().hex
    request = dict(project, operation_id=operation, generation=args.generation, snapshot_id=args.snapshot_id,
                   export=True)
    try:
        payload, headers = instance.download("POST", delivery_export.EXPORT, request, handoff_package.MEDIA_TYPE)
        read = instance.request("POST", delivery_export.RECEIPT, dict(project, operation_id=operation))
    except (OSError, HTTPException, ProjectError) as error:
        if isinstance(error, ProjectError) and error.code != "project_io":
            raise
        raise ProjectError("outcome_unknown", "Check delivery-status for this export before retrying.",
                           details=dict(operation_id=operation)) from error
    decision = handoff_reader.run(SimpleNamespace(path=BytesIO(payload), member=None))["decision"]
    identity = dict(expected, confirmation_id=decision["confirmation_id"])
    checksum = sha256(payload).hexdigest()
    fields = dict(identity, snapshot_id=args.snapshot_id, root_id=decision["root_id"],
                  members_sha256=decision["members_sha256"], revision=decision["revision"])
    record = dict(fields, sha256=checksum, size_bytes=len(payload), operation_id=operation,
                  status="generated", generation=args.generation)
    if (headers.get(handoff_export.DIGEST_HEADER) != checksum
            or any(headers.get(header) != identity[k] for k,header in handoff_export.IDENTITY_HEADERS.items())
            or not fields.items() <= decision.items() or not record.items() <= (read["receipt"] or {}).items()):
        raise ProjectError("invalid_handoff_download", "The selected snapshot, package and receipt must match.")
    try:
        status = handoff_export_cli._publish(args.output, payload)
    except OSError as error:
        raise ProjectError("export_destination_io", "Package generated. The ZIP was not saved.", args.output) from error
    return dict(read["receipt"], status=status, output=str(args.output))
