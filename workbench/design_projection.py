"""Validate native design records and build a finite parent payload (AD-4, INV-4)."""

from hashlib import sha256
import json

from .native import NativeOutcome


_TOPICS = {
    "core_loop": "Core loop", "resource": "Resources", "feedback": "Feedback", "progression": "Progression",
    "interface": "Interface", "narrative": "Narrative", "pillar": "Design pillar",
}
_FINDINGS = {
    "confirmed": "a supported design point", "underspecified": "an incomplete design point",
    "conflict": "a potential design conflict", "choice": "an open design choice",
}
_DECISIONS = {
    "retain": "Retain the stated design.", "clarify": "Clarify the source before adopting the result.",
    "compare": "Compare the affected choices.", "decide": "Ask the creator to choose.",
}
_FIELDS = {"topic", "finding", "decision", "source_lines"}
DESIGN_SCHEMA = {
    "type": "object", "required": ["records"], "additionalProperties": False,
    "properties": {
        "records": {
            "type": "array", "items": {
                "type": "object", "required": sorted(_FIELDS), "additionalProperties": False,
                "properties": {
                    "topic": {"type": "string", "enum": list(_TOPICS)},
                    "finding": {"type": "string", "enum": list(_FINDINGS)},
                    "decision": {"type": "string", "enum": list(_DECISIONS)},
                    "source_lines": {"type": "array", "items": {"type": "integer"}},
                },
            },
        },
    },
}
_GDS_FIELDS = {"topic", "finding", "decision", "source_refs"}
_SOURCE_FIELDS = {"source_id", "line", "quote"}
GDS_RECORDS_SCHEMA = {
    "type": "array", "items": {
        "type": "object", "required": sorted(_GDS_FIELDS), "additionalProperties": False,
        "properties": {
            **{field: DESIGN_SCHEMA["properties"]["records"]["items"]["properties"][field]
               for field in ("topic", "finding", "decision")},
            "source_refs": {"type": "array", "items": {
                "type": "object", "required": sorted(_SOURCE_FIELDS), "additionalProperties": False,
                "properties": {"source_id": {"type": "string"}, "line": {"type": "integer"},
                               "quote": {"type": "string"}},
            }},
        },
    },
}


def model_prompt(prompt: str) -> str:
    return "Return only a JSON object with a " + record_instructions(prompt)


def record_instructions(prompt: str) -> str:
    lines = "\n".join(f"{number}: {line}" for number, line in enumerate(prompt.splitlines(), 1))
    return (
        "records array containing one to eight design records. "
        "Each record has topic, finding, decision and source_lines. "
        f"Topics: {', '.join(_TOPICS)}. Findings: {', '.join(_FINDINGS)}. Decisions: {', '.join(_DECISIONS)}. "
        "Use one to three distinct line numbers from this turn's numbered task input. "
        "Use only the explicit task input and the existing history of this same task. "
        "Do not use tools or copy raw input, tool content or arbitrary prose into the result.\n\n"
        f"Task input:\n{lines}\n"
    )


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field.")
        result[key] = value
    return result


def project_result(task: dict, explicit_input: str, native_text: str) -> dict:
    try:
        records = _records(explicit_input, native_text)
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise NativeOutcome("invalid_result", "invalid_design_result") from error
    digest = sha256(explicit_input.encode("utf-8")).hexdigest()
    result_id = _result_id(task)
    projected = [
        _project_record(record, [
            {"source_id": result_id, "kind": "task_input", "line": line, "start": start, "end": end, "sha256": digest}
            for line, start, end in offsets
        ]) for record, offsets in records
    ]
    return {"result_id": result_id, "base_revision": task["base_revision"],
            "record_count": len(projected), "records": projected}


def _result_id(task):
    identity = f'{task["workspace_id"]}/{task["project_id"]}/{task["task_id"]}/{task["operation_id"]}'
    return sha256(identity.encode("utf-8")).hexdigest()


def _project_record(record, sources):
    topic, finding, decision = (record[field] for field in ("topic", "finding", "decision"))
    return {"topic": topic, "finding": finding, "decision": decision,
            "conclusion": f"{_TOPICS[topic]} has {_FINDINGS[finding]}.",
            "creator_action": _DECISIONS[decision], "sources": sources}


def _classify(record):
    for field, values in (("topic", _TOPICS), ("finding", _FINDINGS), ("decision", _DECISIONS)):
        if not isinstance(record[field], str) or record[field] not in values:
            raise ValueError("Invalid design record classification.")


