"""Native workbench command-line task calls (AD-2, AD-3)."""

from uuid import uuid4

from .design_flow import DESIGN_FLOW_ROUTE
from .design_portfolio import PORTFOLIO_COMMAND, PORTFOLIO_ROUTE
from .execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, RESUME_ROUTE, RUN_ROUTE
from .execution_runs import CONTROL_ROUTE
from .gds_registry import CATALOG_ROUTE
from .gds_workflow import GDS_ADAPTER, GDS_ADAPTER_ROUTE
from . import handoff_cli, interview_cli, kb_service, opencode_research_login
from .instance import OPEN_ROUTE
from .mechanics import MECHANICS_COMMAND, MECHANICS_ROUTE
from .mechanics_state import DISCARD_ROUTE
from .narrative_options import SOURCE_ROUTE as OPTION_SOURCE_ROUTE
from .paths import ProjectError
from .project_options import CHOICES as OPTION_ACTIONS, HISTORY_ROUTE as OPTION_HISTORY_ROUTE, OPTIONS_ROUTE
from .rule_checks import CHECK_COMMAND, CHECK_ROUTE, CHECK_VIEW_COMMAND, CHECK_VIEW_ROUTE
from .session_replacement import REPLACE_ROUTE
from .project_chat import HISTORY_ROUTE as CHAT_HISTORY_ROUTE
from .pillars import PILLAR_COMMAND, PILLAR_ROUTE
from .pillars_decisions import CHOICES, DECISION_COMMAND, DECISION_ROUTE, OPTIONAL_FIELDS, REQUEST_FIELDS

COMMANDS = (kb_service.COMMAND, "run", "events", "stop-task", "recover-task", "cancel-unsent", "replace-session", "resume", "parent-result", "gds-catalog", "design-flow", GDS_ADAPTER,
            MECHANICS_COMMAND, "discard-mechanic-fact", PILLAR_COMMAND, DECISION_COMMAND, PORTFOLIO_COMMAND,
            CHECK_COMMAND, CHECK_VIEW_COMMAND, *handoff_cli.COMMANDS, "options", "option-source", "option-history",
            interview_cli.COMMAND, opencode_research_login.COMMAND, opencode_research_login.CHAT_COMMAND,
            opencode_research_login.WORKSPACE_COMMAND, "chat-history")
_TERMINAL_FIELDS = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")

