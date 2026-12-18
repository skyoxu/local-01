"""AD-10, ADR-0031/32/35. Revalidate a rejected whole-GDD receipt without another extraction."""
from . import artifact_catalog, evidence_runtime, execution_results, execution_runs, mechanics_state
from . import operation_access, save_evidence as ledger
from .execution_intent import _check_request, _json
from .mechanics import MECHANICS_ROLE
from .native import NativeOutcome
from .paths import ProjectError


def eligible(job):
    return (job["kind"] == "mechanics" and job["executor"] in ("opencode","codex") and job["state"] == "failed"
            and job["diagnostic"] == "invalid_mechanics_result" and not job["result_id"] and job["last_sent"]
            and job["rule_hash"] in (ledger.digest(ledger.PREVIOUS_MECHANICS_RULES), ledger.digest(ledger.CADENCE_RULES),
                                     ledger.digest(ledger.TRIGGER_RULES), ledger.digest(ledger.HAN_RULES),
                                     ledger.digest(ledger.ADVISORY_RULES), ledger.digest(ledger.EXCERPT_RULES),
                                     ledger.digest(ledger.FRAGMENT_RULES))
            and job["rule_hash"] != ledger.rules("mechanics"))


def validate(db, project, store, task, request, *, automatic=False):
    job = evidence_runtime.bound(db, store.scope, task)
    run = execution_runs.read(db, store.scope, task)
    keys = ("event_id", "version_id", "source_id", "task_id", "operation_id", "attempt")
    valid = job and (eligible(job) if not automatic else (
        job["kind"] == "mechanics" and job["state"] == "failed" and job["last_sent"]
        and job["diagnostic"] == "invalid_mechanics_result" and not job["result_id"]
        and job["rule_hash"] == ledger.rules("mechanics")))
    if (not valid or any(job[k] != request[k] for k in keys)
            or task["role"] != MECHANICS_ROLE or task["status"] != "invalid_result"
            or task["diagnostic"] != job["diagnostic"] or task["executor"] != job["executor"]
            or not run or run["generation"] != request["generation"] or run["generation"] != job["last_generation"]
            or run["prompt"] or not run["uncertain"] or execution_runs.blocked(run)
            or execution_runs.observe_process(run) in ("active", "unknown")):
        raise ProjectError("operation_conflict", "The rejected result no longer owns this attempt.")
    base = [*store.scope, job["version_id"], "mechanics", job["input_hash"]]
    contract = ledger.rules("mechanics")
    current = dict(job, rule_hash=contract, event_id=ledger.digest([*base, contract]))
    documents = evidence_runtime.check_input(db, store.scope, project, current)
    source = mechanics_state.load(db, store.scope, task["task_id"])
    pin = db.execute("""SELECT event_id,rule_hash FROM executor_mechanics
        WHERE workspace_id=? AND project_id=? AND task_id=?""", (*store.scope, task["task_id"])).fetchone()
    if (job["event_id"] != ledger.digest([*base, job["rule_hash"]]) or source.review or
            tuple(pin) != (job["event_id"], job["rule_hash"]) or source.document != documents[0] or
            (source.source_id, source.revision) != (job["source_id"], job["source_revision"]) or
            any(j["kind"] == "mechanics" and j["event_id"] != job["event_id"]
                for j in ledger.rows(db, store.scope, job["source_id"]))):
        raise ProjectError("evidence_changed", "Recheck the original mechanics source and contract.")
    return job, current, source


def adopt(db, project, path, store, row, request):
    """Archive the original binding and advance the failed event only within the publication transaction."""
    artifact_catalog.require_visible(store.index, path)
    job, current, _ = validate(db, project, store, row, request)
    db.execute("""CREATE TABLE IF NOT EXISTS mechanics_revalidation (
        workspace_id TEXT, project_id TEXT, task_id TEXT, prior_job TEXT, current_event TEXT,
        PRIMARY KEY(workspace_id,project_id,task_id))""")
    db.execute("INSERT INTO mechanics_revalidation VALUES(?,?,?,?,?)",
               (*store.scope, row["task_id"], _json(dict(job)), current["event_id"]))
    for table in ("executor_mechanics", "save_evidence"):
        db.execute(f"""UPDATE {table} SET event_id=?, rule_hash=?
            WHERE workspace_id=? AND project_id=? AND task_id=? AND event_id=?""",
            (current["event_id"], current["rule_hash"], *store.scope, row["task_id"], job["event_id"]))


def recheck(runtime, store, request):
    identity = {"name", "project_id", "task_id", "operation_id", "generation"}
    correction = request.get("confirm_correction") is True
    fields = identity | ({"confirm_correction"} if correction else set())
    _check_request(request, fields | {"event_id", "source_id", "version_id", "attempt", "confirm_recheck"})
    if request["confirm_recheck"] is not True or type(request["attempt"]) is not int:
        raise ProjectError("invalid_request", "Confirm the exact receipt and follow-up review.")
    with runtime.recovery_lock, operation_access.commit():
        access = operation_access.participation()
        if not access or access.rounds.workspace_id != store.workspace_id or runtime.stop.is_set():
            raise ProjectError("access_expired", "An active operator is required.")
        access.check(write=True)
        with store.index.project_observation(store.name, store.project_id) as (db, project, *_):
            job = evidence_runtime._find(db, store, request["event_id"])
            _, current, source = validate(db, project, store, store._task(db, job["task_id"]), request)
            from .mechanics_correction import previous
            plan = previous(db, store.scope, job["task_id"]).get("patch")
        body = {key:request[key] for key in identity}
        task, _ = execution_runs.control(store, dict(body, action="reconcile"), inspect_only=True)
        with execution_results.inspect(store, task) as original:
            if original.difference or not original.payload or original.prompt != "":
                raise ProjectError("evidence_changed", "The original extraction could not be verified.")
            try:
                from .mechanics_patch import merge
                projection = source.project(task, merge(source, plan, original.payload.get("text")))
            except NativeOutcome as error:
                if correction:
                    from .mechanics_correction import schedule
                    pending = schedule(runtime, store, task, request, original.payload.get("text"), error)
                    if pending:
                        return pending
                raise ProjectError("invalid_mechanics_result", "The saved result still fails verification.") from error
            receipt = store.complete(task, projection, recovered=True, recheck=request)
        return dict(project_id=store.project_id, event_id=current["event_id"], task=receipt)
