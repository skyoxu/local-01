"""Validate and fingerprint workbench execution requests (AD-3, AD-4)."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from .design_flow import DESIGN_FLOW_ROLE
from .gds_workflow import WorkflowRequest, read_checkpoint_id
from .intake import IntakeContent
from .interviews import COMMAND as INTERVIEW_ROLE
from .mechanics import MECHANICS_ROLE, parse_selection
from .paths import ProjectError
from .pillars import PILLAR_ROLE, source_id as pillar_source_id


_ROLE = "design-child"
CHAT_ROLE = "project-chat"
_TOKEN = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_ID = re.compile(r"[a-f0-9]{32}")
_OWNER = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _check_request(body: dict, required: set, optional: set = frozenset()) -> None:
    if not required <= body.keys() <= required | optional:
        raise ProjectError("invalid_request", "Send the selected project and the required execution fields.")
    if any(not isinstance(body.get(field), str) for field in ("name", "project_id")):
        raise ProjectError("invalid_request", "Select an initialized project.")
    if "task_id" in body and (not isinstance(body["task_id"], str) or not _ID.fullmatch(body["task_id"])):
        raise ProjectError("invalid_task", "Select an existing execution task.")


@dataclass(frozen=True)
class ExecutionIntent:
    operation_id: str
    prompt: str
    base_revision: int | None
    ownership: tuple[str | None, ...] | None
    workflow: WorkflowRequest | None = None
    checkpoint_id: str | None = None
    role: str = _ROLE
    mechanics_source: str | None = None
    review_task_id: str | None = None
    pillar_source: str | None = None
    interview_window: tuple[str, int] | None = None
    validation_sha256: str | None = None
    view_guard: dict | None = None
    brief_version: str | None = None
    pillar_event: str | None = None
    mechanics_event: str | None = None  # Internal publication binding only (ADR-0035).

    @classmethod
    def from_payload(cls, body: dict, *, resume: bool, main: bool = False, mechanics: bool = False,
                     pillars: bool = False, interview: bool = False) -> ExecutionIntent:
        if interview:
            _check_request(body, {"name", "project_id", "operation_id", "base_revision", "interview_id", "version"})
            window, version = body["interview_id"], body["version"]
            if not isinstance(window, str) or not _ID.fullmatch(window) or type(version) is not int or not 0 <= version < 2**63:
                raise ProjectError("interview_changed", "Use the observed interview identity and version.")
            return cls(_operation(body), "", _revision(body), None, role=INTERVIEW_ROLE,
                       interview_window=(window, version))
        if pillars:
            _check_request(body, {"name", "project_id", "operation_id", "base_revision", "source_id"})
            return cls(_operation(body), "", _revision(body), None, role=PILLAR_ROLE,
                       pillar_source=pillar_source_id(body["source_id"]))
        if mechanics:
            required = {"name", "project_id", "operation_id", "base_revision", "source_id"}
            _check_request(body, required, {"focus", "review_task_id"})
            source_id, focus = parse_selection(body["source_id"], body.get("focus", ""))
            review = body.get("review_task_id")
            if review is not None and (focus or not isinstance(review, str) or not _ID.fullmatch(review)):
                raise ProjectError("mechanics_review_mismatch", "Select an earlier extraction or a rule focus.")
            return cls(_operation(body), focus, _revision(body), None, role=MECHANICS_ROLE,
                       mechanics_source=source_id, review_task_id=review)
        fields = {"name", "project_id", "operation_id", "prompt"}
        extra = {"checkpoint_id", "view_guard"} if resume else set() if main else {
            "workflow_id", "mode", "source_id", "validation_sha256", "brief_version"}
        _check_request(body, fields | (set(_OWNER) if resume else {"base_revision"}),
                       extra)
        operation = _operation(body)
        prompt = IntakeContent.chat(body["prompt"]).text
        if len(prompt.encode("utf-8")) > 8192:
            raise ProjectError("input_too_large", "Use task input up to 8 KiB.")
        if resume:
            checkpoint_id = read_checkpoint_id(body["checkpoint_id"]) if "checkpoint_id" in body else None
            owner = tuple(body[field] for field in _OWNER)
            mandatory = owner[:-1] if checkpoint_id is not None and owner[-1] is None else owner
            if any(not isinstance(value, str) or not value or len(value) > 1024 for value in mandatory):
                raise ProjectError("session_mismatch", "Check the saved task ownership before resuming.")
            if "view_guard" in body and (not checkpoint_id or not isinstance(body["view_guard"], dict)):
                raise ProjectError("invalid_request", "Use the original checkpoint with its conversation view.")
            return cls(operation, prompt, None, owner, checkpoint_id=checkpoint_id, view_guard=body.get("view_guard"))
        revision = _revision(body)
        requested = body.keys() & {"workflow_id", "mode", "source_id"}
        workflow = WorkflowRequest.parse(body.get("workflow_id"), body.get("mode"), body.get("source_id")) \
            if requested else None
        version = body.get("brief_version")
        if "brief_version" in body and (not workflow or workflow.id != "gds-gdd" or workflow.mode == "validate"
                                        or not isinstance(version, str) or not re.fullmatch("[a-f0-9]{64}", version)):
            raise ProjectError("gdd_brief_changed", "Select a brief version only for GDD creation.")
        digest = body.get("validation_sha256")
        if "validation_sha256" in body and (not workflow or workflow.mode != "validate"
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ProjectError("gds_original_changed", "Please refresh and select the original group again.")
        return cls(operation, prompt, revision, None, workflow, role=DESIGN_FLOW_ROLE if main else _ROLE,
                   validation_sha256=digest, brief_version=version)

    @property
    def request_role(self) -> str:
        return self.ownership[_OWNER.index("role")] if self.ownership is not None else self.role

    @property
    def fingerprint(self) -> str:
        identity = (self.base_revision, self.ownership, self.prompt)
        if self.workflow is not None:
            identity += (self.workflow.id, self.workflow.mode, self.workflow.source_id)
        if self.brief_version is not None:
            identity += ("brief_version", self.brief_version)
        if self.validation_sha256 is not None:
            identity += (self.validation_sha256,)
        if self.checkpoint_id is not None:
            identity += (self.checkpoint_id,)
        if self.view_guard and "previous_question" in self.view_guard:
            identity += ("previous_question", self.view_guard["previous_question"])
        if self.view_guard and "mentions" in self.view_guard:
            identity += ("mentions", self.view_guard)
        if self.role in (DESIGN_FLOW_ROLE, CHAT_ROLE):
            identity += (self.role,)
        if self.mechanics_source is not None:
            identity += (self.role, self.mechanics_source)
        if self.mechanics_event is not None:
            identity += (self.mechanics_event,)
        if self.pillar_source is not None:
            identity += (self.role, self.pillar_source)
        if self.pillar_event is not None:
            identity += (self.pillar_event,)
        if self.review_task_id is not None:
            identity += (self.review_task_id,)
        if self.interview_window is not None:
            identity += (self.role, self.interview_window)
        payload = _json(identity).encode("utf-8")
        return sha256(payload).hexdigest()


def validate_resume(task, intent):
    from . import delivery_preflight, delivery_repair, gdd_focus

    if tuple(task[field] for field in _OWNER) != intent.ownership:
        raise ProjectError("session_mismatch", "The saved task does not match the requested session ownership.")
    if task["role"] == CHAT_ROLE:
        raise ProjectError("session_mismatch", "The saved project conversation cannot be verified.")
    if task["role"] == MECHANICS_ROLE:
        raise ProjectError("mechanics_resume_denied", "Start a separate extraction for the selected GDD.")
    if task["role"] == PILLAR_ROLE:
        raise ProjectError("pillar_resume_denied", "Start a separate review for the selected GDD.")
    if task["role"] in (delivery_preflight.ROLE, delivery_repair.ROLE):
        raise ProjectError("delivery_changed", "Start a manual preflight from the selected tree.")
    if task["role"] == INTERVIEW_ROLE:
        raise ProjectError("interview_resume_denied", "Use the dedicated interview controls for the current decision.")
    if task["role"] == gdd_focus.ROLE:
        raise ProjectError("session_mismatch", "Refresh the GDD focus from its own receipt.")


def _operation(body):
    operation = body["operation_id"]
    if not isinstance(operation, str) or not _TOKEN.fullmatch(operation):
        raise ProjectError("invalid_operation", "Use up to 128 letters, numbers, dots, hyphens or underscores.")
    return operation

def _revision(body):
    revision = body["base_revision"]
    if type(revision) is not int or not 0 <= revision < 2**63:
        raise ProjectError("invalid_revision", "Use the current project revision.")
    return revision
