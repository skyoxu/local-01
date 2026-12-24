"""Project-scoped interview controls and receipts (ADR-0011, ADR-0031, AD-1, AD-3)."""

from datetime import datetime, timezone
import json
import re
from uuid import uuid4

from .gds_sources import current_design_inputs, select_design_input
from .paths import ProjectError


COMMAND = "local01-grill"
ROUTE = "/api/projects/interview"
NEXT_ROUTE = "/api/projects/execution/interview-next"
RECOVERY_ROUTE = "/api/projects/execution/interview-recovery"
TOPICS = ("G1", "G2", "G3", "G4", "spine-pillar", "spine-coverage", "spine-conflict", "spine-fit")
ACTIONS = ("start", "pause", "resume", "end", "answer", "defer", "rebind")
OPEN = ("active", "paused")
_TRANSITIONS = {"pause": ("active", "paused"), "resume": ("paused", "active")}
_TOKEN = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _exists(connection):
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='interview'",
    ).fetchone() is not None


def lookup(connection, scope, identity):
    if not _exists(connection):
        return None
    row = connection.execute(
        "SELECT data FROM interview WHERE workspace_id=? AND project_id=? AND id=?", (*scope, identity),
    ).fetchone()
    return json.loads(row["data"]) if row else None


def latest(connection, scope):
    if not _exists(connection):
        return None
    row = connection.execute(
        "SELECT data FROM interview WHERE workspace_id=? AND project_id=? "
        "AND json_extract(data,'$.offer') IS NULL ORDER BY rowid DESC LIMIT 1", scope,
    ).fetchone()
    return json.loads(row["data"]) if row else None


def _initialize(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS interview (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, id))""",
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS interview_operation (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, id TEXT NOT NULL,
           input TEXT NOT NULL, receipt TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, id))""",
    )


def save(connection, scope, interview):
    connection.execute(
        """INSERT INTO interview VALUES (?, ?, ?, ?)
           ON CONFLICT(workspace_id, project_id, id) DO UPDATE SET data=excluded.data""",
        (*scope, interview["id"], pack(interview)),
    )


def _select_source(connection, scope, reference):
    item = next((row for row in current_design_inputs(connection, scope[1], scope[0])
                 if row["id"] == reference), None)
    if item is None:
        raise ProjectError("interview_source_changed", "Select a current GDD from this project.")
    document, *_ = select_design_input(connection, scope[1], item["revision"], item["id"], scope[0])
    return {**item, "sha256": document.sha256}


def _current(connection, scope, interview):
    try:
        if "offer" in interview:
            from .guided_grill import material
            return bool(material(connection, scope, interview))
        return _select_source(connection, scope, interview["source"]["id"]) == interview["source"]
    except ProjectError:
        return False


def view(connection, project, scope, worker_id=None):
    from .interview_recovery import task_state
    from .interview_rounds import ROUND_CAP, initial

    current = latest(connection, scope)
    if current is not None:
        current = {**initial(), **current}
        flight = current["in_flight"]
        if flight:
            current["in_flight"] = task_state(connection, scope, flight["task_id"], worker_id)
        current["remaining"] = ROUND_CAP - current["counts"][current["round"] - 1]
    return {
        "project_id": scope[1], "revision": project["revision"],
        "version": current["version"] if current else 0,
        "enabled": bool(current and current["status"] in OPEN),
        "current_source": bool(current and _current(connection, scope, current)),
        "sources": current_design_inputs(connection, scope[1], scope[0]),
        "topics": list(TOPICS),
        "interview": current,
    }


def _topic(body):
    if not isinstance(body, dict) or not {"kind"} <= body.keys() <= {"kind", "pillar", "mechanic"}:
        raise ProjectError("interview_scope", "Choose an A2Z layer or a SPINE review topic.")
    kind = body["kind"]
    if not isinstance(kind, str) or kind not in TOPICS:
        raise ProjectError("interview_scope", "Choose an A2Z layer or a SPINE review topic.")
    topic = {"kind": kind}
    for field in ("pillar", "mechanic"):
        if field in body:
            value = body[field]
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 160 or not value.isprintable():
                raise ProjectError("interview_scope", "Use an exact pillar or mechanic name.")
            topic[field] = value.strip()
    if "pillar" in topic and kind not in ("spine-pillar", "spine-fit"):
        raise ProjectError("interview_scope", "Use a pillar-specific SPINE topic to select a pillar.")
    if kind == "spine-pillar" and "pillar" not in topic:
        raise ProjectError("interview_scope", "Select a single pillar by name.")
    return topic


