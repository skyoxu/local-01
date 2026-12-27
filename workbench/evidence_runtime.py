"""Consume a committed GDD event under its original operation grant (AD-8/10, ADR-0031/35)."""

from contextlib import contextmanager
from contextvars import ContextVar
import json

from . import artifact_catalog, execution_runs, gds_sources, operation_access, rule_checks, save_evidence as ledger
from .execution_intent import ExecutionIntent, _check_request
from .execution_schema import initialize
from .mechanics import MECHANICS_ROLE
from .pillars import PILLAR_ROLE
from . import pillar_feedback, pillars_state
from .native import NativeOutcome
from .paths import ProjectError
from .projects import DEFAULT_EXECUTOR, EXECUTORS


RETRY = "/api/projects/execution/retry-evidence"
_restoring = ContextVar("restoring_evidence", default=False)


@contextmanager
def restoring():
    token = _restoring.set(True)
    try:
        yield
    finally:
        _restoring.reset(token)


def startup(index):
    """No authority at startup. Inspect receipts only, never acquire an operation round."""
    pending = {}
    for project in index.scan(visible_only=True):
        if project["status"] != "ready":
            continue
        try:
            with index.project_observation(project["name"]) as (db, _, _, identity):
                scope = index.workspace_id, identity
                for job in ledger.rows(db, scope):
                    if job["state"] not in ("pending", "running", "unknown", "cancelled_unknown", "unsent"):
                        continue
                    state = "interrupted"
                    if job["task_id"]:
                        state = native_state(db, scope, job, None)["state"]
                    pending[job["event_id"]] = state
        except ProjectError:
            continue
    return pending


def require_grant(scope, job):
    access = operation_access.participation()
    if (access is None or access.rounds.workspace_id != scope[0]
            or (access.epoch, access.subject) != (job["epoch"], job["subject"])):
        raise ProjectError("access_expired", "The original operation grant cannot be verified.")
    access.check(write=True)


def check_input(db, scope, project, job):
    from .edition_scope import require_source
    require_source(db, scope, job['source_id'])
    key = ledger.digest([*scope, job["version_id"], job["kind"], job["input_hash"], job["rule_hash"]])
    if job["kind"] == "pillars":
        _, docs = pillar_feedback.verify(db, scope, job)
    else:
        docs = gds_sources.select_design_input(db, scope[1], job["source_revision"], job["source_id"], scope[0])
        if (key != job["event_id"] or ledger.inputs(docs) != job["input_hash"]
                or ledger.rules(job["kind"]) != job["rule_hash"]):
            raise ProjectError("evidence_changed", "Check the selected GDD and current rule versions.")
    if job["kind"] in ("mechanics", "pillars"):
        executor = json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR)
        if executor != job["executor"] or executor not in EXECUTORS:
            raise ProjectError("invalid_executor", "The original executor is not selected.")
    return docs


def bound(db, scope, task):
    if task["role"] in (MECHANICS_ROLE, PILLAR_ROLE) and gds_sources._present(db, "save_evidence"):
        return db.execute("""SELECT * FROM save_evidence WHERE workspace_id=? AND project_id=?
            AND task_id=? AND operation_id=?""", (*scope, task["task_id"], task["operation_id"])).fetchone()


def retry_revision(db, scope, project, task, run):
    """Revalidate the exact unsent automatic assessment across unrelated project notes."""
    if task["base_revision"] == project["revision"]:
        return True
    kind = {PILLAR_ROLE: "pillars", MECHANICS_ROLE: "mechanics"}.get(task["role"])
    if not kind or task["base_revision"] > project["revision"] or run["uncertain"]:
        return False
    job = bound(db, scope, task)
    if not job and kind == "mechanics":
        # ADR-0035. A manual extraction has no automatic grant. Check its
        # immutable input and original executor at retry and first handoff.
        from .mechanics_state import load
        try:
            before_send(db, scope, project, task)
            source = load(db, scope, task["task_id"])
            ref = dict(id=source.source_id, revision=source.revision)
            rule = db.execute("SELECT rule_hash FROM executor_mechanics WHERE workspace_id=? AND project_id=? AND task_id=?",
                              (*scope, task["task_id"])).fetchone()
            return (task["executor"] == json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR)
                    and rule[0] == ledger.rules("mechanics") and rule_checks._current(db, scope, ref)
                    and source.document == gds_sources.select_design_input(
                        db, scope[1], source.revision, source.source_id, scope[0])[0])
        except (NativeOutcome, ProjectError):
            return False
    if (not job or job["kind"] != kind or job["state"] not in ("unsent", "cancelled", "running")
            or job["last_sent"] or job["last_generation"] != run["generation"] or job["result_id"]):
        return False
    try:
        before_send(db, scope, project, task)
    except (NativeOutcome, ProjectError):
        return False
    return True