def add_execution_commands(commands):
    kb_service.add_command(commands)
    interview_cli.add_command(commands)
    commands.add_parser(opencode_research_login.WORKSPACE_COMMAND, help="Sign in to ChatGPT for Local 01.")
    for command, scope in ((opencode_research_login.COMMAND, "research task"),
                           (opencode_research_login.CHAT_COMMAND, "conversation")):
        login = commands.add_parser(command, help=f"Sign in to Local 01 ChatGPT from a saved OpenCode {scope}.")
        login.add_argument("name")
        login.add_argument("task_id")
    chat_history = commands.add_parser("chat-history", help="Read the project's saved creative conversation.")
    chat_history.add_argument("name")
    chat_history_selection = chat_history.add_mutually_exclusive_group()
    chat_history_selection.add_argument("--thread-id")
    chat_history_selection.add_argument("--operation-id")
    chat_history.add_argument("--before", type=int)
    handoff_cli.add_commands(commands)
    options = commands.add_parser("options", help="Read or change an initialized project's choices.")
    options.add_argument("name")
    options.add_argument("scope", nargs="?", choices=OPTION_ACTIONS)
    options.add_argument("action", nargs="?", choices=sorted({action for choices in OPTION_ACTIONS.values() for action in choices}))
    options.add_argument("--generation", type=int, help="Observed generation from an earlier read or a retry.")
    options.add_argument("--operation-id")
    options.add_argument("--suggestion-id", help="The suggestion ID shown by options for accept or decline.")
    history = commands.add_parser("option-history", help="Read earlier project choices or one saved receipt.")
    history.add_argument("name")
    history_selection = history.add_mutually_exclusive_group()
    history_selection.add_argument("--before", type=int)
    history_selection.add_argument("--operation-id")
    original = commands.add_parser("option-source", help="Read the exact GDD lines cited by a narrative choice.")
    original.add_argument("name")
    original.add_argument("source_id")
    original.add_argument("source_revision", type=int)
    original.add_argument("source_sha256")
    original.add_argument("line", type=int)
    original.add_argument("--start", type=int)
    original.add_argument("--end", type=int)
    commands.add_parser("gds-catalog", help="Check the seven pinned GDS workflows.")
    extraction = commands.add_parser(MECHANICS_COMMAND, help="Extract source-linked facts from the selected GDD.")
    extraction.add_argument("name")
    extraction.add_argument("--thread-id", help="Main conversation owning the working GDD.")
    extraction.add_argument("--source-id", required=True)
    selection = extraction.add_mutually_exclusive_group()
    selection.add_argument("--focus", default="", help="Documented row ID, exact ID@line, or topic.")
    selection.add_argument("--review-task-id", help="Review changed sections using the selected earlier extraction.")
    extraction.add_argument("--base-revision", type=int)
    extraction.add_argument("--operation-id")
    pillar = commands.add_parser(PILLAR_COMMAND, help="Review the selected GDD's design pillars and mechanic fit.")
    pillar.add_argument("name")
    pillar.add_argument("--source-id", required=True)
    pillar.add_argument("--base-revision", type=int)
    pillar.add_argument("--operation-id")
    decision = commands.add_parser(DECISION_COMMAND, help="Save your decision on an exact pillar finding.")
    for field in ("name", "task_id", "result_id", "finding_id", "source_id", "source_sha256"):
        decision.add_argument(field)
    decision.add_argument("source_revision", type=int)
    decision.add_argument("choice", choices=CHOICES)
    decision.add_argument("reason")
    decision.add_argument("--wording")
    decision.add_argument("--tension-scope")
    decision.add_argument("--option-id", help="Explicit saved proposal or design-test option to adopt.")
    decision.add_argument("--operation-id")
    portfolio = commands.add_parser(PORTFOLIO_COMMAND, help="Read design direction and paired UX evidence for a GDD.")
    portfolio.add_argument("name")
    portfolio.add_argument("--source-id", required=True)
    portfolio.add_argument("--source-revision", type=int, required=True)
    for command, message in ((CHECK_COMMAND, "Check the selected GDD with local rules."),
                             (CHECK_VIEW_COMMAND, "Read current or historical GDD evidence.")):
        checks = commands.add_parser(command, help=message)
        checks.add_argument("name")
        checks.add_argument("--thread-id", help="Main conversation owning the working GDD.")
        checks.add_argument("--source-id")
        checks.add_argument("--source-revision", type=int)
        if command == CHECK_COMMAND:
            checks.add_argument("--base-revision", type=int)
            checks.add_argument("--operation-id")
    discard = commands.add_parser("discard-mechanic-fact", help="Save the creator's disposition on a fact.")
    for field in ("name", "task_id", "result_id", "fact_id", "source_id", "reason"):
        discard.add_argument(field)
    discard.add_argument("--operation-id")
    for command, help_text in (("run", "Dispatch a design task to the project's executor."),
                               (GDS_ADAPTER, "Invoke one of the four shared GDS workflow mappings.")):
        run = commands.add_parser(command, help=help_text)
        run.add_argument("name")
        run.add_argument("prompt")
        run.add_argument("--base-revision", type=int)
        run.add_argument("--operation-id")
        run.add_argument("--workflow", required=command == GDS_ADAPTER, help="Exact workflow ID from gds-catalog.")
        run.add_argument("--mode", choices=("create", "validate", "draft", "interactive"))
        run.add_argument("--source-id", help="GDD source ID from the opened project's design_inputs.")
    main = commands.add_parser("design-flow", help="Ask the project assistant to delegate a GDS task.")
    main.add_argument("name")
    main.add_argument("prompt")
    main.add_argument("--base-revision", type=int)
    main.add_argument("--operation-id")
    events = commands.add_parser("events", help="Read durable events from a project's execution cursor.")
    events.add_argument("name")
    event_mode = events.add_mutually_exclusive_group()
    event_mode.add_argument("--cursor", type=int, help="Read events after this cursor.")
    event_mode.add_argument("--snapshot", action="store_true", help="Read recent task states and the current cursor.")
    event_mode.add_argument("--before", type=int, help="Read the next page of older task states.")
    event_mode.add_argument("--operation-id", help="Read the exact receipt for a saved execution operation.")
    events.add_argument("--task-id", help="Limit event replay to the specified task.")
    for command, label in (("stop-task", "Stop the exact running execution attempt."),
                           ("cancel-unsent", "Cancel a verified unsent chat message without resending."),
                           ("recover-task", "Check an original attempt and resume only a proven unsent dispatch.")):
        control = commands.add_parser(command, help=label)
        if command == "recover-task":
            intent = control.add_mutually_exclusive_group()
            intent.add_argument("--check-only", action="store_true", help="Reconcile without dispatch, even on replay.")
            intent.add_argument("--retry-unsent", action="store_true",
                                help="Explicitly retry a verified unsent attempt. Required after a write review.")
        control.add_argument("name")
        control.add_argument("task_id")
        control.add_argument("operation_id")
        control.add_argument("--generation", type=int, help="Control only the observed run generation.")
    replacement = commands.add_parser("replace-session", help="Start a replacement for confirmed missing native history.")
    for field in ("name", "task_id", "operation_id", "session_id"):
        replacement.add_argument(field)
    replacement.add_argument("--replacement-id", help="Reuse this ID if the replacement request is interrupted.")
    replacement.add_argument("--previous-replacement-id", help="Explicitly reopen this proven unsent replacement.")
    replacement.add_argument("--generation", type=int, help="Observed generation of the prior replacement.")
    resume = commands.add_parser("resume", help="Resume the exact native session owned by the task.")
    resume.add_argument("name")
    resume.add_argument("task_id")
    resume.add_argument("prompt")
    resume.add_argument("--operation-id")
    resume.add_argument("--checkpoint-id", help="Stored GDS checkpoint ID from task events.")
    result = commands.add_parser("parent-result", help="Read verified records for a project task.")
    result.add_argument("name")
    result.add_argument("task_id")
    result.add_argument("--source-id", help="Exact source ID of a saved mechanics revision.")
    result.add_argument("--source-revision", type=int, help="Revision of the saved mechanics snapshot.")


