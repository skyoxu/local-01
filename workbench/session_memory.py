"""Project-owned evidence allowed into a replacement native conversation (AD-3, AD-4)."""

import json

from . import interview_memory, interviews, project_options
from .gds_sources import current_design_inputs, select_design_input


def _text(value, bound=1200):
    return value[:bound] if isinstance(value, str) else ""


def _sources(connection, scope, session, *, include_text=True, allowed_sources=None):
    available = current_design_inputs(connection, scope[1], scope[0])
    if allowed_sources is not None:
        available = [item for item in available if item["id"] in allowed_sources]
    accepted = [item for item in available if item["kind"] != "generated"]
    selected = (accepted or available)[-2:]
    if session and session.get("source", {}).get("id") and interviews._current(connection, scope, session):
        interview_source = next((item for item in available if item["id"] == session["source"]["id"]), None)
        if interview_source is not None and interview_source not in selected:
            selected = [*selected[-1:], interview_source]
    result = []
    for item in selected:
        primary, *_ = select_design_input(connection, scope[1], item["revision"], item["id"], scope[0])
        source = {"source_id": item["id"], "revision": item["revision"], "name": primary.name,
                  "sha256": primary.sha256}
        if include_text:
            source.update(text=primary.text[:12_000], truncated=len(primary.text) > 12_000)
        result.append(source)
    return result


def _pillars(connection, scope, source_ids):
    records = {}
    for row in connection.execute(
        """SELECT receipt FROM pillar_disposition WHERE workspace_id=? AND project_id=?
           AND json_extract(receipt, '$.source_id') IN (SELECT value FROM json_each(?))
           ORDER BY sequence DESC LIMIT 32""",
        (*scope, json.dumps(source_ids)),
    ):
        receipt = json.loads(row["receipt"])
        identity = receipt["source_id"], receipt["finding_id"]
        if identity not in records:
            records[identity] = {"source_id": identity[0], "finding_id": identity[1], "choice": receipt["choice"],
                                 "reason": _text(receipt["reason"]),
                                 "wording": _text(receipt["after"].get("wording")),
                                 "tension_scope": _text(receipt["after"].get("tension_scope"))}
    return list(records.values())[:12]


def _interview(connection, scope, sources, session, *, exact_source=False):
    source = session.get("source", {}) if session else {}
    identity = (source.get("id"), source.get("revision"), source.get("sha256"))
    if not any(identity == (item["source_id"], item["revision"], item["sha256"]) for item in sources):
        return {"answers": [], "unresolved": []}
    matching = connection.execute(
        """SELECT data FROM interview WHERE workspace_id=? AND project_id=?
           AND json_extract(data, '$.source.id')=? AND json_extract(data, '$.source.revision')=?
           AND json_extract(data, '$.source.sha256')=? ORDER BY rowid DESC LIMIT 12""",
        (*scope, *identity),
    )
    relevant = {}
    source_answers = {}
    for row in reversed(matching.fetchall()):
        saved = json.loads(row["data"])
        for item in (*saved.get("asked", ()), *saved.get("unresolved", ()), *saved.get("resolved", ())):
            status = item.get("status")
            if status == "historical":
                continue
            candidate = interview_memory.candidate_id(item)
            relevant[candidate] = item
            if exact_source and status in ("answered", "resolved_from_answer"):
                source_answers[candidate] = item
    answered = source_answers if exact_source else interview_memory.decisions(connection, scope)
    decisions = [{"candidate_id": identity, "decision": _text(answered[identity]["decision"]),
                  "answer": _text(answered[identity]["answer"])}
                 for identity in relevant if identity in answered]
    pending = {interview_memory.candidate_id(item): item for item in session.get("unresolved", ())}
    if session["status"] in interviews.OPEN:
        for item in session.get("asked", ()):
            if item["status"] in ("awaiting_answer", "deferred"):
                pending[interview_memory.candidate_id(item)] = item
    unresolved = [{"candidate_id": identity, "question": _text(entry.get("question") or entry.get("decision")),
                   "decision": _text(entry.get("decision")), "topic": _text(entry.get("topic"))}
                  for identity, entry in pending.items() if identity not in answered]
    result = {"source_id": source["id"], "interview_id": session["id"],
              "answers": decisions[-18:], "unresolved": unresolved[:18]}
    if exact_source:
        result["progress"] = {field: session[field] for field in ("status", "round", "counts") if field in session}
    return result


def collect(connection, project, scope, checkpoint, *, include_source_text=True, exact_interview_source=False,
            allowed_sources=None):
    session = interviews.latest(connection, scope)
    sources = _sources(connection, scope, session, include_text=include_source_text, allowed_sources=allowed_sources)
    ids = [item["source_id"] for item in sources]
    choices = project_options.choices(connection, project, scope)["choices"]
    return {"project_id": scope[1], "revision": project["revision"], "design_sources": sources,
            "pillar_decisions": _pillars(connection, scope, ids),
            "interview": _interview(connection, scope, sources, session, exact_source=exact_interview_source),
            "project_options": {name: entry["choice"] for name, entry in choices.items()},
            "last_checkpoint": checkpoint}
