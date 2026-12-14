"""Explicit creator interview commands (E04.2, AD-2, AD-3)."""

from uuid import uuid4

from .interviews import ACTIONS, COMMAND, NEXT_ROUTE, RECOVERY_ROUTE, ROUTE, TOPICS
from .paths import ProjectError


def add_command(commands):
    parser = commands.add_parser(COMMAND, help="Open or control a focused design interview.")
    parser.add_argument("name")
    parser.add_argument("action", nargs="?", default="view", choices=("view", "preview", "next", "history", "original", "recover-dispatch", "close-attempt", *ACTIONS))
    parser.add_argument("--topic", action="append", choices=TOPICS, help="Repeat to select multiple topics.")
    parser.add_argument("--source-id")
    parser.add_argument("--pillar")
    parser.add_argument("--mechanic")
    parser.add_argument("--interview-id")
    parser.add_argument("--question-id")
    parser.add_argument("--task-id")
    parser.add_argument("--generation", type=int, help="Observed generation of the original interview attempt.")
    parser.add_argument("--reason")
    parser.add_argument("--answer")
    parser.add_argument("--related-choice", nargs=2, action="append", metavar=("DECISION_ID", "OPTION"),
                        help="Explicitly confirm option 1 or 2 for a visible dependent design decision.")
    parser.add_argument("--history-id")
    parser.add_argument("--before", type=int)
    parser.add_argument("--citation", type=int, default=1)
    parser.add_argument("--version", type=int, help="Observed interview version for repeatable operations.")
    parser.add_argument("--revision", type=int, help="Observed project revision for repeatable operations.")
    parser.add_argument("--operation-id")


def _history(instance, args, scope):
    body = {**scope, "history_id": args.history_id} if args.history_id else {**scope, "before": args.before}
    result = instance.request("POST", ROUTE, body)
    if result["project_id"] != scope["project_id"]:
        raise ValueError("The history belongs to another project.")
    return result


def _original(instance, args, scope):
    from .rule_checks import CHECK_ORIGINAL_ROUTE

    result = _history(instance, args, scope) if args.history_id else instance.request("POST", ROUTE, scope)
    record = result.get("interview") or {}
    questions = [*record.get("asked", []), *record.get("resolved", []),
                 *result.get("historical_results", []), *record.get("unresolved", [])]
    question = next((item for item in questions if item["id"] == args.question_id), None)
    if question is None or not 1 <= args.citation <= len(question["sources"]):
        raise ProjectError("interview_changed", "Select a saved question and its citation number.")
    reference = question["sources"][args.citation - 1]
    fields = ("source_id", "source_revision", "document_id", "sha256", "line", "start", "end", "excerpt")
    return instance.request("POST", CHECK_ORIGINAL_ROUTE, {**scope, **{key: reference[key] for key in fields}})


def _state(instance, args, scope):
    recovery = args.action in ("recover-dispatch", "close-attempt")
    task = None if recovery else args.task_id
    if args.interview_id:
        history = instance.request("POST", ROUTE, {**scope, "history_id": args.interview_id})
        record = history["interview"]
        if record["id"] != args.interview_id or history["project_id"] != scope["project_id"]:
            raise ProjectError("interview_changed", "The original interview does not match this project.")
        if "offer" in record:
            original = record["offer"]["task_id"]
            if task and task != original:
                raise ProjectError("interview_changed", "Select the matching stage task and interview.")
            task = original
    if not task:
        return instance.request("POST", ROUTE, scope)
    stage = instance.request("POST", ROUTE, {**scope, "stage_task": task})
    if (stage["project_id"] != scope["project_id"] or stage["offer"]["task_id"] != task
            or args.interview_id and args.interview_id != stage["id"]):
        raise ProjectError("interview_changed", "Select the original stage interview.")
    return {"project_id": scope["project_id"], "revision": stage["project_revision"], "version": stage["version"],
            "interview": stage, "current_source": not stage.get("stale_reason"), "stage_task": task}