def _gdd_checks(instance, args, scope, project, pending):
    source = next((item for item in project["design_inputs"] if item["id"] == args.source_id), None)
    revision = source["revision"] if args.source_revision is None and source else args.source_revision
    request = {**scope, "source_id": args.source_id, "source_revision": revision}
    route = CHECK_VIEW_ROUTE
    if args.command == CHECK_COMMAND:
        route = CHECK_ROUTE
        operation = args.operation_id or uuid4().hex
        base = project["revision"] if args.base_revision is None else args.base_revision
        pending.update(operation_id=operation, base_revision=base)
        request.update(operation_id=operation, base_revision=base)
    result = instance.request("POST", route, request)
    input_source = result["source"] or {"id": None, "revision": None}
    if ((result["project_id"], input_source["id"], input_source["revision"])
            != (scope["project_id"], args.source_id, revision)
            or route == CHECK_ROUTE and result["operation_id"] != request["operation_id"]):
        raise ValueError("The check receipt did not match the selected project, operation and GDD.")
    return result


def _execution_events(instance, scope, **selection):
    result = instance.request("POST", EVENTS_ROUTE, {**scope, **selection})
    if (result["workspace_id"], result["project_id"]) != (instance.workspace_id, scope["project_id"]):
        raise ValueError("The execution history did not match the workspace and selected project.")
    for field in ("task_id", "operation_id"):
        if field in selection and result["task"][field] != selection[field]:
            raise ValueError("The execution history did not match the selected task or operation.")
    return result


