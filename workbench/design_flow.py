"""Build isolated delegate-only main turns from verified design records (AD-4, INV-10)."""

from dataclasses import dataclass

from . import brief_progress
from .design_projection import delegation_history
from .gds_workflow import PRD_ID, RESEARCH_ID, WorkflowRequest, json_object, native_scope_json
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
    def build(cls, task, sources, verified, workflows, creator_context=None, *, db=None, scope=None):
        if (creator_context or {}).get("guide", {}).get("verify_public"):
            from . import execution_runs
            from .material_intent import PublicCheck
            return PublicCheck.build(task, execution_runs.read(db, scope, task)["prompt"], creator_context)
        revision = task["base_revision"]
        target = (creator_context or {}).get("guide", {}).get("target")
        if target:
            workflows = [(name, route) for name, route in workflows if name == target]
        guide = (creator_context or {}).get("guide", {})
        if guide.get("gdd_brief"):
            sources = []
        if guide.get("draft"):
            sources = [{"id": guide["draft"]["source_id"], "revision": revision}]
            verified = []
        return cls(task["project_id"], revision,
                   tuple(item["id"] for item in sources if item["revision"] == revision and not item.get("edit_blocked")),
                   tuple((name, route) for name, route in workflows if name not in (PRD_ID, RESEARCH_ID)),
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
            "GDS GDD supports draft, interactive and validate. Validation requires a source ID. "
            "For a selected draft use its exact source_id, create mode and guide target. "
            "When gdd_brief is selected use gds-gdd, draft and empty source_id. The service supplies the brief. "
            "For brief coaching choose gds-create-game-brief, create, and empty source_id. "
            "For structured brainstorming use gds-brainstorm-game. Follow the requested guide target if present. "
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
            if workflow_id == PRD_ID or workflow_id not in (name for name, _ in self.workflows):
                raise ValueError("Workflow is outside this main assistant's catalog.")
            registry.require(workflow_id)
            request = WorkflowRequest.parse(workflow_id, value["mode"], value["source_id"] or None)
            guide = (self.creator_context or {}).get("guide", {})
            if guide.get("draft") and request.source_id != guide["draft"]["source_id"]:
                raise ValueError("The selected draft is required.")
            if guide and not guide.get("draft") and workflow_id in ("gds-ux", "gds-create-narrative"):
                raise ValueError("Select a design branch and draft first.")
            if workflow_id == "gds-ux" and guide.get("draft"):
                return WorkflowRequest(workflow_id, "guided-ux", request.source_id)
            if workflow_id == brief_progress.ID and (self.creator_context or {}).get("guide"):
                if request.source_id or request.mode != "create":
                    raise ValueError("A guided brief uses only the creator-selected reference.")
                return WorkflowRequest(workflow_id, "guided", None)
            return request
        except (ProjectError, RecursionError, TypeError, UnicodeError, ValueError) as error:
            raise NativeOutcome("invalid_result", "main_proposal_denied") from error
