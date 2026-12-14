"""Read scoped decision history and exact question identity (E04.2, AD-1, AD-3)."""

import json
import re

from .interview_meaning import historical, same_meaning
from .paths import ProjectError


_HISTORY_LIMIT = 30
_ID = re.compile(r"[0-9a-f]{32}")


def candidate_id(question):
    return question.get("candidate_id", question["id"])


def decisions(connection, scope, candidates=()):
    rows = connection.execute(
        """SELECT question.value FROM interview, json_each(interview.data, '$.asked') AS question
           WHERE workspace_id=? AND project_id=? AND json_extract(question.value, '$.status')='answered'
           UNION ALL
           SELECT resolution.value FROM interview, json_each(interview.data, '$.resolved') AS resolution
           WHERE workspace_id=? AND project_id=?""", (*scope, *scope),
    )
    exact = {}
    by_meaning = {}
    relevant = {item["code"] for item in candidates}
    cache = {}
    stage = {item["id"]: item for item in candidates if item.get("stage_ancestry")}
    nearest = {}
    for row in rows:
        item = json.loads(row[0])
        if item.get("topic") == "stage_end":
            target = stage.get(candidate_id(item))
            if not target or not same_meaning(item, target):
                continue
            chain = target["stage_ancestry"]
            version = item["sources"][0]["source_id"]
            if version not in chain or chain.index(version) >= nearest.get(target["id"], len(chain)):
                continue
            nearest[target["id"]] = chain.index(version)
        recorded = {"decision": item["decision"], "answer": item["answer"],
                    "related_decisions": item.get("related_decisions", [])}
        exact[candidate_id(item)] = recorded
        if item.get("code") in relevant:
            snapshot = historical(item, connection, scope, cache)
            by_meaning.setdefault(snapshot.get("meaning_id"), []).append((snapshot, recorded))
    for item in candidates:
        if item["id"] not in exact:
            for snapshot, record in by_meaning.get(item.get("meaning_id"), ()):
                if same_meaning(snapshot, item):
                    exact[item["id"]] = record
                    break
    return exact


def answered(connection, scope, candidates=()):
    return set(decisions(connection, scope, candidates))


def selection(body):
    if "history_id" in body:
        value = body["history_id"]
        if not isinstance(value, str) or not _ID.fullmatch(value):
            raise ProjectError("invalid_request", "Select an interview from this project's history.")
        return value, None
    before = body.get("before")
    if before is not None and (type(before) is not int or not 0 < before < 2**63):
        raise ProjectError("invalid_cursor", "Use the earlier interview history cursor.")
    return None, before


def _record(connection, scope, identity):
    row = connection.execute(
        "SELECT data FROM interview WHERE workspace_id=? AND project_id=? AND id=?", (*scope, identity),
    ).fetchone()
    if row is None:
        raise ProjectError("unknown_interview", "No such interview belongs to this project.")
    return json.loads(row["data"])


def _late(connection, scope, identity):
    if not connection.execute("SELECT 1 FROM sqlite_schema WHERE name='interview_dispatch'").fetchone():
        return []
    rows = connection.execute(
        """SELECT result.payload FROM interview_dispatch AS dispatch
           JOIN executor_parent_result AS result USING (workspace_id, project_id, task_id)
           WHERE dispatch.workspace_id=? AND dispatch.project_id=? AND json_extract(dispatch.data, '$.interview_id')=?
           AND json_extract(result.payload, '$.current_revision')=0 ORDER BY result.sequence""",
        (*scope, identity),
    )
    results = [json.loads(row[0]) for row in rows]
    return [item for result in results for item in (*result.get("interview_projection", ()),
                                                     *result.get("interview_resolved", ()))]


def stage_history(connection, scope):
    from .interviews import _exists

    if not _exists(connection):
        return
    for row in connection.execute(
        """SELECT data FROM interview WHERE workspace_id=? AND project_id=?
           AND json_extract(data, '$.offer.task_id') IS NOT NULL AND json_extract(data, '$.source.id') IS NOT NULL""",
        scope,
    ):
        yield json.loads(row["data"])


def history(connection, scope, identity, before):
    if identity:
        record = _record(connection, scope, identity)
        return {"project_id": scope[1], "interview": record, "historical_results": _late(connection, scope, identity)}
    rows = connection.execute(
        """SELECT rowid AS cursor, data FROM interview WHERE workspace_id=? AND project_id=?
           AND json_extract(data, '$.offer') IS NULL AND (? IS NULL OR rowid<?) ORDER BY rowid DESC LIMIT ?""", (*scope, before, before, _HISTORY_LIMIT + 1),
    ).fetchall()
    page = []
    for row in rows[:_HISTORY_LIMIT]:
        record = json.loads(row["data"])
        page.append({key: record[key] for key in
                     ("id", "source", "scope", "status", "started_utc")})
    return {"project_id": scope[1], "history": page,
            "next_before": rows[_HISTORY_LIMIT - 1]["cursor"] if len(rows) > _HISTORY_LIMIT else None}