def run(instance, args, scope, pending):
    if args.action == "preview":
        if not args.source_id:
            raise ProjectError("interview_source_changed", "Choose a current --source-id to preview.")
        return instance.request("POST", ROUTE, {**scope, "preview_source_id": args.source_id})
    if args.action == "history":
        return _history(instance, args, scope)
    if args.action == "original":
        return _original(instance, args, scope)
    if args.action == "view":
        return _state(instance, args, scope)
    if (args.operation_id or args.related_choice) and (args.version is None or args.revision is None):
        raise ProjectError("invalid_request", "For a repeatable operation provide its original --version and --revision.")
    state = _state(instance, args, scope)
    action = args.action
    body = {
        **scope, "action": action, "operation_id": args.operation_id or uuid4().hex,
        "revision": args.revision if args.revision is not None else state["revision"],
        "version": args.version if args.version is not None else state["version"],
    }
    if "stage_task" in state and action not in ("recover-dispatch", "close-attempt", "next"):
        if action not in ("pause", "resume", "end", "answer") or args.related_choice:
            raise ProjectError("invalid_request", "Use a stage interview action on the exact question.")
        body["stage_task"] = state["stage_task"]
    if action == "start":
        if args.topic is None or args.source_id is None:
            raise ProjectError("interview_scope", "Select --topic and --source-id from the project interview view.")
        if args.pillar and not {"spine-pillar", "spine-fit"}.intersection(args.topic):
            raise ProjectError("interview_scope", "Use a pillar-specific SPINE topic to select a pillar.")
        selection = []
        for kind in args.topic:
            selected = {"kind": kind}
            if args.pillar is not None and kind in ("spine-pillar", "spine-fit"):
                selected["pillar"] = args.pillar
            if args.mechanic is not None:
                selected["mechanic"] = args.mechanic
            selection.append(selected)
        body.update(scope=selection, source_id=args.source_id)
    else:
        body["interview_id"] = args.interview_id or (state["interview"] or {}).get("id")
        if body["interview_id"] is None or args.operation_id and not args.interview_id:
            raise ProjectError("interview_changed", "Use the original --interview-id from the project interview view.")
    if action == "rebind":
        if not args.source_id:
            raise ProjectError("interview_source_changed", "Choose the current --source-id to bind.")
        body["source_id"] = args.source_id
    if action in ("answer", "defer"):
        if not args.question_id:
            raise ProjectError("interview_changed", "Use the observed --question-id.")
        body["question_id"] = args.question_id
        if action == "answer":
            body["answer"] = args.answer
            if args.related_choice:
                from .interview_decisions import selection

                candidates = {item["id"]: item for item in state["interview"]["unresolved"]}
                body["related"] = []
                for key, number in args.related_choice:
                    if key not in candidates or number not in ("1", "2"):
                        raise ProjectError("interview_changed", "Select a displayed dependent decision and option 1 or 2.")
                    candidate = candidates[key]
                    body["related"].append(selection(candidate, candidate["choices"][int(number) - 1]))
    pending.update(operation_id=body["operation_id"], base_revision=body["revision"])
    route = ROUTE
    if action in ("recover-dispatch", "close-attempt"):
        route = RECOVERY_ROUTE
        task = (state["interview"] or {}).get("in_flight") or {}
        body["task_id"] = args.task_id or task.get("task_id")
        generation = args.generation if args.generation is not None else task.get("generation") if not args.operation_id else None
        if generation is not None:
            body["generation"] = generation
        body["action"] = "retry_dispatch" if action == "recover-dispatch" else "close_attempt"
        body["base_revision"] = body.pop("revision")
        if action == "close-attempt":
            body["reason"] = args.reason
        pending.update(task_id=body["task_id"], interview_id=body["interview_id"], version=body["version"])
        if generation is not None:
            pending["generation"] = generation
    elif action == "next":
        route = NEXT_ROUTE
        body["base_revision"] = body.pop("revision")
        body.pop("action")
    result = instance.request("POST", route, body)
    if (result["project_id"], result["operation_id"]) != (scope["project_id"], body["operation_id"]):
        raise ValueError("The receipt did not match the requested project interview operation.")
    return result