def _selected_topics(body):
    if "topic" in body:
        selection = [{**{key: body[key] for key in ("pillar", "mechanic") if key in body}, "kind": body["topic"]}]
    else:
        selection = body["scope"]
    if not isinstance(selection, list) or not 1 <= len(selection) <= len(TOPICS):
        raise ProjectError("interview_scope", "Select one or more interview topics.")
    topics = [_topic(item) for item in selection]
    if len({item["kind"] for item in topics}) != len(topics):
        raise ProjectError("interview_scope", "Select each interview topic once.")
    return topics


def _change(connection, project, project_path, scope, current, body):
    from .interview_evidence import collect, selected_pillars
    from .interview_memory import answered
    from .interview_rounds import initial, reply, rebind
    from .projects import DEFAULT_EXECUTOR

    action = body["action"]
    version = current["version"] if current else 0
    if body["version"] != version or body["revision"] != project["revision"]:
        raise ProjectError("interview_changed", "Read the current interview and project revision before changing it.")
    timestamp = datetime.now(timezone.utc).isoformat()
    if action == "start":
        if current and current["status"] in OPEN:
            raise ProjectError("interview_active", "End the current interview before starting another.")
        source = _select_source(connection, scope, body["source_id"])
        selection = selected_pillars(connection, scope, source, _selected_topics(body))
        return {**initial(), "id": uuid4().hex, "source": source, "scope": selection,
                "executor": json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR),
                "revision": project["revision"], "status": "active", "version": version + 1,
                "started_utc": timestamp, "updated_utc": timestamp}
    if current is None or current["id"] != body["interview_id"] or current["status"] not in OPEN:
        raise ProjectError("interview_changed", "Select this project's open interview.")
    current = {**initial(), **current}
    additions = {}
    if action == "rebind":
        source = _select_source(connection, scope, body["source_id"])
        selection = selected_pillars(connection, scope, source, [item.copy() for item in current["scope"]])
        additions = rebind(connection, scope, project_path, {**current, "scope": selection}, source, project["revision"])
        additions["scope"] = selection
        next_status = current["status"]
    elif action in ("answer", "defer"):
        if current["status"] != "active" or not _current(connection, scope, current):
            raise ProjectError("interview_changed", "Reopen the current interview before saving an answer.")
        additions = reply(connection, scope, project_path, current, body)
        next_status = additions.pop("status", "active")
    elif action == "end":
        next_status = "ended"
        if _current(connection, scope, current):
            candidates, assessment = collect(connection, scope, project_path, current)
            done = answered(connection, scope, candidates)
            additions = {"unresolved": [candidate for candidate in candidates if candidate["id"] not in done],
                         "evidence_status": assessment,
                         "missing_evidence": [kind for kind, state in assessment.items() if state != "checked"]}
    else:
        previous, next_status = _TRANSITIONS[action]
        if current["status"] != previous:
            raise ProjectError("interview_changed", "Read the current interview before changing its status.")
        if action == "resume" and not _current(connection, scope, current):
            raise ProjectError("interview_source_changed", "End this interview and choose a current GDD to continue.")
    return {**current, **additions, "status": next_status, "version": version + 1, "updated_utc": timestamp}


