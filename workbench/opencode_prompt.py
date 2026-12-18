"""One UTF-8 size calculation for the OpenCode text sent and signed locally (ADR-0047)."""
import json

from .mechanics import MECHANICS_ROLE, _MAX_PROMPT_BYTES
from .native import NativeOutcome
from .paths import ProjectError


def schema_suffix(schema):
    if schema is None:
        return ""
    return ("\nReturn one JSON object matching this response schema. Copy enum values exactly. "
            "Keep prose in the designated text fields.\n" + json.dumps(schema, ensure_ascii=False))


def mechanics_budget(executor, schema):
    # Codex receives a separate schema file. OpenCode receives one text field.
    suffix = schema_suffix(schema) if executor == "opencode" else ""
    return _MAX_PROMPT_BYTES - len(suffix.encode("utf-8"))


def request_text(work, selected, *, research_text=None):
    try:
        text = research_text if research_text is not None else work.model_prompt + schema_suffix(work.output_schema)
    except ProjectError as error:
        if error.code != "mechanics_input_too_large":
            raise
        raise NativeOutcome("unavailable", error.code) from error
    if selected is not None:
        text = "@" + selected.parent.name + "\n" + text
    if work.task.get("role") == MECHANICS_ROLE and len(text.encode("utf-8")) > _MAX_PROMPT_BYTES:
        raise NativeOutcome("unavailable", "mechanics_input_too_large")
    return text
