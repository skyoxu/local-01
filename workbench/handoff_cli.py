"""Submit decisions about an observed review from the local CLI (AD-2, AD-5, ADR-0032)."""

from http.client import HTTPException
from os.path import normcase
import sys
from uuid import uuid4

from . import handoff_confirm, handoff_prepare, delivery_cli
from .handoff_actions import DEFER_COMMAND, DEFER_ROUTE, RETURN_COMMAND, RETURN_ROUTE
from .handoff_evidence import RESULT_FIELDS
from .handoff_review import COMMAND as REVIEW_COMMAND, ROUTE as REVIEW_ROUTE
from .paths import ProjectError


COMMANDS = (*delivery_cli.COMMANDS, REVIEW_COMMAND, RETURN_COMMAND, DEFER_COMMAND, handoff_prepare.PREPARE_COMMAND,
            handoff_prepare.PREPARED_COMMAND, handoff_confirm.COMMAND, handoff_confirm.RECEIPT_COMMAND)


def add_commands(commands):
    delivery_cli.add_commands(commands)
    review = commands.add_parser(REVIEW_COMMAND, help="Review a current GDD and explicitly selected design evidence.")
    review.add_argument("name")
    _add_selection(review)

    preparation = commands.add_parser(handoff_prepare.PREPARE_COMMAND, help="Save the exact review you have seen.")
    prepared = commands.add_parser(handoff_prepare.PREPARED_COMMAND, help="Reopen a saved review reference.")
    confirm = commands.add_parser(handoff_confirm.COMMAND, help="Replay an existing legacy H1 operation.")
    receipt = commands.add_parser(handoff_confirm.RECEIPT_COMMAND, help="Look up a confirmation operation without signing.")
    for command in (preparation, prepared, confirm, receipt):
        command.add_argument("name")
        command.add_argument("--project-id", required=True, help="Project ID shown by review.")
    receipt.add_argument("operation_id")
    preparation.add_argument("--review-id", required=True, help="Exact review ID shown by review.")
    preparation.add_argument("--base-revision", type=int, required=True, help="Project revision shown by review.")
    preparation.add_argument("--baseline-confirmation-id", help="Latest confirmation ID shown by review, if present.")
    _add_selection(preparation, required=True)
    prepared.add_argument("preparation_id")
    confirm.add_argument("preparation_id")
    confirm.add_argument("--review-id", required=True, help="Exact review ID from the prepared receipt.")
    confirm.add_argument("--base-revision", type=int, required=True, help="Project revision from the prepared receipt.")
    confirm.add_argument("--confirm", action="store_true", help="Open the interactive confirmation prompt.")
    confirm.add_argument("--operation-id", help="Reuse this ID and review fields if the response is interrupted.")

    returning = commands.add_parser(RETURN_COMMAND, help="Return an exact item from your observed review.")
    for field in ("name", "item_id", "reason"):
        returning.add_argument(field)
    deferring = commands.add_parser(DEFER_COMMAND, help="Record a non-core observation and its follow-up.")
    for field in ("name", "observation", "reason", "owner", "next_verification"):
        deferring.add_argument(field)
    deferring.add_argument("--item-id", help="Optionally bind the observation to an item from defer_targets.")
    for action in (returning, deferring):
        action.add_argument("--project-id", required=True, help="Project ID shown by review.")
        action.add_argument("--review-id", required=True, help="Exact review ID shown by review.")
        action.add_argument("--base-revision", type=int, required=True, help="Project revision shown by review.")
        action.add_argument("--operation-id", help="Reuse this ID if the response is interrupted.")
        _add_selection(action, required=True)


def _add_selection(parser, *, required=False):
    parser.add_argument("--source-id", action="append", required=required)
    parser.add_argument("--source-revision", action="append", type=int, required=required)
    parser.add_argument("--mechanics-result-id", action="append",
                        help="Exact extraction result from the review choices.")
    parser.add_argument("--mechanic-id", dest="mechanic_ids", action="append", default=[],
                        help="Exact mechanic ID within that extraction. Repeat to select more than one.")
    parser.add_argument("--pillar-result-id", action="append",
                        help="Exact pillar evaluation result from the review choices.")
    parser.add_argument("--ux-result-id", action="append", help="Optional exact native UX pair from the review choices.")


def _check_prepared(instance, result, args, **expected):
    if (result.get("status") != "prepared" or result.get("workspace_id") != instance.workspace_id
            or result.get("project_id") != args.project_id or normcase(result["project_name"]) != normcase(args.name)
            or any(result.get(field) != value for field, value in expected.items())):
        raise ValueError("The prepared review did not match the requested project and review.")


def _prepared_request(args):
    return {"name": args.name, "project_id": args.project_id, "preparation_id": args.preparation_id}


