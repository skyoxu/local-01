"""Project option choices and durable receipts (ADR-0011, ADR-0031, AD-1, AD-3)."""

from datetime import datetime, timezone
import json
import re

from . import narrative_options
from .gds_research import RESEARCH_ID
from .paths import ProjectError


OPTIONS_ROUTE = "/api/projects/options"
HISTORY_ROUTE = "/api/projects/options/history"
_HISTORY_LIMIT = 30
NARRATIVE_ID = "gds-create-narrative"
WORKFLOW_OPTIONS = {RESEARCH_ID: "research", NARRATIVE_ID: "narrative"}
CHOICES = {"research": {"start": "enabled", "skip": "skipped", "restart": "enabled"},
           "narrative": {"decline": "declined", "accept": "enabled", "reopen": "enabled"}}
_TOKEN = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _exists(connection, table):
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,),
    ).fetchone() is not None


def _decision_fields(connection):
    if any(column["name"] == "suggestion" for column in connection.execute("PRAGMA table_info(project_option_decision)")):
        return "scope, action, operation_id, previous_generation, generation, choice, revision, saved_utc, suggestion"
    return "scope, action, operation_id, previous_generation, generation, choice, revision, saved_utc"


def _with_suggestion(row):
    entry = dict(row)
    packed = entry.pop("suggestion", None)
    if packed is not None:
        entry["suggestion"] = json.loads(packed)
    return entry


def _history(connection, scope, before=None):
    if not _exists(connection, "project_option_decision"):
        return [], None
    rows = connection.execute(
        f"""SELECT rowid AS cursor, {_decision_fields(connection)} FROM project_option_decision
           WHERE workspace_id=? AND project_id=? AND (? IS NULL OR rowid < ?)
           ORDER BY rowid DESC LIMIT ?""",
        (scope[0] or "", scope[1], before, before, _HISTORY_LIMIT + 1),
    ).fetchall()
    page = [_with_suggestion(row) for row in rows[:_HISTORY_LIMIT]]
    for item in page:
        item.pop("cursor")
    next_before = rows[_HISTORY_LIMIT - 1]["cursor"] if len(rows) > _HISTORY_LIMIT else None
    return page, next_before


def _receipt(connection, scope, operation):
    if not _exists(connection, "project_option_decision"):
        return None
    existing = connection.execute(
        f"""SELECT {_decision_fields(connection)} FROM project_option_decision
           WHERE workspace_id=? AND project_id=? AND operation_id=?""",
        (scope[0] or "", scope[1], operation),
    ).fetchone()
    return _with_suggestion(existing) if existing is not None else None


def history_request(index, body):
    fields = {"name", "project_id"}
    if not (fields <= body.keys() and body.keys() - fields in (set(), {"before"}, {"operation_id"})):
        raise ProjectError("invalid_request", "Select a project history page or an exact operation.")
    if any(not isinstance(body[field], str) for field in fields):
        raise ProjectError("invalid_request", "Select an initialized project.")
    before = body.get("before")
    if "before" in body and (type(before) is not int or not 0 < before < 2**63):
        raise ProjectError("invalid_cursor", "Use the supplied earlier history cursor.")
    operation = body.get("operation_id")
    if "operation_id" in body and (not isinstance(operation, str) or not _TOKEN.fullmatch(operation)):
        raise ProjectError("invalid_operation", "Use the saved option operation ID.")
    scope = index.workspace_id, body["project_id"]
    with index.project_transaction(body["name"], scope[1]) as (connection, _):
        if operation is not None:
            saved = _receipt(connection, scope, operation)
            if saved is None:
                raise ProjectError("unknown_option_operation", "No such option receipt belongs to this project.")
            return {"project_id": scope[1], **saved}
        records, next_before = _history(connection, scope, before)
        return {"project_id": scope[1], "history": records, "next_before": next_before}


def generation(connection, scope, option):
    if not _exists(connection, "project_option_decision"):
        return 0
    row = connection.execute(
        """SELECT generation FROM project_option_decision
           WHERE workspace_id=? AND project_id=? AND scope=? ORDER BY generation DESC LIMIT 1""",
        (scope[0] or "", scope[1], option),
    ).fetchone()
    return row["generation"] if row else 0


def choices(connection, project, scope):
    saved = json.loads(project["options"])
    return {"project_id": scope[1], "revision": project["revision"],
            "choices": {option: {"choice": saved.get(option, "undecided"),
                                 "generation": generation(connection, scope, option)} for option in CHOICES}}


def current_narrative(connection, project, scope, option_state):
    narrative = option_state["choices"]["narrative"]
    if narrative["choice"] == "undecided":
        return narrative_options.suggestion(connection, scope, project, narrative["generation"])
    return None


def view(connection, project, scope):
    from .guide_inputs import choices as guide_choices
    history, next_before = _history(connection, scope)
    result = {**choices(connection, project, scope), "history": history,
              "guide_inputs": guide_choices(connection, scope, project),
              "history_next_before": next_before, "event_cursor": 0}
    if _exists(connection, "executor_event"):
        latest = connection.execute(
            "SELECT MAX(cursor) FROM executor_event WHERE workspace_id=? AND project_id=?", scope,
        ).fetchone()
        result["event_cursor"] = latest[0] or 0
    narrative = result["choices"]["narrative"]
    if narrative["choice"] == "undecided":
        candidates = narrative_options.draft_suggestions(connection, scope, project, narrative["generation"])
        result["draft_narratives"] = candidates
        result["narrative_suggestion"] = narrative_options.suggestion(
            connection, scope, project, narrative["generation"], candidates=candidates)
    research = research_task(connection, project, scope, result["choices"]["research"])
    if research:
        result["research_task"] = research
    return result