def _validate(body):
    common = {"name", "project_id", "action", "operation_id", "version", "revision"}
    if body.get("action") not in ACTIONS:
        raise ProjectError("invalid_request", "Choose a supported interview action.")
    start = body["action"] == "start"
    required = common | ({"source_id"} if start else {"interview_id"})
    if start:
        required.add("topic" if "topic" in body else "scope")
    if body["action"] == "rebind":
        required.add("source_id")
    if body["action"] in ("answer", "defer"):
        required.add("question_id")
    if body["action"] == "answer":
        required.add("answer")
    extras = {"pillar", "mechanic"} if start and "topic" in body else set()
    if body["action"] == "answer":
        extras.add("related")
    allowed = required | extras
    if not required <= body.keys() <= allowed:
        raise ProjectError("invalid_request", "Send the selected interview and its observed state.")
    if any(not isinstance(body[field], str) or not _TOKEN.fullmatch(body[field])
           for field in required & {"operation_id", "source_id", "interview_id", "question_id"}):
        raise ProjectError("invalid_request", "Use the saved source, interview and operation identifiers.")
    if any(type(body[field]) is not int or not 0 <= body[field] < 2**63 for field in ("version", "revision")):
        raise ProjectError("invalid_request", "Use the saved interview and project versions.")


def request(index, body, *, worker_id=None):
    from . import interview_memory

    keys = {"name", "project_id"}
    if not keys <= body.keys() or any(not isinstance(body[key], str) for key in keys):
        raise ProjectError("invalid_request", "Select an initialized project.")
    scope = (index.workspace_id or "", body["project_id"])
    with index.project_transaction(body["name"], scope[1], include_path=True) as (connection, project, project_path):
        if "stage_task" in body:
            from . import artifact_catalog, edition_scope, guided_grill

            artifact_catalog.require_visible(index, project_path)
            if "thread_id" in body:
                body = dict(body)
                with edition_scope.bind(body.pop("thread_id")):
                    return guided_grill.request(connection, project, project_path, scope, body, worker_id)
            if edition_scope.versioned(connection, scope):
                raise ProjectError("unknown_chat_thread", "Reopen the conversation that published this interview stage.")
            return guided_grill.request(connection, project, project_path, scope, body, worker_id)
        if body.keys() == keys:
            return view(connection, project, scope, worker_id)
        if body.keys() - keys == {"preview_source_id"}:
            from .gds_sources import select_design_input
            from .interview_evidence import collect, pillar_names
            from .rule_check_documents import SourceDocument

            reference = body["preview_source_id"]
            if not isinstance(reference, str) or not _TOKEN.fullmatch(reference):
                raise ProjectError("interview_source_changed", "Select a current GDD from this project.")
            source = _select_source(connection, scope, reference)
            candidates, assessment = collect(connection, scope, project_path,
                                          {"source": source, "scope": [{"kind": kind} for kind in TOPICS]}, freeze=False)
            relevant = list(dict.fromkeys(item["topic"] for item in candidates))
            primary, *_ = select_design_input(connection, scope[1], source["revision"], source["id"], scope[0])
            return {"project_id": scope[1], "source": source, "relevant_topics": relevant, "evidence_status": assessment,
                    "missing_evidence": [kind for kind, state in assessment.items() if state != "checked"],
                    "pillars": pillar_names(SourceDocument(source["id"], primary))}
        if body.keys() - keys in ({"history_id"}, {"before"}):
            identity, before = interview_memory.selection(body)
            if not _exists(connection):
                if identity:
                    raise ProjectError("unknown_interview", "No such interview belongs to this project.")
                return {"project_id": scope[1], "history": [], "next_before": None}
            return interview_memory.history(connection, scope, identity, before)
        _validate(body)
        _initialize(connection)
        operation = body["operation_id"]
        frozen = pack({key: value for key, value in body.items() if key not in keys})
        saved = connection.execute(
            "SELECT input, receipt FROM interview_operation WHERE workspace_id=? AND project_id=? AND id=?",
            (*scope, operation),
        ).fetchone()
        if saved is not None:
            if saved["input"] != frozen:
                raise ProjectError("operation_conflict", "This operation ID already belongs to another interview request.")
            return json.loads(saved["receipt"])
        current = latest(connection, scope)
        interview = _change(connection, project, project_path, scope, current, body)
        save(connection, scope, interview)
        receipt = {**view(connection, project, scope, worker_id), "operation_id": operation}
        connection.execute("INSERT INTO interview_operation VALUES (?, ?, ?, ?, ?)",
                           (*scope, operation, frozen, pack(receipt)))
        return receipt