def gds_evidence_sources(task, documents, intent, answer=None, *, replies=()):
    revision = task["base_revision"]
    project = task["project_id"]
    selected = task["gds"]["source_id"]
    sources = []
    for item in documents:
        identity = sha256(f"{project}/{revision}/{selected}/{item.name}/{item.sha256}".encode("utf-8")).hexdigest()
        sources.append({"source_id": identity, "kind": "design_file", "name": item.name,
                        "sha256": item.sha256, "text": item.text})
    for kind, text in (("creator_input", intent), ("creator_answer", answer)):
        if text is not None:
            digest = sha256(text.encode("utf-8")).hexdigest()
            identity = sha256(f'{project}/{revision}/{task["task_id"]}/{kind}/{digest}'.encode("utf-8")).hexdigest()
            sources.append({"source_id": identity, "kind": kind, "name": None, "sha256": digest, "text": text})
    for reply in replies:
        digest = sha256(reply["text"].encode("utf-8")).hexdigest()
        identity = sha256(f'{project}/{revision}/{task["task_id"]}/gdd-reply/{reply["checkpoint_id"]}/{digest}'
                          .encode("utf-8")).hexdigest()
        sources.append({"source_id": identity, "kind": "creator_answer", "name": None,
                        "step": reply["step"], "sha256": digest, "text": reply["text"]})
    return sources


def gds_source_lines(sources):
    documents = {}
    for source in sources:
        offset = 0
        lines = []
        for line in source["text"].splitlines(keepends=True):
            body = line.splitlines()
            lines.append((offset, body[0] if body else ""))
            offset += len(line)
        documents[source["source_id"]] = (source, lines)
    return documents


def gds_evidence_result(task, sources, records):
    if not isinstance(records, list) or len(records) > 8:
        raise ValueError("Invalid GDS design record count.")
    documents = gds_source_lines(sources)
    projected = []
    seen = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != _GDS_FIELDS:
            raise ValueError("Invalid GDS design record fields.")
        _classify(record)
        refs = record["source_refs"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 3:
            raise ValueError("Invalid GDS design record references.")
        verified = [gds_reference(documents, ref) for ref in refs]
        locations = {(ref["source_id"], ref["start"], ref["end"]) for ref in verified}
        key = (record["topic"], record["finding"], record["decision"], tuple(sorted(locations)))
        if len(locations) != len(verified) or key in seen:
            raise ValueError("Repeated GDS source or record.")
        seen.add(key)
        projected.append(_project_record(record, verified))
    return {"result_id": _result_id(task), "base_revision": task["base_revision"],
            "source_contract": 1, "record_count": len(projected), "records": projected}


def gds_reference(documents, ref):
    if not isinstance(ref, dict) or set(ref) != _SOURCE_FIELDS:
        raise ValueError("Invalid GDS source reference fields.")
    source, lines = documents[ref["source_id"]]
    number, quote = ref["line"], ref["quote"]
    if (type(number) is not int or not 1 <= number <= len(lines)
            or not isinstance(quote, str) or not quote.strip() or len(quote) > 280):
        raise ValueError("Invalid GDS source line or quotation.")
    offset, line = lines[number - 1]
    start = line.find(quote)
    if start < 0 or line.find(quote, start + 1) >= 0:
        raise ValueError("The GDS source must contain an exact, unambiguous quotation.")
    location = {"source_id": ref["source_id"], "kind": source["kind"], "name": source["name"],
            "line": number, "start": offset + start, "end": offset + start + len(quote),
            "sha256": source["sha256"], "excerpt": quote}
    if "step" in source:
        location["step"] = source["step"]
    return location


def delegation_history(verified) -> list[dict]:
    """Allow only deterministic classifications and reference identities in a main turn."""
    return [{
        "task_id": task_id,
        "result_id": projection["result_id"],
        "base_revision": projection["base_revision"],
        "records": [{
            "topic": record["topic"], "finding": record["finding"], "decision": record["decision"],
            "sources": [{field: source[field] for field in ("source_id", "line", "start", "end", "sha256")}
                        for source in record["sources"]],
        } for record in projection["records"]],
        "candidate_ids": [candidate["id"] for candidate in projection.get("candidate_refs", ())],
    } for task_id, projection in verified]


def _records(source, native_text):
    if not isinstance(native_text, str) or len(native_text.encode("utf-8")) > 32 * 1024:
        raise ValueError("Invalid native structured result size.")
    raw = json.loads(native_text, object_pairs_hook=_object)
    if not isinstance(raw, dict) or set(raw) != {"records"}:
        raise ValueError("Invalid design result envelope.")
    records = raw["records"]
    if not isinstance(records, list) or not 1 <= len(records) <= 8:
        raise ValueError("Invalid design record count.")
    positions = {}
    start = 0
    for number, line in enumerate(source.splitlines(keepends=True), 1):
        content = line.splitlines()
        if content and content[0].strip():
            positions[number] = (number, start, start + len(content[0]))
        start += len(line)
    verified = []
    existing = set()
    for record in records:
        if not isinstance(record, dict) or set(record) != _FIELDS:
            raise ValueError("Invalid design record fields.")
        _classify(record)
        lines = record["source_lines"]
        if (not isinstance(lines, list) or not 1 <= len(lines) <= 3
                or any(type(line) is not int or line not in positions for line in lines)
                or len(set(lines)) != len(lines)):
            raise ValueError("Invalid design source line.")
        key = (record["topic"], record["finding"], record["decision"], tuple(sorted(lines)))
        if key in existing:
            raise ValueError("Duplicate design record.")
        existing.add(key)
        verified.append((record, [positions[line] for line in sorted(lines)]))
    return verified