def _confirm(instance, args):
    if not args.confirm or not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ProjectError("confirmation_required", "Use --confirm in an interactive terminal to record H1 as the creator.")
    reference = _prepared_request(args)
    prepared = instance.request("POST", handoff_prepare.PREPARED_ROUTE, reference)
    _check_prepared(instance, prepared, args, preparation_id=args.preparation_id,
                    review_id=args.review_id, project_revision=args.base_revision)
    command = f"CONFIRM {prepared['review_id']}"
    print(f"Record H1 for {prepared['project_name']} at project revision {prepared['project_revision']} "
          f"and source revision {prepared['source_revision']}.\nType {command} to confirm: ",
          file=sys.stderr, end="", flush=True)
    try:
        accepted = input() == command
    except (EOFError, KeyboardInterrupt):
        accepted = False
    if not accepted:
        raise ProjectError("confirmation_cancelled", "H1 was not recorded.")
    operation = args.operation_id if args.operation_id is not None else uuid4().hex
    try:
        receipt = instance.request("POST", handoff_confirm.ROUTE, {
            **reference, "review_id": args.review_id, "base_revision": args.base_revision,
            "operation_id": operation, "confirmed": True,
        })
        expected = {"status": "confirmed", "workspace_id": instance.workspace_id, "project_id": args.project_id,
                    "review_id": args.review_id, "project_revision": args.base_revision, "snapshot_id": args.review_id,
                    "source": prepared["portfolio"]["source"]}
        if not isinstance(receipt, dict) or any(receipt.get(field) != value for field, value in expected.items()):
            raise ValueError("The H1 receipt did not match the confirmed project and review.")
    except ProjectError as error:
        if error.code != "project_io":
            raise
        failure = error
    except (KeyboardInterrupt, OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        failure = error
    else:
        return receipt
    raise ProjectError(
        "outcome_unknown", "Check this operation with confirmation-receipt in the same workspace before another submission.",
        details={"operation_id": operation,
                 "receipt_arguments": [handoff_confirm.RECEIPT_COMMAND, args.name, operation, "--project-id", args.project_id]},
    ) from failure


def _receipt(instance, args):
    result = instance.request("POST", handoff_confirm.RECEIPT_ROUTE, {
        "name": args.name, "project_id": args.project_id, "operation_id": args.operation_id,
    })
    receipt = result.get("receipt")
    expected = {"workspace_id": instance.workspace_id, "project_id": args.project_id, "operation_id": args.operation_id}
    scoped = (isinstance(receipt, dict) and receipt.get("status") == "confirmed"
              and all(receipt.get(field) == expected[field] for field in ("workspace_id", "project_id")))
    if (any(result.get(field) != value for field, value in expected.items())
            or not ((result.get("status") == "confirmed" and scoped)
                    or (result.get("status") == "not_registered" and "receipt" in result and receipt is None))):
        raise ValueError("The lookup did not match the confirmation operation and project.")
    return result


def run(instance, args, pending):
    if args.command in delivery_cli.COMMANDS:
        return delivery_cli.run(instance, args)
    if args.command == handoff_confirm.COMMAND:
        return _confirm(instance, args)
    if args.command == handoff_confirm.RECEIPT_COMMAND:
        return _receipt(instance, args)
    if args.command == handoff_prepare.PREPARED_COMMAND:
        result = instance.request("POST", handoff_prepare.PREPARED_ROUTE, _prepared_request(args))
        _check_prepared(instance, result, args, preparation_id=args.preparation_id)
        return result

    exact = {}
    for field in ("source_id", "source_revision", *RESULT_FIELDS):
        values = getattr(args, field) or []
        if len(values) > 1:
            raise ProjectError("invalid_review_selection", "Use each exact source or result option only once.")
        exact[field] = values[0] if values else None
    selection = {field: exact[field] for field in RESULT_FIELDS}
    selection["mechanic_ids"] = args.mechanic_ids
    supplied = {field: value for field, value in selection.items() if value}
    source = (exact["source_id"], exact["source_revision"])
    request = {"name": args.name, "source_id": source[0], "source_revision": source[1], **supplied}
    if args.command == REVIEW_COMMAND:
        result = instance.request("POST", REVIEW_ROUTE, request)
        selected = result["source"] or {"id": None, "revision": None}
        combination = result.get("combination")
        matches = (isinstance(combination, dict) and combination.get("selection") == selection
                   if "combination" in result else not supplied)
        if (result["workspace_id"] != instance.workspace_id
                or normcase(result["project_name"]) != normcase(args.name)
                or (selected["id"], selected["revision"]) != source or not matches):
            raise ValueError("The review did not match the selected workspace, project, GDD and evidence.")
        return result

    if args.command == handoff_prepare.PREPARE_COMMAND:
        result = instance.request("POST", handoff_prepare.PREPARE_ROUTE, {
            **request, "project_id": args.project_id, "review_id": args.review_id, "base_revision": args.base_revision,
            "baseline_confirmation_id": args.baseline_confirmation_id,
        })
        _check_prepared(instance, result, args, review_id=args.review_id, project_revision=args.base_revision,
                        source_id=source[0], source_revision=source[1],
                        baseline_confirmation_id=args.baseline_confirmation_id)
        selection["mechanic_ids"] = sorted(selection["mechanic_ids"])
        if result["portfolio"]["selection"] != selection:
            raise ValueError("The prepared review did not match the selected design evidence.")
        return result

    operation = args.operation_id if args.operation_id is not None else uuid4().hex
    pending.update(operation_id=operation, base_revision=args.base_revision, review_id=args.review_id)
    fields = ("project_id", "base_revision", "review_id", "reason")
    deferring = args.command == DEFER_COMMAND
    if deferring:
        fields += ("owner", "next_verification")
        request["observation"] = args.observation
    request.update(operation_id=operation, **{key: getattr(args, key) for key in fields})
    if args.item_id is not None:
        request["item_id"] = args.item_id
    expected = {"decision": "defer" if deferring else "return", "workspace_id": instance.workspace_id,
                "operation_id": operation, "source_id": source[0], "source_revision": source[1],
                **{key: request[key] for key in fields}}
    result = instance.request("POST", DEFER_ROUTE if deferring else RETURN_ROUTE, request)
    if deferring:
        matches = (result["item"]["label"] == args.observation and
                   (result["target"]["item_id"] == args.item_id if args.item_id is not None
                    else result["target"]["kind"] == "portfolio"))
    else:
        matches = result["item"]["item_id"] == args.item_id
    if any(result.get(key) != value for key, value in expected.items()) or not matches:
        raise ValueError("The decision receipt did not match the observed review, item and operation.")
    return result
