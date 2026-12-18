"""Native stage response contracts including optional public search guidance (ADR-0031, ADR-0050)."""

from . import answer_options, brief_progress, question_groups, research_discovery, research_focus, ux_progress
from . import gds_stage_sequence as staged
from .design_projection import GDS_RECORDS_SCHEMA
from .gds_research import RESEARCH_ID
from .gds_validation import VALIDATION_SCHEMA


def schema(run, creator_input):
    steps = list(run.steps)
    completion_step = run.completion_step(creator_input)
    if completion_step is not None and completion_step not in steps:
        steps.append(completion_step)
    properties = {
        "state": {"type": "string", "enum": ["completed", "awaiting_answer", "blocked"]},
        "step": {"type": "string", "enum": steps},
        "question": {"type": "string"},
        "choices": {"type": "array", "items": {"type": "string"}},
        "artifacts": {"type": "array", "items": {
            "type": "object", "required": ["name", "markdown"], "additionalProperties": False,
            "properties": {"name": {"type": "string", "enum": list(run.filenames)},
                           "markdown": {"type": "string"}},
        }},
        "records": GDS_RECORDS_SCHEMA,
    }
    if run.can_ask:
        properties["answer_options"] = answer_options.schema(question_groups.GROUPS.get(run.mode, steps))
    if run.mode == "guided":
        brief_progress.schema(run.saved_checkpoint, creator_input, properties)
    if run.workflow.id == RESEARCH_ID:
        properties["citations"] = {"type": "array", "items": {"type": "string"}}
        research_focus.add_field(properties, run.steps[0])
        if run.steps[0] == research_discovery.SCOPE:
            properties["proposed_topic"] = {"type": "string"}
    if run.mode == "validate":
        properties["validation"] = VALIDATION_SCHEMA
    if staged.native_steps(run.workflow.id):
        properties["stage_output"] = {"type": "string"}
    if completion_step is None and (staged.native_steps(run.workflow.id) or run.mode == ux_progress.MODE):
        properties["state"]["enum"].remove("completed")
    return {"type": "object", "required": list(properties), "properties": properties,
            "additionalProperties": False}
