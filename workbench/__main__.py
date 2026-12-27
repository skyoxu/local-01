"""Command-line entry for a Local 01 Windows workspace."""

from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import sys
from uuid import uuid4

from . import handoff_export, handoff_export_cli, handoff_reader
from .execution_cli import COMMANDS, add_execution_commands, run_execution_command
from .intake import INTAKE_ROUTE, IntakeContent, IntakeSubmission
from .instance import DEFAULT_WORKSPACE, EXECUTOR_ROUTE, OPEN_ROUTE, PROJECTS_ROUTE, ensure_instance, find_instance
from .paths import ProjectError
from .projects import EXECUTORS
from .service import STOP_ROUTE, serve


def main() -> int:
    if sys.argv[1:2] == ["_serve"] and len(sys.argv) == 3:
        try:
            return serve(sys.argv[2])
        except (OSError, ProjectError) as error:
            code = error.code if isinstance(error, ProjectError) else "service_io"
            print(json.dumps({"error": {"code": code, "message": str(error)}}), file=sys.stderr)
            return 1

    parser = argparse.ArgumentParser(description="Manage projects in the local GDD workbench.")
    parser.add_argument("--workspace", default=DEFAULT_WORKSPACE, help="Path to the selected workbench.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Scan project directories without modifying them.")
    for command in ("create", "open"):
        selection = commands.add_parser(command, help=f"{command.title()} a named project.")
        selection.add_argument("name")
        if command == "create":
            research = selection.add_mutually_exclusive_group()
            research.add_argument("--start-research", action="store_true")
            research.add_argument("--skip-research", action="store_true")
    preference = commands.add_parser("executor", help="Show or set the executor for an initialized project.")
    preference.add_argument("name")
    preference.add_argument("executor", nargs="?", choices=EXECUTORS)
    chat = commands.add_parser("chat", help="Save original chat text for a project.")
    text_import = commands.add_parser("import-txt", help="Import the exact bytes of a readable TXT file.")
    for intake in (chat, text_import):
        intake.add_argument("name", help="Initialized project name.")
        intake.add_argument("--base-revision", type=int, help="Revision from an earlier project view.")
        intake.add_argument("--operation-id", help="Reuse the same ID and base revision when retrying explicitly.")
    chat.add_argument("text", help="Original chat text.")
    text_import.add_argument("path", type=Path, help="Path to a local TXT file.")
    text_import.add_argument("--edit-source-id", help="Exact selected GDD being edited.")
    text_import.add_argument("--thread-id", help="Main conversation owning that GDD. Requires --edit-source-id.")
    commands.add_parser("status", help="Show the verified local service address.")
    commands.add_parser("stop", help="Stop the selected workspace's local service.")
    add_execution_commands(commands)
    handoff_export_cli.add_command(commands)
    handoff_reader.add_command(commands)
    args = parser.parse_args()

    pending_intake = None
    pending_execution = {}
    try:
        if args.command == handoff_reader.COMMAND:
            result = handoff_reader.run(args)
        elif args.command in ("status", "stop"):
            instance = find_instance(args.workspace)
            if instance is None:
                result = {"status": "stopped"}
            elif args.command == "stop":
                result = instance.command().request("POST", STOP_ROUTE)
            else:
                result = {"status": "ready", "url": instance.url, "pid": instance.pid}
        elif args.command == handoff_export.COMMAND:
            result = handoff_export_cli.run(ensure_instance(args.workspace).command(observe=True), args)
        elif args.command in COMMANDS:
            result = run_execution_command(ensure_instance(args.workspace), args, pending_execution)
        elif args.command == "executor":
            instance = ensure_instance(args.workspace).command()
            project = instance.request("POST", OPEN_ROUTE, {"name": args.name})["project"]
            if project["status"] != "ready":
                raise ProjectError("project_uninitialized", "Initialize the project before choosing an executor.")
            if args.executor is None:
                result = {"project_id": project["id"], "executor": project["options"]["executor"]}
            else:
                result = instance.request("POST", EXECUTOR_ROUTE, {
                    "name": project["name"], "project_id": project["id"], "executor": args.executor,
                })
        elif args.command in ("chat", "import-txt"):
            content = IntakeContent.chat(args.text) if args.command == "chat" else IntakeContent.read_file(args.path)
            operation_id = args.operation_id if args.operation_id is not None else uuid4().hex
            base = args.base_revision
            edit_source_id = getattr(args, "edit_source_id", None)
            thread = getattr(args, "thread_id", None)
            if thread is not None and (not thread or not edit_source_id):
                raise ProjectError("invalid_request", "Use --thread-id with --edit-source-id.")
            submission = IntakeSubmission(operation_id, 0 if base is None else base, content, edit_source_id, thread)
            instance = ensure_instance(args.workspace).command()
            project = instance.request("POST", OPEN_ROUTE, {"name": args.name})["project"]
            if project["status"] != "ready":
                raise ProjectError("project_uninitialized", "Initialize the project before submitting input.")
            if base is None:
                base = next(
                    (source["base_revision"] for source in project["sources"] if source["operation_id"] == operation_id),
                    project["revision"],
                )
                submission = IntakeSubmission(operation_id, base, content, edit_source_id, thread)
            pending_intake = submission
            result = instance.request("POST", INTAKE_ROUTE, submission.payload(project["name"], project["id"]))
            if thread is not None:
                if (result.get("status") != "revised" or result.get("project_id") != project["id"]
                        or result.get("operation_id") != operation_id or result.get("thread_id") != thread
                        or not result.get("version_id")):
                    raise ValueError("The revision receipt did not match this working document.")
            elif (result["project_id"] != project["id"]
                    or result["source"]["operation_id"] != submission.operation_id
                    or result["source"]["base_revision"] != submission.base_revision
                    or result["source"].get("edit_source_id") != submission.edit_source_id):
                raise ValueError("The intake receipt did not match the submitted operation.")
        else:
            instance = ensure_instance(args.workspace).command(observe=args.command in ("list", "open"))
            if args.command == "list":
                result = instance.request("GET", PROJECTS_ROUTE)
            else:
                route = OPEN_ROUTE if args.command == "open" else PROJECTS_ROUTE
                request = {"name": args.name}
                for field in ("start_research", "skip_research"):
                    if getattr(args, field, False):
                        request[field] = True
                result = instance.request("POST", route, request)
    except (ProjectError, OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
        if isinstance(error, ProjectError) and (not (pending_intake or pending_execution) or error.code != "project_io"):
            detail = {"code": error.code, "message": str(error)}
            if error.details is not None:
                detail["details"] = error.details
        elif pending_intake is not None:
            detail = {
                "code": "outcome_unknown",
                "message": "Intake may have been saved. Retry the same input with this operation ID and base revision.",
                "operation_id": pending_intake.operation_id,
                "base_revision": pending_intake.base_revision,
            }
        elif pending_execution:
            detail = {
                "code": "outcome_unknown",
                "message": "Check task events or retry with this operation ID and the same request fields.",
                **pending_execution,
            }
        elif isinstance(error, TimeoutError):
            detail = {
                "code": "outcome_unknown",
                "message": "The service did not respond. Check the current project state before retrying.",
            }
        else:
            detail = {"code": "service_io", "message": str(error)}
        print(json.dumps({"error": detail}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
