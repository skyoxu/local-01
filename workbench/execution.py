"""Durable project-scoped executor intent and events (ADR-0011, AD-1, AD-3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from . import design_portfolio, execution_answers, execution_choice, execution_history, execution_results, execution_runs
from . import gds_execution_state as gds_state
from .opencode_research_login import CHAT_ROUTE as OPENCODE_CHAT_LOGIN_ROUTE, ROUTE as OPENCODE_RESEARCH_LOGIN_ROUTE
from . import mechanics_state, pillars_state, project_chat, project_chat_branch, project_chat_context, project_options, rule_checks, session_replacement
from .design_flow import DESIGN_FLOW_ROLE, DESIGN_FLOW_ROUTE, DesignFlowTurn
from .execution_intent import INTERVIEW_ROLE, ExecutionIntent, _OWNER, _ROLE, _check_request, _json, _operation
from . import interview_recovery, interview_rounds, interviews
from .execution_schema import initialize as _initialize
from .gds_sources import current_design_inputs, list_design_inputs
from .gds_workflow import GDS_ADAPTER_ROUTE
from .mechanics import MECHANICS_ROLE, MECHANICS_ROUTE
from .narrative_options import FIT_FIELD
from .paths import ProjectError
from . import pillars_decisions
from .pillars import PILLAR_ROLE, PILLAR_ROUTE, source_id as pillar_source_id
from .projects import DEFAULT_EXECUTOR, EXECUTORS, ProjectIndex


RUN_ROUTE = "/api/projects/execution/run"
EVENTS_ROUTE = "/api/projects/execution/events"
RESUME_ROUTE = "/api/projects/execution/resume"
PARENT_RESULT_ROUTE = "/api/projects/execution/parent-result"
EXECUTION_ROUTES = {RUN_ROUTE, EVENTS_ROUTE, RESUME_ROUTE, PARENT_RESULT_ROUTE, DESIGN_FLOW_ROUTE, GDS_ADAPTER_ROUTE,
                    MECHANICS_ROUTE, mechanics_state.DISCARD_ROUTE, PILLAR_ROUTE, pillars_decisions.DECISION_ROUTE,
                    design_portfolio.PORTFOLIO_ROUTE, rule_checks.CHECK_ROUTE, rule_checks.CHECK_VIEW_ROUTE,
                    rule_checks.CHECK_ORIGINAL_ROUTE, interviews.NEXT_ROUTE, interviews.RECOVERY_ROUTE,
                    execution_runs.CONTROL_ROUTE, session_replacement.REPLACE_ROUTE, execution_answers.ROUTE,
                    project_chat.SEND_ROUTE, project_chat.HISTORY_ROUTE, project_chat_branch.ROUTE, OPENCODE_CHAT_LOGIN_ROUTE, OPENCODE_RESEARCH_LOGIN_ROUTE}
_ACTIVE = set(execution_runs.ACTIVE)
_CARDS = ("workspace_id", "project_id", "task_id", "role", "base_revision", "executor", "directory",
          "session_id", "status", "diagnostic", "operation_id", "updated_utc")


@dataclass(frozen=True)
class ExecutionStore:
    index: ProjectIndex
    name: str
    project_id: str
    workspace_id: str
    private_root: Path
    worker_id: str

    def register(self, intent: ExecutionIntent) -> tuple[dict, bool]:
        with self.index.project_transaction(self.name, self.project_id, include_path=True) as (connection, project, path):
            _initialize(connection)
            preparing = intent.interview_window is not None
            if preparing:
                earlier = interview_rounds.existing(connection, self.scope, intent)
                if earlier is not None:
                    return earlier, False
            duplicate = connection.execute(
                """SELECT attempt.task_id, attempt.fingerprint, task.role FROM executor_attempt AS attempt
                   JOIN executor_task AS task USING (workspace_id, project_id, task_id)
                   WHERE attempt.workspace_id=? AND attempt.project_id=? AND attempt.operation_id=?""",
                (*self.scope, intent.operation_id),
            ).fetchone()
            if duplicate is not None:
                if intent.request_role != duplicate["role"] or intent.fingerprint != duplicate["fingerprint"]:
                    raise ProjectError("operation_conflict", "This operation ID already belongs to another request.")
                return execution_history.operation_receipt(
                    self, connection, intent.operation_id, duplicate["task_id"],
                ), False
            if intent.ownership is None:
                executor = json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR)
                if executor not in EXECUTORS:
                    raise ProjectError("invalid_executor", "Set the project's executor to OpenCode or Codex.")
                historical = intent.workflow is not None and intent.workflow.source_id is not None
                if not (intent.base_revision == project["revision"]
                        or historical and 0 <= intent.base_revision < project["revision"]):
                    raise ProjectError("invalid_revision", "Reopen the project and use its current revision.")
                if intent.workflow is not None:
                    project_options.require_workflow(project, intent.workflow.id)
                    if (intent.workflow.id in project_options.WORKFLOW_OPTIONS and intent.workflow.source_id
                            and not any(item["id"] == intent.workflow.source_id for item in
                                        current_design_inputs(connection, self.project_id, self.workspace_id))):
                        raise ProjectError("gds_source_mismatch", "Select the current GDD for this optional workflow.")
                if preparing:
                    batch, receipt = interview_rounds.prepare(connection, self.scope, path, project, intent)
                    if receipt is not None:
                        return receipt, False
                    saved_executor = batch[0].get("executor", executor)
                    if saved_executor not in EXECUTORS:
                        raise ProjectError("invalid_executor", "The original interview executor is unavailable.")
                    executor = saved_executor
                task_id = self._insert_task(connection, intent, executor, project)
            else:
                task_id = intent.ownership[_OWNER.index("task_id")]
                task = self._task(connection, task_id)
                if tuple(task[field] for field in _OWNER) != intent.ownership:
                    raise ProjectError("session_mismatch", "The saved task does not match the requested session ownership.")
                if task["role"] == project_chat.ROLE:
                    raise ProjectError("session_mismatch", "The saved project conversation cannot be verified.")
                if task["role"] == MECHANICS_ROLE:
                    raise ProjectError("mechanics_resume_denied", "Start a separate extraction for the selected GDD.")
                if task["role"] == PILLAR_ROLE:
                    raise ProjectError("pillar_resume_denied", "Start a separate review for the selected GDD.")
                if task["role"] == INTERVIEW_ROLE:
                    raise ProjectError("interview_resume_denied", "Use the dedicated interview controls for the current decision.")
                task = self._reconcile(connection, task)
                session_replacement.require_initial_receipt(connection, self.scope, task)
                workflow = gds_state.read(connection, self.scope, task_id)
                if workflow is not None:
                    execution_choice.require_current(connection, self.scope, project, task, workflow["workflow_id"])
                if task["status"] in _ACTIVE | {"paused"}:
                    raise ProjectError("task_pending", "Check the prior outcome before sending another request.")
                if task["status"] == "missing_session" and session_replacement.has_gap(connection, self.scope, task):
                    raise ProjectError("session_unavailable", "The saved native session cannot be opened.")
                gds_state.resume(connection, self.scope, task, intent)
                self._update(connection, task_id, status="queued", diagnostic=None,
                             operation_id=intent.operation_id, worker_id=self.worker_id)
            self._insert_attempt(connection, task_id, intent)
            card = self._record(connection, task_id)
            if preparing:
                card = interview_rounds.bind(connection, self.scope, card, intent, batch)
            return card, True

    def _insert_attempt(self, connection, task_id, intent):
        connection.execute(
            """INSERT INTO executor_attempt (workspace_id, project_id, operation_id, task_id, fingerprint)
               VALUES (?, ?, ?, ?, ?)""",
            (*self.scope, intent.operation_id, task_id, intent.fingerprint),
        )
        execution_runs.register(connection, self.scope, task_id, intent)

    def _insert_task(self, connection, intent, executor, project, *, reserved_id=None):
        task_id = reserved_id or uuid4().hex
        directory = self.private_root / "tasks" / task_id
        connection.execute(
            """INSERT INTO executor_task
               (workspace_id, project_id, task_id, role, base_revision, executor, directory,
                status, operation_id, updated_utc, worker_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)""",
            (*self.scope, task_id, intent.role, intent.base_revision, executor, str(directory),
             intent.operation_id, _now(), self.worker_id),
        )
        option_workflow = intent.workflow and intent.workflow.id in project_options.WORKFLOW_OPTIONS
        if option_workflow or intent.role in (DESIGN_FLOW_ROLE, PILLAR_ROLE):
            execution_choice.bind(connection, self.scope, task_id, project)
        if intent.workflow is not None:
            gds_state.register(connection, self.scope, task_id, intent)
        if intent.mechanics_source is not None:
            mechanics_state.register(connection, self.scope, task_id, intent)
        if intent.pillar_source is not None:
            pillars_state.register(connection, self.scope, task_id, intent)
        return task_id

    @property
    def scope(self) -> tuple[str, str]:
        return self.workspace_id, self.project_id

    def read(self, body):
        return execution_history.events(self, body)

    def parent_history(self, body):
        return execution_history.parent(self, body)

    def complete(self, task: dict, projection: dict, materials=(), *, recovered=False) -> dict:
        with self.index.project_transaction(self.name, self.project_id, include_path=True) as (connection, project, path):
            row = self._owned_attempt(connection, task)
            run = execution_runs.read(connection, self.scope, row)
            execution_results.permit_publication(connection, self.scope, row, run, recovered=recovered)
            running = row["status"] == "running" or recovered
            if row["session_id"] is None:
                raise ProjectError("session_unavailable", "Record a confirmed native session before accepting results.")
            review = None
            if row["role"] == INTERVIEW_ROLE:
                if not running or row["session_id"] != task["session_id"] or materials:
                    raise ProjectError("interview_changed", "The running interview operation no longer matches this result.")
                projection = interview_rounds.publish(connection, project, self.scope, path, row, projection)
            elif row["role"] == MECHANICS_ROLE:
                source = mechanics_state.load(connection, self.scope, row["task_id"])
                if (not running or row["session_id"] != task["session_id"]
                        or projection.get("source") != source.metadata or materials):
                    raise ProjectError("mechanics_source_mismatch", "The confirmed extraction scope has changed.")
                review = source.review
                projection = mechanics_state.effective(connection, self.scope, projection, review)
            elif row["role"] == PILLAR_ROLE:
                source = pillars_state.load(connection, self.scope, row["task_id"])
                if (not running or row["session_id"] != task["session_id"]
                        or projection.get("source") != source.metadata or materials):
                    raise ProjectError("pillar_source_mismatch", "The confirmed pillar review scope has changed.")
                projection = pillars_state.effective(connection, self.scope, projection)
                if FIT_FIELD in projection:
                    projection["narrative_publication"] = execution_choice.narrative_publication(
                        connection, self.scope, project, row, projection["current_revision"],
                    )
            else:
                workflow = gds_state.read(connection, self.scope, row["task_id"])
                window = execution_choice.window(connection, self.scope, row, workflow["workflow_id"]) if workflow else None
                current = row["base_revision"] == project["revision"]
                if window is not None:
                    current = execution_choice.current(window, project_options.choices(connection, project, self.scope))
                    projection = {**projection, "option_current": current}
                projection = {**projection, "current_revision": current}
            if materials:
                projection["candidate_refs"] = gds_state.insert_candidates(connection, self.scope, row, materials)
                gds_state.close_checkpoint(connection, self.scope, row, projection)
            if review and projection["current_revision"]:
                mechanics_state.publish_successor(connection, self.scope, task["task_id"], projection, review)
                self._update(connection, review.task_id)
                self._record(connection, review.task_id)
            execution_results.publish(connection, self.scope, row, run)
            return self._complete(connection, task["task_id"], projection)

    def _complete(self, connection, task_id, projection):
        connection.execute(
            """INSERT INTO executor_parent_result (workspace_id, project_id, task_id, result_id, payload)
               VALUES (?, ?, ?, ?, ?)""",
            (*self.scope, task_id, projection["result_id"], _json(projection)),
        )
        self._update(connection, task_id, status="completed", diagnostic=None)
        return self._record(connection, task_id)

    def load_design_flow(self, task, routes):
        with self.index.project_transaction(self.name, self.project_id) as (connection, project):
            row = self._owned_attempt(connection, task)
            if row["base_revision"] != project["revision"]:
                raise ProjectError("main_scope_changed", "The saved main execution scope has changed.")
            state = project_options.choices(connection, project, self.scope)
            routes = tuple((name, route) for name, route in routes if execution_choice.current(
                execution_choice.window(connection, self.scope, row, name), state))
            verified = execution_choice.main_records(connection, self.scope, project, task["base_revision"], _ROLE)
            sources = list_design_inputs(connection, self.project_id, self.workspace_id)
            context = project_chat_context.read(connection, self.scope, task["task_id"])
            if context is not None:
                children = project_chat_context.child_task_ids(connection, self.scope)
                verified = [(identity, payload) for identity, payload in verified if identity not in children]
                sources = [item for item in sources if item.get("task_id") not in children]
            return DesignFlowTurn.build(task, sources, verified, routes, context)

    def delegate(self, parent, request, creator_input, *, recovered=False):
        with self.index.project_transaction(self.name, self.project_id) as (connection, project):
            row = self._owned_attempt(connection, parent)
            run = execution_runs.read(connection, self.scope, row)
            execution_results.permit_publication(connection, self.scope, row, run, recovered=recovered)
            if (row["role"] != DESIGN_FLOW_ROLE or row["session_id"] is None
                    or row["base_revision"] != project["revision"]):
                raise ProjectError("main_scope_changed", "The saved main execution scope does not match the project.")
            execution_choice.require_current(connection, self.scope, project, row, request.id)
            owner = f'{self.workspace_id}/{self.project_id}/{row["task_id"]}/{row["operation_id"]}'
            identity = sha256(("delegate/" + owner).encode("ascii")).hexdigest()
            intent = ExecutionIntent(identity, creator_input, row["base_revision"], None, request)
            child_id = self._insert_task(connection, intent, row["executor"], project)
            project_chat_context.link(connection, self.scope, row["task_id"], child_id)
            self._insert_attempt(connection, child_id, intent)
            if recovered:
                self._update(connection, child_id, status="paused", diagnostic=execution_runs.NOT_SENT)
            child = self._record(connection, child_id)
            execution_results.publish(connection, self.scope, row, run)
            self._complete(connection, row["task_id"], {
                "result_id": identity, "base_revision": child["base_revision"], "current_revision": True,
                "record_count": 0, "records": [],
                "delegation": {"workflow_id": request.id, "mode": request.mode, "child_task_id": child_id},
            })
            return child

    def start(self, task):
        with self.index.project_transaction(self.name, self.project_id) as (connection, project):
            row = self._owned_attempt(connection, task)
            if row["status"] != "queued":
                if row["status"] in ("paused", "stopping"):
                    return self._card(connection, row)
                raise ProjectError("operation_conflict", "A worker already claimed the selected execution attempt.")
            run = execution_runs.read(connection, self.scope, row)
            session_replacement.initial_memory(connection, self.scope, project, row)
            if run is not None and run["generation"] and row["base_revision"] != project["revision"]:
                self._update(connection, row["task_id"], status="paused", diagnostic=execution_runs.BASE_CHANGED)
                return self._record(connection, row["task_id"])
            if row["role"] == INTERVIEW_ROLE:
                round_window = interview_rounds.load(connection, self.scope, row)
                if not interview_rounds.current(connection, project, self.scope, round_window):
                    self._update(connection, row["task_id"], status="paused", diagnostic="interview_superseded")
                    return self._record(connection, row["task_id"])
            workflow = gds_state.read(connection, self.scope, row["task_id"])
            window = execution_choice.window(connection, self.scope, row, workflow["workflow_id"]) if workflow else None
            if not execution_choice.current(window, project_options.choices(connection, project, self.scope)):
                self._update(connection, row["task_id"], status="paused", diagnostic="option_superseded")
            else:
                self._update(connection, row["task_id"], status="starting", diagnostic=None)
            return self._record(connection, row["task_id"])

    def load_workflow(self, task, registry):
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            row = self._owned_attempt(connection, task)
            return gds_state.load(connection, self.scope, row, registry)

    def load_mechanics(self, task):
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            row = self._owned_attempt(connection, task)
            return mechanics_state.load(connection, self.scope, row["task_id"])

    def load_interview(self, task):
        return interview_recovery.before_dispatch(self, task)

    def load_pillars(self, task):
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            row = self._owned_attempt(connection, task)
            return pillars_state.load(connection, self.scope, row["task_id"])

    def portfolio(self, body):
        _check_request(body, {"name", "project_id", "source_id", "source_revision"})
        source_id = pillar_source_id(body["source_id"])
        revision = body["source_revision"]
        if type(revision) is not int or not 0 <= revision < 2**63:
            raise ProjectError("invalid_revision", "Select a known GDD revision.")
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            _initialize(connection)
            return design_portfolio.read(connection, self.scope, source_id, revision)

    def dispose_pillar(self, body):
        _check_request(body, {"name", "project_id", *pillars_decisions.REQUEST_FIELDS}, set(pillars_decisions.OPTIONAL_FIELDS))
        _operation(body)
        pillars_decisions.validate(body)
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            _initialize(connection)
            task = self._task(connection, body["task_id"])
            if task["role"] != PILLAR_ROLE or task["status"] != "completed" or task["session_id"] is None:
                raise ProjectError("pillar_finding_mismatch", "Select a completed pillar review before saving a disposition.")
            receipt, changed = pillars_decisions.record(connection, self.scope, body)
            if changed:
                self._update(connection, task["task_id"])
                self._record(connection, task["task_id"])
            return receipt

    def discard_mechanics(self, body):
        _check_request(body, {"name", "project_id", "task_id", "operation_id", "result_id", "fact_id", "source_id", "reason"})
        _operation(body)
        mechanics_state.validate_discard(body)
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            _initialize(connection)
            task_id = body["task_id"]
            self._task(connection, task_id)
            receipt, changed = mechanics_state.discard(connection, self.scope, body)
            if changed:
                self._update(connection, task_id)
                self._record(connection, task_id)
            return receipt

    def save_checkpoint(self, task, status, diagnostic, saved, *, recovered=False):
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            row = self._owned_attempt(connection, task)
            run = execution_runs.read(connection, self.scope, row)
            execution_results.permit_publication(connection, self.scope, row, run, recovered=recovered)
            gds_state.update_checkpoint(connection, self.scope, row, saved, blocked=diagnostic == "gds_workflow_blocked")
            execution_results.publish(connection, self.scope, row, run)
            self._update(connection, task["task_id"], status=status, diagnostic=diagnostic)
            return self._record(connection, task["task_id"])

    def _owned_attempt(self, connection, task):
        row = self._task(connection, task["task_id"])
        saved = execution_runs.read(connection, self.scope, row)
        if (row["worker_id"] != self.worker_id or row["operation_id"] != task["operation_id"]
                or not execution_runs.same_generation(task, saved)):
            raise ProjectError("operation_conflict", "A different attempt now owns this execution task.")
        return row

    def transition(self, task: dict, status: str, diagnostic: str | None = None, *, session_id=None) -> dict:
        with self.index.project_transaction(self.name, self.project_id) as (connection, _):
            row = self._owned_attempt(connection, task)
            saved = execution_runs.read(connection, self.scope, row)
            if execution_runs.blocked(saved):
                if status in _ACTIVE:
                    status, diagnostic = row["status"], row["diagnostic"]
                else:
                    status, diagnostic = "paused", execution_runs.stop_diagnostic(saved)
            elif status == "running" and saved is not None and not saved["uncertain"]:
                execution_runs.update(connection, self.scope, row, {"uncertain": 1})
            values = {"status": status, "diagnostic": diagnostic}
            if session_id is not None:
                if row["session_id"] not in (None, session_id):
                    raise ProjectError("session_mismatch", "The executor returned a different native session.")
                values["session_id"] = session_id
            self._update(connection, task["task_id"], **values)
            return self._record(connection, task["task_id"])

    def _task(self, connection, task_id):
        row = connection.execute(
            "SELECT * FROM executor_task WHERE workspace_id=? AND project_id=? AND task_id=?",
            (*self.scope, task_id),
        ).fetchone()
        if row is None:
            raise ProjectError("unknown_task", "No such execution task belongs to this project.")
        return row

    def _reconcile(self, connection, task) -> dict:
        return execution_runs.reconcile(self, connection, task, execution_runs.read(connection, self.scope, task))

    def _update(self, connection, task_id, **values) -> None:
        fields = {**values, "updated_utc": _now()}
        assignments = ", ".join(f"{column}=?" for column in fields)
        connection.execute(
            f"UPDATE executor_task SET {assignments} WHERE workspace_id=? AND project_id=? AND task_id=?",
            (*fields.values(), *self.scope, task_id),
        )

    def _record(self, connection, task_id) -> dict:
        task = self._card(connection, self._task(connection, task_id))
        connection.execute(
            "INSERT INTO executor_event (workspace_id, project_id, task_id, task) VALUES (?, ?, ?, ?)",
            (*self.scope, task_id, _json(task)),
        )
        return task

    def _card(self, connection, row) -> dict:
        task = {field: row[field] for field in _CARDS}
        run = execution_runs.read(connection, self.scope, row)
        task.update(session_replacement.public(connection, self.scope, row, run))
        if run is not None:
            task["run"] = execution_runs.public(run)
        if row["diagnostic"] == execution_results.REVIEW:
            task["write_review"] = execution_results.review_details(connection, self.scope, row, run)
        scope = gds_state.public(connection, self.scope, row["task_id"], row["status"])
        if scope is not None:
            task["gds"] = scope
            window = execution_choice.window(connection, self.scope, row, scope["workflow_id"])
            if window is not None:
                task["choice_window"] = window
        if row["role"] == MECHANICS_ROLE:
            task["mechanics"] = mechanics_state.public(connection, self.scope, row["task_id"])
        if row["role"] == PILLAR_ROLE:
            task["pillars"] = {**pillars_state.load(connection, self.scope, row["task_id"]).metadata,
                               "disposition_count": pillars_decisions.count(connection, self.scope, row["task_id"])}
        return task


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
