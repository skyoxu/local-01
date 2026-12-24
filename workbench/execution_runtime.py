"""Dispatch authorized design tasks and track native operations (AD-3, AD-4)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from contextvars import copy_context
from contextlib import contextmanager, nullcontext
import json

from . import edition_scope, artifact_catalog, artifact_lineage, artifact_revisions, execution_answers, execution_results, execution_runs, interview_recovery, interview_rounds, interviews, rule_checks
from . import delivery_owner, delivery_preflight, delivery_receipts, delivery_repair, delivery_selection, material_delegation, evidence_runtime, gdd_focus, operation_access, opencode_readback, project_chat, project_chat_branch, request_policy, session_replacement
from .codex_native import run_codex
from .design_flow import DESIGN_FLOW_ROLE, DESIGN_FLOW_ROUTE
from .design_portfolio import PORTFOLIO_ROUTE
from .design_projection import project_result
from .execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, RESUME_ROUTE, ExecutionIntent, ExecutionStore
from .gds_registry import GDSRegistry
from .gds_research import MAX_RESEARCH_FAILURES, RESEARCH_ID, RESEARCH_UNAVAILABLE
from .gds_workflow import GDS_ADAPTER_ROUTE
from .mechanics import MECHANICS_ROLE, MECHANICS_ROUTE
from .mechanics_state import DISCARD_ROUTE
from .native import NativeOutcome
from .native_task import NativeTask
from .opencode_native import run_opencode
from .opencode_research import SearchFailure
from .opencode_research_login import CHAT_ROUTE as OPENCODE_CHAT_LOGIN_ROUTE, LoginWindow
from .opencode_research_login import ROUTE as OPENCODE_RESEARCH_LOGIN_ROUTE
from .paths import ProjectError
from .pillars import PILLAR_ROLE, PILLAR_ROUTE
from .pillars_decisions import DECISION_ROUTE

REVIEWS = {delivery_preflight.ROLE: delivery_receipts, gdd_focus.ROLE: gdd_focus, delivery_repair.ROLE: delivery_repair}

class ExecutionRuntime:
    def __init__(self, workspace, worker_id, adapters=None):
        self.workspace = workspace
        self.worker_id = worker_id
        self.stop = Event()
        self.running = {}
        self.running_lock = Lock()
        self.evidence_submissions = set()
        self.saved_followups = {}
        self.recovery_lock = Lock()
        self.fork_lock = Lock()
        self.login = LoginWindow(workspace)
        self.answers = execution_answers.AnswerPreviews()
        self.gds = GDSRegistry()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="design-worker")
        self.adapters = {"opencode": run_opencode, "codex": run_codex} if adapters is None else adapters

        self.interrupted_evidence = {}
    def check_saved(self, index):
        self.interrupted_evidence = evidence_runtime.startup(index)

    def saved(self, index, name, project_id, event, sequence=None):
        if self.stop.is_set() or not operation_access.participation():
            return
        if evidence_runtime._restoring.get():
            self.interrupted_evidence[event] = "restored"
            if sequence:
                self.interrupted_evidence[sequence[1]] = "restored"
            return
        store = ExecutionStore(index, name, project_id, self.workspace.id, self.workspace.record.parent, self.worker_id)
        try:
            if sequence:
                self.pool.submit(copy_context().run, self._saved_checks, store, event, *sequence)
            else:
                self.pool.submit(copy_context().run, evidence_runtime.consume, self, store, event)
        except RuntimeError:
            self.interrupted_evidence[event] = "interrupted"
            if sequence:
                self.interrupted_evidence[sequence[1]] = "interrupted"

    def _saved_checks(self, store, event, source, extraction):
        # Never wait in the worker pool for a model job submitted to the same pool.
        key = (*store.scope, source)
        with self.running_lock:
            if key in self.evidence_submissions or self._active_evidence(store, source):
                self.interrupted_evidence.update({event:"interrupted", extraction:"interrupted"})
                return
            self.evidence_submissions.add(key)
        try:
            evidence_runtime.consume(self, store, event)
        finally:
            with self.running_lock:
                focus = next((work for work in self.running.values() if work.store.scope == store.scope
                              and work.task["role"] == gdd_focus.ROLE and json.loads(work.prompt)["source_id"] == source), None)
                if focus:
                    self.saved_followups[focus.key] = (key, extraction)
            if not focus:
                self._saved_extraction(store, key, extraction)

    def _saved_extraction(self, store, key, extraction):
        try:
            evidence_runtime.consume(self, store, extraction)
        finally:
            with self.running_lock:
                self.evidence_submissions.discard(key)

    @edition_scope.dispatch
    def dispatch(self, route, index, body):
        if any(not isinstance(body.get(field), str) for field in ("name", "project_id")):
            raise ProjectError("invalid_request", "Select an initialized project.")
        store = ExecutionStore(index, body["name"], body["project_id"], self.workspace.id,
                               self.workspace.record.parent, self.worker_id)
        # Browser commands share a working GDD across the summary, inspector and child panel.
        # Automatic follow-up jobs and read-only observations do not acquire a second lock.
        source = body.get("source_id")
        if (route not in (rule_checks.CHECK_ROUTE, gdd_focus.ROUTE, MECHANICS_ROUTE, evidence_runtime.RETRY)
                or not isinstance(source, str) or not operation_access.browser_action()):
            return self._dispatch(route, index, body, store)
        try:
            with self._assessment(store, source, body.get("operation_id")):
                return self._dispatch(route, index, body, store)
        except ProjectError as error:
            if route != rule_checks.CHECK_ROUTE or error.code != "evidence_busy":
                raise
            # The follow-up focus task has its own ID. Only replay the committed receipt.
            return rule_checks.run(index, store.scope, body, replay_only=True)

    @contextmanager
    def _assessment(self, store, source, replay=None):
        key = (*store.scope, source)
        with self.running_lock:
            if key in self.evidence_submissions or self._active_evidence(store, source, replay):
                raise ProjectError("evidence_busy", "本会话正在提取机制、核验 GDD 或刷新三问，请等待完成。")
            self.evidence_submissions.add(key)
        try:
            yield
        finally:
            with self.running_lock:
                self.evidence_submissions.discard(key)

    def _active_evidence(self, store, source, replay=None):
        """Called under running_lock. Include handoff between a rejection and its correction."""
        active = set()
        for work in self.running.values():
            if work.store.scope != store.scope or work.task["operation_id"] == replay:
                continue
            role = work.task["role"]
            if role == MECHANICS_ROLE and (work.task.get("mechanics") or {}).get("source_id") == source:
                active.add("mechanics")
            if role == gdd_focus.ROLE and json.loads(work.prompt)["source_id"] == source:
                active.add("focus")
        return active

    def _dispatch(self, route, index, body, store):
        if route in delivery_selection.ROUTES:
            return delivery_selection.request(store, route, body)
        if route == evidence_runtime.RETRY:
            return evidence_runtime.retry(self, store, body)
        if route in artifact_catalog.ROUTES | artifact_catalog.OPERATOR_ROUTES:
            return artifact_catalog.query(store, body, route)
        if route == project_chat.HISTORY_ROUTE:
            return project_chat.history(store, body, self.answers)
        if route == rule_checks.CHECK_ROUTE:
            return gdd_focus.check(self, store, body)
        if route == gdd_focus.ROUTE:
            return gdd_focus.request(self, store, body)
        if route == rule_checks.CHECK_ORIGINAL_ROUTE:
            return rule_checks.read_original(index, store.scope, body)
        if route == rule_checks.CHECK_VIEW_ROUTE:
            view = rule_checks.view(index, store.scope, body, worker=self.worker_id, interrupted=self.interrupted_evidence)
            if operation_access.browser_action() and body.get("source_id"):
                with self.running_lock:
                    active = self._active_evidence(store, body["source_id"])
                if active:
                    view["active_evidence"] = sorted(active)
            return view
        if route in (EVENTS_ROUTE, execution_answers.ROUTE):
            return store.read(body, self.answers) if route == EVENTS_ROUTE else self.answers.read(store, body)
        if route == execution_runs.CONTROL_ROUTE:
            if self.stop.is_set():
                raise ProjectError("service_stopping", "The service is stopping. Reopen it before controlling work.")
            return self._control(store, body)
        if route == PARENT_RESULT_ROUTE:
            return store.parent_history(body)
        if route == PORTFOLIO_ROUTE:
            return store.portfolio(body)
        if route == DISCARD_ROUTE:
            return store.discard_mechanics(body)
        if route == DECISION_ROUTE:
            return store.dispose_pillar(body)
        if self.stop.is_set():
            raise ProjectError("service_stopping", "The service is stopping. Reopen it before submitting work.")
        if route in delivery_owner.ROUTES:
            return delivery_owner.request(store, route, body)
        if route == delivery_preflight.ROUTE:
            return delivery_receipts.request(self, store, body)
        if route == artifact_lineage.REUSE_ROUTE:
            return artifact_lineage.reuse(store, body)
        if route == artifact_revisions.ROUTE:
            return artifact_revisions.save(store, body)
        if route in (OPENCODE_CHAT_LOGIN_ROUTE, OPENCODE_RESEARCH_LOGIN_ROUTE):
            return self.login.launch(store, body, chat=route == OPENCODE_CHAT_LOGIN_ROUTE)
        if route == project_chat_branch.ROUTE:
            with self.fork_lock:
                return project_chat_branch.create(store, body, self.stop)
        if route == project_chat.SEND_ROUTE:
            receipt, registered = project_chat.send(store, body)
            if registered:
                self._schedule(store, receipt["turn"]["task"], receipt["turn"]["text"])
            return receipt
        if route == session_replacement.REPLACE_ROUTE:
            task, prompt = session_replacement.replace_session(store, body)
            return self._schedule(store, task, prompt) if prompt is not None else task
        if route == interviews.RECOVERY_ROUTE:
            receipt, task = interview_recovery.recover(store, body)
            if task is not None:
                self._schedule(store, task, "")
            return receipt
        if route == GDS_ADAPTER_ROUTE or route not in (RESUME_ROUTE, MECHANICS_ROUTE, PILLAR_ROUTE) and "workflow_id" in body:
            workflow = self.gds.require(body.get("workflow_id"))
            if route == GDS_ADAPTER_ROUTE and workflow.route != "adapted":
                raise ProjectError("gds_adapter_workflow_denied", "Choose one of the four adapted GDS workflows.")
        intent = ExecutionIntent.from_payload(body, resume=route == RESUME_ROUTE, main=route == DESIGN_FLOW_ROUTE,
                                              mechanics=route == MECHANICS_ROUTE, pillars=route == PILLAR_ROUTE,
                                              interview=route == interviews.NEXT_ROUTE)
        if route == RESUME_ROUTE:
            chat = project_chat.resume(store, intent)
            if chat is not None:
                receipt, registered = chat
                task = receipt["turn"]["task"]
                return self._schedule(store, task, intent.prompt) if registered else task
        task, registered = store.register(intent)
        if registered:
            return self._schedule(store, task, intent.prompt)
        return task

    def _control(self, store, body):
        if body.get("action") in ("recover", "reconcile", "retry_unsent"):
            with self.recovery_lock:
                return self._recover(store, body, direct=True)
        task, prompt = execution_runs.control(store, body)
        if prompt is not None:
            return self._schedule(store, task, prompt)
        if body["action"] == "stop" and task.get("run", {}).get("stop_checkpoint") is not None:
            signal = NativeTask(store, task, "", Event())
            with self.running_lock:
                work = self.running.get(signal.key)
                if work is not None:
                    work.stop.set()
        return task

    def _recover(self, store, body, *, direct=False):
        task, _ = execution_runs.control(store, body, inspect_only=True)
        run = task.get("run", {})
        native_review = (task["executor"] == "opencode" and run.get("dispatch_state") == "uncertain"
                         and task["diagnostic"] in ("executor_contract_unverified", "opencode_native_skill_unverified"))
        if run.get("process_state") in ("active", "unknown"):
            return task
        if execution_runs.can_retry_unsent(task):
            source = (task.get("mechanics") or {}).get("source_id")
            # The evidence retry endpoint already holds the same lock during internal recovery.
            extracting = direct and source and body["action"] != "reconcile" and operation_access.browser_action()
            with self._assessment(store, source) if extracting else nullcontext():
                with operation_access.commit(), execution_results.inspect(store, task) as observation:
                    if observation.difference is not None:
                        return execution_results.review(store, task, observation.difference)
                    if body["action"] == "reconcile":
                        return task
                    task, prompt = execution_runs.control(store, body)
                return self._schedule(store, task, prompt) if prompt is not None else task
        if (task["status"] == "paused" and (task["diagnostic"] == execution_results.REVIEW or native_review or
                (run.get("dispatch_state") != "not_sent" and task["diagnostic"] in ("outcome_unknown", "stopped_outcome_unknown")))):
            with operation_access.commit(), execution_results.inspect(store, task) as observation:
                if observation.difference is not None:
                    return execution_results.review(store, task, observation.difference)
                if observation.payload is not None:
                    return self._restore_receipt(store, task, observation)
                if task["diagnostic"] == execution_results.REVIEW and run.get("dispatch_state") == "not_sent":
                    return execution_results.clear_unsent_review(store, task)
            if run.get("dispatch_state") == "uncertain":
                if task["executor"] != "opencode":
                    return task
                result = opencode_readback.reconcile(self, store, task)
                if result is not None:
                    return result
                with operation_access.commit(), execution_results.inspect(store, task) as observation:
                    if observation.difference is not None:
                        return execution_results.review(store, task, observation.difference)
                    if observation.payload is not None:
                        return self._restore_receipt(store, task, observation)
                return task
        if task["role"] == interviews.COMMAND:
            raise ProjectError("interview_resume_denied", "Use the dedicated interview recovery controls.")
        return task

    def _restore_receipt(self, store, task, observation):
        work = NativeTask(store, task, observation.prompt, Event(), recovered=True)
        try:
            self._configure(work)
            with evidence_runtime.restoring():
                self._publish(work, observation.payload)
        except (NativeOutcome, OSError, ProjectError, ValueError) as error:
            if getattr(error, "code", None) in ("operation_conflict", "task_pending"):
                raise
            return execution_results.review(store, task, {
                "target": work.artifact_key + ".result.json", "reason": "result_validation_failed",
                "expected": None, "observed": getattr(error, "diagnostic", getattr(error, "code", None)),
            })
        return store.read({"name": store.name, "project_id": store.project_id,
                           "operation_id": task["operation_id"]})["task"]

    def _schedule(self, store, task, prompt):
        work = NativeTask(store, task, prompt, Event())
        with self.running_lock:
            if work.key in self.running:
                return task
            self.running[work.key] = work
            try:
                self.pool.submit(copy_context().run, self._run_scheduled, work, work.key)
            except RuntimeError:
                self.running.pop(work.key)
                with store.index.project_transaction(store.name, store.project_id) as (connection, _):
                    diagnostic = execution_runs.interrupt(task, execution_runs.read(connection, store.scope, task))
                work.transition("paused", diagnostic)
                return work.task
        return task

    def _run_scheduled(self, work, key):
        try:
            self._execute(work)
            if work.task["role"] == MECHANICS_ROLE and work.task["status"] == "invalid_result":
                from .mechanics_correction import after_failure
                if after_failure(self, work):
                    return
            if work.task["role"] == gdd_focus.ROLE:
                from .pillar_refresh import on_failure
                on_failure(work)
            if work.task["role"] in (MECHANICS_ROLE, PILLAR_ROLE):
                delivery_repair.advance(self, work.store)
        finally:
            with self.running_lock:
                self.running.pop(key)
                followup = self.saved_followups.pop(key, None)
            if followup:
                self._saved_extraction(work.store, *followup)

    def _execute(self, work):
        try:
            if self.stop.is_set():
                with work.store.index.project_transaction(work.store.name, work.store.project_id) as (connection, _):
                    row = work.store._owned_attempt(connection, work.task)
                    diagnostic = execution_runs.interrupt(row, execution_runs.read(connection, work.store.scope, row))
                raise NativeOutcome("paused", diagnostic)
            with work.dispatch_permission():
                work.task = work.store.start(work.task)
            if work.task["status"] != "starting":
                return
            self._configure(work)
            with work.dispatch_permission():
                request_policy.check_dispatch(work)
            adapter = self.adapters.get(work.task["executor"])
            if adapter is None:
                raise NativeOutcome("unavailable", "executor_unavailable")
            with work.directory() as directory:
                operation = work.artifact_key
                with (directory / (operation + ".input.txt")).open("x", encoding="utf-8", newline="") as stream:
                    stream.write(work.prompt)
                result = self.answers.run(adapter, work, directory)
                if work.mechanics and not getattr(work, "segmented", False) and isinstance(result, dict) and "text" in result:
                    from .mechanics_fragments import restrict
                    result = dict(result, text=restrict(work._scoped_prompt(), result["text"]))
                execution_results.stage(work, directory, result)
            self._publish(work, result)
        except NativeOutcome as error:
            if error.status == "missing_session":
                self._record_missing(work, error.diagnostic)
            elif error.diagnostic == RESEARCH_UNAVAILABLE and work.workflow is not None:
                try:
                    self._block_research(work, reason=error.reason if isinstance(error, SearchFailure) else None)
                except NativeOutcome as stopped:
                    self._finish_failure(work, stopped.status, stopped.diagnostic)
            else:
                self._finish_failure(work, error.status, error.diagnostic)
        except ProjectError as error:
            if error.code != "operation_conflict":
                self._finish_failure(work, "paused", "outcome_unknown")
        except (OSError, ValueError):
            self._finish_failure(work, "paused", "outcome_unknown")

    def _record_missing(self, work, diagnostic):
        try:
            recorded = session_replacement.record_gap(work.store, work.task, diagnostic)
        except NativeOutcome as stopped:
            self._finish_failure(work, stopped.status, stopped.diagnostic)
        except (OSError, ProjectError, ValueError):
            self._finish_failure(work, "paused", "outcome_unknown")
        else:
            if recorded is None:
                self._finish_failure(work, "paused", "outcome_unknown")

    def _configure(self, work):
        if not work.recovered:
            if work.task["role"] in REVIEWS:
                work.review_prompt = REVIEWS[work.task["role"]].model_prompt(work)
            if work.task["role"] == project_chat.ROLE:
                work.chat_prompt = project_chat.prompt(work.store, work.task, work.prompt)
            work.replacement_memory = session_replacement.memory(work.store, work.task)
        if work.task["role"] == DESIGN_FLOW_ROLE:
            work.design_flow = work.store.load_design_flow(work.task, self.gds.routes())
        if work.task["role"] == MECHANICS_ROLE:
            from . import mechanics_correction
            work.mechanics = work.store.load_mechanics(work.task)
            mechanics_correction.configure(work)
        if work.task["role"] == PILLAR_ROLE:
            work.pillars = work.store.load_pillars(work.task)
        if work.task["role"] == interviews.COMMAND:
            work.interview = work.store.load_interview(work.task)
        work.configure_workflow(self.gds)

    def _publish(self, work, result):
        text = result.get("text") if isinstance(result, dict) else None
        if work.task["role"] in REVIEWS:
            REVIEWS[work.task["role"]].publish(work, result)
        elif work.task["role"] == project_chat.ROLE:
            project_chat.publish(work.store, work.task, result, recovered=work.recovered)
        elif work.design_flow is not None:
            self._finish_delegation(work, text)
        elif work.mechanics is not None:
            from . import mechanics_patch
            merged = mechanics_patch.merge(work.mechanics, (work.mechanics_feedback or {}).get("patch"), text)
            work.store.complete(work.task, work.mechanics.project(work.task, merged, work.prompt), recovered=work.recovered)
        elif work.pillars is not None:
            work.store.complete(work.task, work.pillars.project(work.task, text), recovered=work.recovered)
        elif work.interview is not None:
            projection = interview_rounds.project_result(work.task, work.interview, text)
            work.store.complete(work.task, projection, recovered=work.recovered)
        elif work.workflow is None:
            work.store.complete(work.task, project_result(work.task, work.prompt, text), recovered=work.recovered)
        else:
            self._finish_workflow(work, text, result if isinstance(result, dict) else {}, recovered=work.recovered)

    @staticmethod
    def _finish_failure(work, status, diagnostic):
        try:
            work.transition(status, diagnostic)
        except ProjectError as error:
            if error.code != "operation_conflict":
                raise

    def _finish_delegation(self, work, text):
        if isinstance(work.design_flow, material_delegation.PublicCheck):
            return material_delegation.finish(work, text)
        request = work.design_flow.proposal(text, self.gds)
        try:
            with work.dispatch_permission():
                child = work.store.delegate(work.task, request, work.prompt, recovered=work.recovered)
        except ProjectError as error:
            if error.code in ("main_scope_changed", "gds_source_mismatch"):
                raise NativeOutcome("invalid_result", "main_proposal_denied") from error
            raise
        if not work.recovered:
            self._schedule(work.store, child, work.prompt)

    @staticmethod
    def _finish_workflow(work, text, native, *, recovered=False):
        publication = {"recovered": True} if recovered else {}
        urls = native.get("research_urls")
        try:
            state, result, materials = work.workflow.parse_result(work.task, work.prompt, text, urls)
        except NativeOutcome as error:
            from .gds_preview import rejected
            saved = rejected(work, error, text, native, urls)
            if saved is None:
                raise
            work.store.save_checkpoint(work.task, error.status, error.diagnostic, saved, **publication)
            return
        if state == "completed":
            native_invocation = native.get("native_invocation")
            if native_invocation is not None:
                result["invocation"] = {"entry_point": work.workflow.entry_point, "workflow": work.workflow.workflow.id,
                                        "executor": work.task["executor"], **native_invocation}
            # Keep the round lock outside the SQL transaction, after all native work.
            with operation_access.commit() if work.workflow.workflow.id == "gds-gdd" else nullcontext():
                work.store.complete(work.task, result, materials, **publication)
        else:
            if work.workflow.workflow.id == RESEARCH_ID and state == "blocked":
                ExecutionRuntime._block_research(work, reason=result["question"], recovered=recovered)
                return
            work.store.save_checkpoint(work.task, "awaiting_answer" if state == "awaiting_answer" else "retryable",
                                       None if state == "awaiting_answer" else "gds_workflow_blocked", result,
                                       **publication)

    @staticmethod
    def _block_research(work, *, reason=None, recovered=False):
        saved = dict(work.workflow.saved_checkpoint)
        saved["research_failures"] = saved.get("research_failures", 0) + 1
        saved.pop("blocker_message", None)
        if reason:
            saved["blocker_message"] = reason
        status = "retryable" if saved["research_failures"] < MAX_RESEARCH_FAILURES else "unavailable"
        work.store.save_checkpoint(work.task, status, RESEARCH_UNAVAILABLE, saved, recovered=recovered)

    def close(self):
        self.stop.set()
        with self.running_lock:
            for work in self.running.values():
                work.stop.set()
        self.pool.shutdown(wait=True)