def before_send(db, scope, project, task):
    job = bound(db, scope, task)
    if task["role"] == MECHANICS_ROLE:
        pinned = db.execute("""SELECT event_id FROM executor_mechanics
            WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, task["task_id"])).fetchone()
        if (not pinned or pinned[0] != (job["event_id"] if job else None)
                or job and job["kind"] != "mechanics"):
            raise NativeOutcome("paused", "evidence_changed")
    if not job:
        if task["role"] == PILLAR_ROLE:
            source = pillars_state.load(db, scope, task["task_id"])
            if source.event or pillars_state.automatic(db, scope, source.id):
                raise NativeOutcome("paused", "evidence_changed")
        return
    try:
        require_grant(scope, job)
        docs = check_input(db, scope, project, job)
        if task["role"] == PILLAR_ROLE:
            source = pillars_state.load(db, scope, task["task_id"])
            if (source.event != job["event_id"] or source.id != job["source_id"]
                    or source.revision != job["source_revision"] or source.document != docs[0]
                    or task["executor"] != job["executor"]):
                raise ProjectError("evidence_changed", "Recheck the bound pillar review.")
            return
        from .mechanics_state import load
        source = load(db, scope, task["task_id"])
        if ((source.source_id, source.revision, source.document) !=
                (job["source_id"], job["source_revision"], docs[0]) or task["executor"] != job["executor"]
                or not rule_checks._current(db, scope, {"id": source.source_id, "revision": source.revision})):
            raise ProjectError("evidence_changed", "Recheck the bound extraction source.")
    except ProjectError as error:
        raise NativeOutcome("paused", error.code) from error


def observe(db, scope, task, worker):
    """Update the event with its own task receipt inside the existing executor transaction."""
    job = bound(db, scope, task)
    if not job:
        return
    run = task["run"]
    sent = int(run["dispatch_state"] == "uncertain")
    result = db.execute("""SELECT result_id FROM executor_parent_result
        WHERE workspace_id=? AND project_id=? AND task_id=?""", (*scope, task["task_id"])).fetchone()
    state = "completed" if result else native_state(db, scope, job, worker)["state"]
    db.execute("""UPDATE save_evidence SET state=?, diagnostic=?, result_id=?,
        dispatches=dispatches+?-last_sent,last_sent=?,attempt=attempt+?-last_generation,last_generation=? WHERE workspace_id=? AND project_id=? AND event_id=?""",
        (state, task["diagnostic"], result[0] if result else None,
         sent, sent, run["generation"], run["generation"], *scope, job["event_id"]))


def native_state(db, scope, job, worker):
    pillars = job["kind"] == "pillars"
    table = "executor_pillars" if pillars else "executor_mechanics"
    # Startup may observe older, read-only snapshots before their next schema migration.
    tagged = pillars or any(c[1] == "event_id" for c in db.execute("PRAGMA table_info(executor_mechanics)"))
    event = " AND m.event_id=?" if tagged else ""
    row = db.execute(f"""SELECT task.*, run.pid, run.created, run.uncertain,run.stop_checkpoint,run.generation
        FROM executor_task task JOIN executor_run run USING(workspace_id,project_id,task_id,operation_id)
        JOIN {table} m USING(workspace_id,project_id,task_id)
        WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=? AND task.role=?
        AND m.source_id=? AND m.revision=? AND task.executor=?{event}""",
        (*scope, job["task_id"], job["operation_id"], PILLAR_ROLE if pillars else MECHANICS_ROLE,
         job["source_id"], job["source_revision"], job["executor"], *((job["event_id"],) if tagged else ()))).fetchone()
    if not row:
        return dict(state="unknown", diagnostic="evidence_unavailable")
    reason = row["diagnostic"]
    status = row["status"]
    result = dict(generation=row["generation"], diagnostic=reason)
    if row["stop_checkpoint"]:
        state = "cancelled" if not row["uncertain"] else "cancelled_unknown"
    elif status == "completed" and job["result_id"]:
        state = "completed"
    elif status in execution_runs.ACTIVE and (row["worker_id"] == worker or
                                              execution_runs.observe_process(row) in ("active", "unknown")):
        state = "running"
    elif reason == "write_outcome_review":
        state = "unknown"
    elif not row["uncertain"]:
        state = "unsent" if status in (*execution_runs.ACTIVE, "paused") else "failed"
    elif status == "invalid_result" or reason in ("model_call_failed", "provider_free_limit", "provider_content_filtered"):
        state = "failed"
    else:
        state = "unknown"
    return dict(result, state=state)


def summary(db, scope, job, worker=None, interrupted=()):
    item = {k: job[k] for k in ("event_id", "version_id", "source_id", "source_revision", "kind", "input_hash",
                                "rule_hash", "attempt", "task_id", "operation_id", "result_id", "dispatches",
                                "state", "diagnostic")}
    if job["kind"] == "mechanics" and job["state"] == "completed" and job["rule_hash"] == ledger.rules("mechanics"):
        item["can_refresh"] = True
    if job["task_id"]:
        item.update(native_state(db, scope, job, worker))
    elif job["state"] == "pending" and job["event_id"] in interrupted:
        item.update(state="unsent", diagnostic="save_interrupted")
    if job["kind"] == "mechanics" and job["task_id"]:
        from .mechanics_correction import previous, LIMIT
        repair = previous(db, scope, job["task_id"])
        if repair:
            item.update(correction=repair["round"], correction_limit=LIMIT)
    if not ledger.readable_rules(job):
        item.update(state="stale", diagnostic="rules_changed")
        from .mechanics_revalidation import eligible
        if eligible(job):
            item["can_recheck"] = True
            item["can_correct"] = True
    if job["kind"] == "pillars":
        try:
            snapshot, _ = pillar_feedback.verify(db, scope, job)
            item.update(mechanics_task_id=snapshot["task_id"], mechanics_result_id=snapshot["result_id"])
            if "prototype_focus" in snapshot:
                item["focus_task_id"] = snapshot["prototype_focus"]["task_id"]
        except ProjectError:
            if item["state"] != "stale":
                item.update(state="historical", diagnostic="evidence_changed")
    if item["state"] in ("pending", "unsent", "failed", "cancelled"):
        try:
            require_grant(scope, job)
        except ProjectError as error:
            item.update(state="blocked", diagnostic=error.code)
        else:
            # ADR-0047. An unchanged frozen input will exceed the same budget on retry.
            item["retry"] = item["state"] != "pending" and item["diagnostic"] not in (
                "pillar_source_too_large", "mechanics_input_too_large")
            if item["retry"] and job["kind"] in ("pillars", "mechanics"):
                executor = json.loads(db.execute("SELECT options FROM project WHERE singleton=1").fetchone()[0])
                if executor.get("executor", DEFAULT_EXECUTOR) != job["executor"]:
                    item.update(retry=False, diagnostic="invalid_executor")
                elif job["task_id"] and item["state"] in ("unsent", "cancelled") and (
                        job["last_sent"] or job["last_generation"] != item["generation"] or job["result_id"]):
                    item.update(retry=False, diagnostic="evidence_changed")
    return item


def _find(db, store, key):
    for job in ledger.rows(db, store.scope):
        if job["event_id"] == key:
            return job
    raise ProjectError("evidence_unavailable", "Select an existing check for this GDD version.")


def _claim(runtime, store, key, retry):
    with store.index.project_transaction(store.name, store.project_id, include_path=True) as (db, project, path):
        artifact_catalog.require_visible(store.index, path)
        job = _find(db, store, key)
        require_grant(store.scope, job)
        if retry is None:
            if job["state"] != "pending" or job["attempt"] or key in runtime.interrupted_evidence:
                return
        else:
            view = summary(db, store.scope, job, runtime.worker_id, runtime.interrupted_evidence)
            if not view.get("retry") and view["diagnostic"] == "invalid_executor":
                raise ProjectError("invalid_executor", "Select the original executor before retrying.")
            if (not view.get("retry") or retry["attempt"] != job["attempt"]
                    or retry["source_id"] != job["source_id"] or retry["version_id"] != job["version_id"]):
                raise ProjectError("operation_conflict", "Recheck the exact attempt before retrying.")
        check_input(db, store.scope, project, job)
        if retry and job["task_id"] and view["state"] in ("unsent", "cancelled"):
            return "resume", dict(name=store.name, project_id=store.project_id, task_id=job["task_id"],
                                  operation_id=job["operation_id"], action="retry_unsent", generation=view["generation"])
        attempt = job["attempt"] + 1
        op = "evidence-" + key + "-" + str(attempt)
        if job["kind"] == "layers":
            return "layers", dict(name=store.name, project_id=store.project_id, operation_id=op,
                                  source_id=job["source_id"], source_revision=job["source_revision"],
                                  base_revision=project["revision"])
        return "native", register_native(db, store, project, job, attempt)


def register_native(db, store, project, job, attempt):
    key = job["event_id"]
    op = "evidence-" + key + "-" + str(attempt)
    initialize(db)
    if job["kind"] == "pillars":
        intent = ExecutionIntent(op, "", project["revision"], None, role=PILLAR_ROLE,
                                 pillar_source=job["source_id"], pillar_event=key)
    else:
        intent = ExecutionIntent(op, "", project["revision"], None, role=MECHANICS_ROLE,
                                 mechanics_source=job["source_id"], mechanics_event=key)
    task = store._insert_task(db, intent, job["executor"], project)
    store._insert_attempt(db, task, intent)
    db.execute("""UPDATE save_evidence SET state='running',task_id=?,operation_id=?,attempt=?,last_sent=0,last_generation=0,
        diagnostic=NULL WHERE workspace_id=? AND project_id=? AND event_id=?""", (task, op, attempt, *store.scope, key))
    return store._record(db, task)


def consume(runtime, store, key, retry=None):
    dispatched = 0

    def evaluating():
        nonlocal dispatched
        dispatched = 1

    try:
        with operation_access.commit():
            if runtime.stop.is_set():
                if retry is not None:
                    raise ProjectError("operation_conflict", "Retry after the service is ready.")
                return
            work = _claim(runtime, store, key, retry)
            if not work:
                return
            kind, request = work
            if kind == "layers":
                from .gdd_focus import check
                from . import delivery_repair
                result = check(runtime, store, request, event=key, on_evaluate=evaluating)
                delivery_repair.advance(runtime, store)
                return result
            if kind == "native":
                return runtime._schedule(store, request, "")
            resumed = runtime._recover(store, request)
            if (not resumed or resumed["status"] != "queued" or resumed["task_id"] != request["task_id"]
                    or resumed["operation_id"] != request["operation_id"]
                    or resumed["run"]["generation"] != request["generation"] + 1):
                raise ProjectError("operation_conflict", "The original assessment was not queued. Check its receipt.")
            return resumed
    except (ProjectError, OSError, ValueError, TimeoutError) as error:
        reason = getattr(error, "code", "assessment_failed")
        # ADR-0035: reservation may expire before the follow-up is claimed.
        # Only pending events without a task can use this marker. Grant, input
        # and attempt checks still run on every explicit retry.
        if retry is None and reason in ("access_expired", "round_ended", "observer_only"):
            runtime.interrupted_evidence[key] = "interrupted"
        elif reason not in ("access_expired", "round_ended", "observer_only", "operation_conflict", "project_changed"):
            with operation_access.commit(), store.index.project_transaction(store.name, store.project_id) as (db, _):
                job = _find(db, store, key)
                require_grant(store.scope, job)
                db.execute("""UPDATE save_evidence SET state='failed',diagnostic=?,attempt=attempt+1,
                    dispatches=dispatches+?
                    WHERE workspace_id=? AND project_id=? AND event_id=? AND state IN ('pending','failed')""",
                    (reason, dispatched, *store.scope, key))
        if retry is not None:
            raise


def retry(runtime, store, body):
    if "confirm_refresh" in body:
        from .mechanism_repeat import refresh
        return refresh(runtime, store, body)
    if "confirm_recheck" in body:
        from .mechanics_revalidation import recheck
        return recheck(runtime, store, body)
    if "confirm_new_extraction" in body:
        from .mechanism_repeat import start
        return start(runtime, store, body)
    _check_request(body, {"name", "project_id", "event_id", "version_id", "source_id", "attempt"})
    if type(body["attempt"]) is not int:
        raise ProjectError("invalid_request", "Use the recorded attempt number.")
    consume(runtime, store, body["event_id"], body)
    return {"event_id": body["event_id"], "project_id": store.project_id}
