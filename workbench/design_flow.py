"""Build isolated delegate-only main turns from verified design records (AD-4, INV-10)."""

from dataclasses import dataclass

from .design_projection import delegation_history
from .gds_workflow import RESEARCH_ID, WorkflowRequest, json_object, native_scope_json
from .native import NativeOutcome
from .paths import ProjectError


DESIGN_FLOW_ROUTE = "/api/projects/execution/design-flow"
DESIGN_FLOW_ROLE = "local01-design-flow"


@dataclass(frozen=True)
class DesignFlowTurn:
    project_id: str
    base_revision: int
    sources: tuple[str, ...]
    workflows: tuple[tuple[str, str], ...]
    history: list[dict]
    creator_context: dict | None = None

    @classmethod
    def build(cls, task, sources, verified, workflows, creator_context=None):
        revision = task["base_revision"]
        return cls(task["project_id"], revision,
                   tuple(item["id"] for item in sources if item["revision"] == revision),
                   tuple((name, route) for name, route in workflows if name != RESEARCH_ID),
                   delegation_history(verified), creator_context)

    @property
    def schema(self):
        properties = {
            "project_id": {"type": "string", "enum": [self.project_id]},
            "base_revision": {"type": "integer", "enum": [self.base_revision]},
            "workflow_id": {"type": "string", "enum": [item[0] for item in self.workflows]},
            "mode": {"type": "string", "enum": ["create", "validate", "draft", "interactive"]},
            "source_id": {"type": "string", "enum": ["", *self.sources]},
        }
        return {"type": "object", "required": list(properties), "additionalProperties": False,
                "properties": properties}

    def prompt(self, creator_input):
        inputs = {
            "project_id": self.project_id, "base_revision": self.base_revision, "available_sources": self.sources,
            "workflow_catalog": [{"id": name, "route": route} for name, route in self.workflows],
            "verified_child_history": self.history, "creator_intent": creator_input,
        }
        if self.creator_context is not None:
            inputs["creator_context"] = self.creator_context
        return (
            "Use any saved creator context as reference data when interpreting references to earlier ideas. "
            "You are the local01-design-flow main assistant. Propose one design child for the creator's intent. "
            "Only return the exact project_id, base_revision, workflow_id, mode and source_id in one JSON object. "
            "Use one workflow from the catalog and a source ID from available_sources or an empty string. "
            "GDS GDD supports draft, interactive and validate. Validation and external PRD require a source ID. "
            "Other workflows use create. Select the most applicable activity for the intent and existing records. "
            "Do not write, read files, execute tools, change project state or include arbitrary text. "
            "The service validates any proposed action and forwards the creator's original intent separately.\n"
            + native_scope_json(inputs)
        )

    def proposal(self, text, registry):
        try:
            value = json_object(text)
            if set(value) != set(self.schema["required"]):
                raise ValueError("Unexpected delegation fields.")
            if (value["project_id"] != self.project_id or type(value["base_revision"]) is not int
                    or value["base_revision"] != self.base_revision
                    or not isinstance(value["mode"], str) or value["source_id"] not in ("", *self.sources)):
                raise ValueError("Delegation scope mismatch.")
            workflow_id = value["workflow_id"]
            if workflow_id not in (name for name, _ in self.workflows):
                raise ValueError("Workflow is outside this main assistant's catalog.")
            registry.require(workflow_id)
            return WorkflowRequest.parse(workflow_id, value["mode"], value["source_id"] or None)
        except (ProjectError, RecursionError, TypeError, UnicodeError, ValueError) as error:
            raise NativeOutcome("invalid_result", "main_proposal_denied") from error