def _execution_base(instance, args, scope, default):
    if args.base_revision is not None:
        return args.base_revision
    if args.operation_id is not None:
        try:
            return _execution_events(instance, scope, operation_id=args.operation_id)["task"]["base_revision"]
        except ProjectError as error:
            if error.code != "unknown_execution_operation":
                raise
    return default


def run_execution_command(instance, args, pending):
    login = opencode_research_login
    observe = (args.command in handoff_cli.delivery_cli.COMMANDS
               or (args.command == "chat-history" and args.operation_id is None)
               or (args.command == "events" and args.snapshot and args.task_id is None))
    expected = login.inherited_round() if args.command == login.WORKSPACE_COMMAND else None
    instance = instance.command(observe=observe, expected=expected)
    if args.command == kb_service.COMMAND:
        return kb_service.run(instance, args)
    if args.command == "gds-catalog":
        return instance.request("GET", CATALOG_ROUTE)
    if args.command == login.WORKSPACE_COMMAND:
        return login.open_workspace_login(instance)
    if args.command in handoff_cli.COMMANDS:
        return handoff_cli.run(instance, args, pending)
    project = instance.request("POST", OPEN_ROUTE, {"name": args.name})["project"]
    if project["status"] != "ready":
        raise ProjectError("project_uninitialized", "Initialize the project before running design work.")
    scope = {"name": project["name"], "project_id": project["id"]}
    if args.command in (opencode_research_login.COMMAND, opencode_research_login.CHAT_COMMAND):
        task = _execution_events(instance, scope, task_id=args.task_id, cursor=0)["task"]
        return login.open_login(instance, task, chat=args.command == login.CHAT_COMMAND)
    if args.command == "chat-history":
        fields = {name: getattr(args, name) for name in ("thread_id", "operation_id", "before")
                  if getattr(args, name) is not None}
        result = instance.request("POST", CHAT_HISTORY_ROUTE, {**scope, **fields})
        if (result["workspace_id"], result["project_id"]) != (instance.workspace_id, scope["project_id"]):
            raise ValueError("The conversation does not match the selected workspace and project.")
        return result
    if args.command == interview_cli.COMMAND:
        return interview_cli.run(instance, args, scope, pending)
    if args.command == "option-history":
        selection = {field: getattr(args, field) for field in ("before", "operation_id")
                     if getattr(args, field) is not None}
        result = instance.request("POST", OPTION_HISTORY_ROUTE, {**scope, **selection})
        if result["project_id"] != project["id"] or args.operation_id and result["operation_id"] != args.operation_id:
            raise ValueError("The history did not match the selected project and requested operation.")
        return result
    if args.command == "option-source":
        reference = {field: getattr(args, field) for field in ("source_id", "source_revision", "source_sha256", "line")}
        if args.start is not None or args.end is not None:
            reference.update(start=args.start, end=args.end)
        original = instance.request("POST", OPTION_SOURCE_ROUTE, {**scope, **reference})
        if original["project_id"] != project["id"] or any(original[key] != value for key, value in reference.items()):
            raise ValueError("The original did not match the selected project and reference.")
        return original
    if args.command == "options":
        if all(value is None for value in (args.scope, args.action, args.operation_id, args.generation, args.suggestion_id)):
            return instance.request("POST", OPTIONS_ROUTE, scope)
        if args.scope is None or args.action not in OPTION_ACTIONS[args.scope]:
            raise ProjectError("invalid_option", "Provide an option and a supported action.")
        state = project["option_state"]
        operation = args.operation_id or uuid4().hex
        generation = args.generation
        if generation is None:
            generation = state["choices"][args.scope]["generation"]
            if args.operation_id is not None:
                try:
                    saved = instance.request("POST", OPTION_HISTORY_ROUTE, {**scope, "operation_id": operation})
                except ProjectError as error:
                    if error.code != "unknown_option_operation":
                        raise
                else:
                    if (saved["project_id"], saved["operation_id"]) != (project["id"], operation):
                        raise ValueError("The original receipt did not match the selected project and option operation.")
                    generation = saved["previous_generation"]
        pending.update(operation_id=operation, generation=generation)
        change = {**scope, "scope": args.scope, "action": args.action, "operation_id": operation, "generation": generation}
        if args.suggestion_id is not None:
            change["suggestion_id"] = args.suggestion_id
        receipt = instance.request("POST", OPTIONS_ROUTE, change)
        if (receipt["project_id"], receipt["operation_id"], receipt["scope"], receipt["previous_generation"]) != (
                project["id"], operation, args.scope, generation):
            raise ValueError("The receipt did not match the selected project and option operation.")
        return receipt
    if args.command == "parent-result":
        request = {**scope, "task_id": args.task_id}
        if args.source_id is not None or args.source_revision is not None:
            request.update(source_id=args.source_id, source_revision=args.source_revision)
        return instance.request("POST", PARENT_RESULT_ROUTE, request)
    if args.command == "events":
        if args.snapshot or args.before is not None or args.operation_id is not None:
            if args.task_id is not None:
                raise ProjectError("invalid_request", "Use a task ID with event replay.")
            selection = {field: getattr(args, field) for field in ("before", "operation_id")
                         if getattr(args, field) is not None}
        else:
            selection = {"cursor": 0 if args.cursor is None else args.cursor}
            if args.task_id is not None:
                selection["task_id"] = args.task_id
        return _execution_events(instance, scope, **selection)
    controls = {"stop-task": "stop", "recover-task": "recover", "cancel-unsent": "cancel_unsent"}
    if args.command in controls:
        match = {"task_id": args.task_id, "operation_id": args.operation_id}
        request = {**scope, **match, "action": controls[args.command]}
        if args.command == "recover-task":
            if args.check_only:
                request["action"] = "reconcile"
            elif args.retry_unsent:
                request["action"] = "retry_unsent"
        generation = args.generation
        if generation is None:
            observed = _execution_events(instance, scope, cursor=0, task_id=args.task_id)["task"]
            generation = observed.get("run", {}).get("generation", -1)
        request["generation"] = generation
        pending.update(**match, generation=generation)
        task = instance.request("POST", CONTROL_ROUTE, request)
        if ((task["workspace_id"], task["project_id"]) != (instance.workspace_id, scope["project_id"])
                or any(task[key] != value for key, value in match.items())):
            raise ValueError("The control receipt did not match the selected execution attempt.")
        return task
    if args.command == "replace-session":
        replacement = args.replacement_id if args.replacement_id is not None else uuid4().hex
        pending.update(task_id=args.task_id, operation_id=args.operation_id, replacement_id=replacement)
        selection = {}
        if args.previous_replacement_id is not None or args.generation is not None:
            selection.update(previous_replacement_id=args.previous_replacement_id, generation=args.generation)
            pending.update(selection)
        result = instance.request("POST", REPLACE_ROUTE, {**scope, **selection, "task_id": args.task_id,
                                  "operation_id": args.operation_id, "session_id": args.session_id,
                                  "replacement_id": replacement})
        original = result.get("replacement", {})
        if ((result["workspace_id"], result["project_id"], result["operation_id"])
                != (instance.workspace_id, scope["project_id"], replacement)
                or (original.get("original_task_id"), original.get("operation_id"), original.get("original_session_id"))
                != (args.task_id, args.operation_id, args.session_id)):
            raise ValueError("The replacement receipt did not match the selected original session.")
        return result
    if args.command == PORTFOLIO_COMMAND:
        return instance.request("POST", PORTFOLIO_ROUTE, {**scope, "source_id": args.source_id,
                                                           "source_revision": args.source_revision})
    if args.command in (CHECK_COMMAND, CHECK_VIEW_COMMAND) and getattr(args, "thread_id", None) is not None:
        scope["thread_id"] = args.thread_id
    if args.command in (CHECK_COMMAND, CHECK_VIEW_COMMAND):
        return _gdd_checks(instance, args, scope, project, pending)
    operation_id = args.operation_id if args.operation_id is not None else uuid4().hex
    if args.command == MECHANICS_COMMAND:
        revision = _execution_base(instance, args, scope, project["revision"])
        pending.update(operation_id=operation_id, base_revision=revision)
        fields = {"review_task_id": args.review_task_id} if args.review_task_id else {"focus": args.focus}
        if getattr(args, "thread_id", None) is not None:
            fields["thread_id"] = args.thread_id
        result = instance.request("POST", MECHANICS_ROUTE, {**scope, **fields, "operation_id": operation_id,
                                                            "base_revision": revision, "source_id": args.source_id})
        if result["project_id"] != project["id"] or result["mechanics"]["source_id"] != args.source_id:
            raise ValueError("The extraction receipt did not match the selected project and GDD.")
        return result
    if args.command == PILLAR_COMMAND:
        revision = _execution_base(instance, args, scope, project["revision"])
        pending.update(operation_id=operation_id, base_revision=revision)
        result = instance.request("POST", PILLAR_ROUTE, {**scope, "operation_id": operation_id,
                                                        "base_revision": revision, "source_id": args.source_id})
        if result["project_id"] != project["id"] or result["pillars"]["source_id"] != args.source_id:
            raise ValueError("The review receipt did not match the selected project and GDD.")
        return result
    if args.command == DECISION_COMMAND:
        fields = {field: getattr(args, field) for field in (*REQUEST_FIELDS, *OPTIONAL_FIELDS)}
        fields["operation_id"] = operation_id
        pending.update(operation_id=operation_id)
        receipt = instance.request("POST", DECISION_ROUTE, {**scope, **fields})
        if (receipt["project_id"] != project["id"]
                or any(receipt[field] != fields[field] for field in REQUEST_FIELDS)
                or fields["choice"] == "adopt" and receipt["after"].get("option_id") != fields["option_id"]):
            raise ValueError("The creator disposition receipt did not match the selected pillar finding.")
        return receipt
    if args.command == "discard-mechanic-fact":
        fields = {field: getattr(args, field) for field in ("task_id", "result_id", "fact_id", "source_id", "reason")}
        pending.update(operation_id=operation_id)
        return instance.request("POST", DISCARD_ROUTE, {**scope, **fields, "operation_id": operation_id})
    request = {**scope, "operation_id": operation_id, "prompt": args.prompt}
    if args.command == "resume":
        task = _execution_events(instance, scope, cursor=0, task_id=args.task_id)["task"]
        if task["session_id"] is None and args.checkpoint_id is None:
            raise ProjectError("session_unavailable", "The task has no confirmed native session.")
        request.update({field: task[field] for field in _TERMINAL_FIELDS})
        if args.checkpoint_id is not None:
            request["checkpoint_id"] = args.checkpoint_id
        route = RESUME_ROUTE
    elif args.command == "design-flow":
        request["base_revision"] = _execution_base(instance, args, scope, project["revision"])
        route = DESIGN_FLOW_ROUTE
    else:
        source = next((item for item in project["design_inputs"] if item["id"] == args.source_id), None)
        base = project["revision"] if source is None else source["revision"]
        request["base_revision"] = _execution_base(instance, args, scope, base)
        if args.workflow is not None:
            request["workflow_id"] = args.workflow
        if args.mode is not None:
            request["mode"] = args.mode
        if args.source_id is not None:
            request["source_id"] = args.source_id
        route = GDS_ADAPTER_ROUTE if args.command == GDS_ADAPTER else RUN_ROUTE
    pending.update(operation_id=operation_id)
    if "base_revision" in request:
        pending["base_revision"] = request["base_revision"]
    result = instance.request("POST", route, request)
    if result["project_id"] != project["id"]:
        raise ValueError("The execution receipt did not match the selected project.")
    return result