def research_task(connection, project, scope, choice):
    """AD-8. The guide and recovery must agree on the exact latest research window."""
    if not _exists(connection, "executor_gds"):
        return None
    recent = connection.execute(
        """SELECT gds.task_id, COALESCE(json_extract(gds.checkpoint, '$.confirmed_topic'),
               json_extract(gds.checkpoint, '$.topic_proposal'), gds.initial_prompt) AS topic, task.status, task.base_revision
           FROM executor_gds AS gds JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND gds.workflow_id=? ORDER BY gds.rowid DESC LIMIT 1""",
        (*scope, RESEARCH_ID),
    ).fetchone()
    if recent:
        bound = None
        if _exists(connection, "executor_choice_window"):
            bound = connection.execute(
                """SELECT project_revision, research_generation FROM executor_choice_window
                   WHERE workspace_id=? AND project_id=? AND task_id=?""",
                (*scope, recent["task_id"]),
            ).fetchone()
        observed_revision = bound["project_revision"] if bound else recent["base_revision"]
        observed_generation = bound["research_generation"] if bound else 0
        return {**dict(recent), "current": choice["choice"] != "skipped"
                and choice["generation"] == observed_generation
                and project["revision"] == observed_revision}


def request(index, body):
    keys = {"name", "project_id"}
    mutation = {"scope", "action", "operation_id", "generation"}
    fields = keys | mutation
    if (not (body.keys() == keys or fields <= body.keys() <= fields | {"suggestion_id"})
            or any(not isinstance(body[key], str) for key in keys)):
        raise ProjectError("invalid_request", "Select a project and send its option fields.")
    scope = index.workspace_id, body["project_id"]
    with index.project_transaction(body["name"], scope[1]) as (connection, project):
        if body.keys() == keys:
            return view(connection, project, scope)
        option, action, operation = (body[field] for field in ("scope", "action", "operation_id"))
        observed = body["generation"]
        if (not isinstance(option, str) or option not in CHOICES or not isinstance(action, str)
                or action not in CHOICES[option] or not isinstance(operation, str) or not _TOKEN.fullmatch(operation)
                or type(observed) is not int or not 0 <= observed < 2**63 - 1):
            raise ProjectError("invalid_option", "Select a supported action and the observed option generation.")
        suggestion_id = body.get("suggestion_id")
        if (option == "narrative" and action in ("accept", "decline")) != ("suggestion_id" in body):
            raise ProjectError("invalid_option", "Use the exact suggestion for a decision on it.")
        if "suggestion_id" in body and (not isinstance(suggestion_id, str) or not re.fullmatch(r"[a-f0-9]{64}", suggestion_id)):
            raise ProjectError("invalid_option", "Use the exact suggestion for a decision on it.")
        return decide(connection, project, scope, option, action, operation, observed, suggestion_id=suggestion_id)


def decide(connection, project, scope, option, action, operation, observed, *, suggestion_id=None):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS project_option_decision (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, scope TEXT NOT NULL, action TEXT NOT NULL,
           operation_id TEXT NOT NULL, previous_generation INTEGER NOT NULL, generation INTEGER NOT NULL,
           choice TEXT NOT NULL, revision INTEGER NOT NULL, saved_utc TEXT NOT NULL, suggestion TEXT,
           PRIMARY KEY (workspace_id, project_id, operation_id),
           UNIQUE (workspace_id, project_id, scope, generation))""",
    )
    if "suggestion" not in _decision_fields(connection):
        connection.execute("ALTER TABLE project_option_decision ADD COLUMN suggestion TEXT")
    # The no-service ProjectIndex uses no workspace ID. The project identity still includes its canonical path.
    key = (scope[0] or "", scope[1])
    receipt = _receipt(connection, key, operation)
    if receipt is not None:
        if (receipt["scope"], receipt["action"], receipt["previous_generation"],
                receipt.get("suggestion", {}).get("id")) != (option, action, observed, suggestion_id):
            raise ProjectError("operation_conflict", "This operation ID already belongs to another choice request.")
        return {"project_id": scope[1], **receipt}
    if observed != generation(connection, key, option):
        raise ProjectError("option_changed", "The project choice changed. Read the current choice before updating it.")
    suggestion = None
    if suggestion_id is not None:
        if json.loads(project["options"]).get("narrative", "undecided") == "undecided":
            suggestion = narrative_options.suggestion(connection, scope, project, observed, requested=suggestion_id)
        if suggestion is None or suggestion["id"] != suggestion_id:
            raise ProjectError("suggestion_changed", "Review the current narrative evidence before deciding.")
    choice = CHOICES[option][action]
    saved_utc = datetime.now(timezone.utc).isoformat()
    options = json.loads(project["options"])
    options[option] = choice
    connection.execute("UPDATE project SET options=? WHERE singleton=1", (json.dumps(options),))
    connection.execute(
        """INSERT INTO project_option_decision VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*key, option, action, operation, observed, observed + 1, choice, project["revision"], saved_utc,
         json.dumps(suggestion, ensure_ascii=False) if suggestion is not None else None),
    )
    return {"project_id": scope[1], "scope": option, "action": action, "operation_id": operation,
            "previous_generation": observed, "generation": observed + 1, "choice": choice,
            "revision": project["revision"], "saved_utc": saved_utc,
            **({"suggestion": suggestion} if suggestion is not None else {})}


def require_workflow(project, workflow_id):
    options = json.loads(project["options"])
    if workflow_id == RESEARCH_ID and options.get("research") == "skipped":
        raise ProjectError("research_skipped", "Restart research in the project options before running it.")
    if workflow_id == NARRATIVE_ID and options.get("narrative") == "declined":
        raise ProjectError("narrative_declined", "Reopen narrative in the project options before running it.")
