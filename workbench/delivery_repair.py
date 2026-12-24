"""One explicitly requested GDD revision and its dependent preflight. ADR-0031/32/35/37."""
from contextlib import ExitStack
import json

from . import edition_scope, artifact_catalog, artifact_revisions, delivery_match, delivery_receipts, delivery_selection
from . import delivery_repair_text, execution_results, execution_runs, gds_sources, operation_access, save_evidence
from .execution_intent import ExecutionIntent, _check_request, _operation
from .execution_schema import initialize
from .native import NativeOutcome
from .paths import ProjectError
from .projects import DEFAULT_EXECUTOR
from .save_evidence import digest

ROLE = "local01-delivery-revision"
SCHEMA = delivery_repair_text.SCHEMA
_TABLE = """CREATE TABLE IF NOT EXISTS delivery_repair (
    seq INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    operation_id TEXT NOT NULL, actor TEXT NOT NULL, generation INTEGER NOT NULL, root_id TEXT NOT NULL,
    task_id TEXT NOT NULL, request_hash TEXT NOT NULL, phase TEXT NOT NULL DEFAULT 'writing',
    version_id TEXT, filename TEXT, note TEXT, reason TEXT, UNIQUE(workspace_id,project_id,operation_id))"""


def _eligible(project, view):
    check = view.get("preflight", {})
    if (not view.get("layers") or "brief" not in view["pins"] or view.get("snapshot_id")
            or view["root"].get("native_name") != "gdd.md" or view["layers"].get("G1") != "pass"
            or check.get("status") in ("passed", "running") or check.get("reconcile")
            or any(s["status"] in ("active", "paused") for s in view.get("issue_interviews", {}).values())
            or json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR) != "opencode"):
        return False
    gaps = view["gaps"]
    repairable = ("mechanic_fact_pending", "prototype_blocked", "core_action_missing")
    facts = any(g["actual"] in repairable for g in gaps)
    for g in gaps:
        if g["location"] in ("G2","G3","G4") and g["actual"] in ("pending","issue"):
            continue
        if g["location"] == "mechanics" and facts and g["actual"] in ("unavailable", *repairable):
            continue
        return False
    return bool(gaps or any(f["finding"] in ("conflict","uncertain") and not f.get("exclusion")
                            for f in check.get("findings", [])))


def _latest(db, scope, view):
    if not view.get("root_id") or not gds_sources._present(db, "delivery_repair"):
        return None
    if edition_scope.scoped():
        return db.execute("""SELECT r.*, t.status, t.diagnostic, t.worker_id, t.base_revision FROM delivery_repair r
            JOIN executor_task t USING (workspace_id,project_id,task_id,operation_id)
            WHERE r.workspace_id=? AND r.project_id=? AND t.role=? AND
            (r.root_id=? OR r.version_id=?) ORDER BY r.seq DESC LIMIT 1""",
            (*scope, ROLE, view["root_id"], view["root_id"])).fetchone()
    return db.execute("""SELECT r.*, t.status, t.diagnostic, t.worker_id, t.base_revision FROM delivery_repair r
        JOIN executor_task t USING (workspace_id,project_id,task_id,operation_id)
        WHERE r.workspace_id=? AND r.project_id=? AND t.role=? AND
        ((r.generation=? AND r.root_id=?) OR (r.generation+1=? AND r.version_id=? AND r.phase='reviewed'))
        ORDER BY r.seq DESC LIMIT 1""", (*scope, ROLE, view["generation"], view["root_id"],
                                         view["generation"], view["root_id"])).fetchone()


def _checks(db, scope, version):
    jobs = {j["kind"]: j["state"] for j in save_evidence.rows(db, scope) if j["version_id"] == version}
    if any(s not in ("completed","pending","running") for s in jobs.values()):
        return "failed"
    if all(jobs.get(k) == "completed" for k in ("mechanics","layers","pillars")):
        return "ready"
    return "waiting"


def attach(db, scope, project, view, worker):
    state = view["repair"] = dict(available=_eligible(project, view), phase="idle")
    row = _latest(db, scope, view)
    if row:
        state.update({k: row[k] for k in ("phase","root_id","version_id","filename","note","reason","task_id")})
        if row["phase"] == "writing" and (row["status"] not in execution_runs.ACTIVE or row["worker_id"] != worker):
            state.update(phase="failed", reason=row["diagnostic"])
        if row["phase"] == "checking" and (row["worker_id"] != worker or row["base_revision"] != project["revision"]
                or _checks(db, scope, row["version_id"]) == "failed"):
            state.update(phase="blocked", reason="evidence")
        if state["phase"] in ("writing","checking"):
            state["available"] = False
    return state


def _view(store, db, project, path):
    artifact_catalog.require_visible(store.index, path)
    current = delivery_selection.current(db, store.scope, project, path)
    return delivery_receipts.project_view(db, store.scope, project, *current, store.worker_id)


def request(runtime, store, body):
    operation_access.check_write()
    _check_request(body, {"name","project_id","operation_id","action","generation","root_id","budget","interview"})
    if (body["budget"] is not True or body["interview"] != "skip" or type(body["generation"]) is not int
            or body["action"] != "revise" or runtime.stop.is_set()):
        raise ProjectError("invalid_request", "Confirm one revision and its dependent review.")
    scope, operation, actor = store.scope, _operation(body), delivery_receipts._actor()
    with operation_access.commit(), store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        initialize(db)
        db.execute(_TABLE)
        view = _view(store, db, project, path)
        state = attach(db, scope, project, view, store.worker_id)
        prior = db.execute("SELECT * FROM delivery_repair WHERE workspace_id=? AND project_id=? AND operation_id=?",
                           (*scope, operation)).fetchone()
        if prior:
            if prior["request_hash"] != digest(body) or prior["actor"] != actor:
                raise ProjectError("operation_conflict", "This operation belongs to another revision.")
            return state
        if (view["generation"] != body["generation"] or view["root_id"] != body["root_id"]
                or not state["available"]):
            delivery_selection._changed()
        if db.execute("SELECT 1 FROM executor_attempt WHERE workspace_id=? AND project_id=? AND operation_id=?",
                      (*scope, operation)).fetchone():
            raise ProjectError("operation_conflict", "Use a separate revision operation.")
        pin = digest(delivery_repair_text.prompt(db, scope, project, view)[0])
        intent = ExecutionIntent(operation, pin, project["revision"], None, role=ROLE)
        key = store._insert_task(db, intent, "opencode", project)
        store._insert_attempt(db, key, intent)
        db.execute("""INSERT INTO delivery_repair(workspace_id,project_id,operation_id,actor,generation,root_id,
                      task_id,request_hash) VALUES(?,?,?,?,?,?,?,?)""",
                   (*scope, operation, actor, view["generation"], view["root_id"], key, digest(body)))
        task = store._record(db, key)
    runtime._schedule(store, task, pin)
    return dict(phase="writing", task_id=key)


def validate(store, db, project, path, row, run):
    from . import inspection_suggestion
    suggestion = inspection_suggestion.validate(store,db,project,path,row,run)
    if suggestion:
        return suggestion
    scope = store.scope
    view = _view(store, db, project, path)
    owner = _latest(db, scope, view)
    if (not owner or owner["task_id"] != row["task_id"] or owner["operation_id"] != row["operation_id"]
            or owner["worker_id"] != store.worker_id or owner["actor"] != delivery_receipts._actor()
            or owner["base_revision"] != project["revision"] or owner["phase"] != "writing" or run["generation"]
            or row["executor"] != "opencode" or not _eligible(project, view)):
        raise NativeOutcome("paused", "evidence_changed")
    text, item = delivery_repair_text.prompt(db, scope, project, view)
    if digest(text) != run["prompt"]:
        raise NativeOutcome("paused", "evidence_changed")
    return text, item, view["layers"]


def model_prompt(work):
    store = work.store
    with store.index.project_observation(store.name, store.project_id) as (db, project, path, _):
        row = store._owned_attempt(db, work.task)
        return validate(store, db, project, path, row, execution_runs.read(db, store.scope, row))[0]


def publish(work, result):
    store = work.store
    with operation_access.commit(), store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        row = store._owned_attempt(db, work.task)
        run = execution_runs.read(db, store.scope, row)
        execution_results.permit_publication(db, store.scope, row, run, recovered=work.recovered)
        staged = db.execute("""SELECT digest, published FROM executor_result_write WHERE workspace_id=? AND project_id=?
            AND task_id=? AND operation_id=? AND generation=0""", (*store.scope, row["task_id"], row["operation_id"])).fetchone()
        if (not run["uncertain"] or execution_runs.blocked(run) or not row["session_id"] or not staged
                or row["session_id"] != work.task["session_id"] or row["status"] not in ("running","paused")
                or staged["published"] or staged["digest"] != digest(result)):
            raise NativeOutcome("invalid_result", "repair_invalid")
        _, item, layers = validate(store, db, project, path, row, run)
        if layers is None:
            from . import inspection_suggestion
            inspection_suggestion.publish(db,store.scope,row,result,item)
            execution_results.publish(db,store.scope,row,run)
            store._update(db,row["task_id"],status="completed",diagnostic=None)
            store._record(db,row["task_id"])
            return
        candidate, note = delivery_repair_text.apply(result.get("text"), item["markdown"], path, layers)
        draft = {}
        if candidate:
            body = dict(artifact_revisions._ref(item), operation_id="repair-"+row["task_id"], markdown=candidate)
            draft = artifact_revisions.append_revision(db, store.scope, project, body, repairing=True)["artifact"]
        db.execute("""UPDATE delivery_repair SET phase=?,version_id=?,filename=?,note=?
            WHERE workspace_id=? AND project_id=? AND task_id=?""",
            ("checking" if draft else "question", draft.get("version_id"), draft.get("filename"), note,
             *store.scope, row["task_id"]))
        execution_results.publish(db, store.scope, row, run)
        store._update(db, row["task_id"], status="completed", diagnostic=None)
        store._record(db, row["task_id"])


def _advance(runtime, store):
    scope = store.scope
    with operation_access.commit(), ExitStack() as pins, store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        state = delivery_selection.active(db, scope)
        row = _latest(db, scope, state)
        if (not row or row["phase"] != "checking" or row["worker_id"] != store.worker_id
                or row["actor"] != delivery_receipts._actor() or row["base_revision"] != project["revision"]
                or runtime.stop.is_set()):
            return
        version, key = row["version_id"], row["task_id"]
        progress = _checks(db, scope, version)
        if progress == "waiting":
            return
        if edition_scope.scoped():
            if state["root_id"] != version:
                return
            items, _ = artifact_revisions.history(db, scope, project)
            if (items[version].get("parent") or {}).get("version_id") != row["root_id"]:
                return
            from .design_drafts import brief_lineage
            expected = (brief_lineage(db, scope, items, items.get(row["root_id"])) or {}).get("version_id")
        else:
            original = _view(store, db, project, path)
            if not _eligible(project, original):
                progress = "blocked"
            expected = state["pins"].get("brief", {}).get("id")
        stage = delivery_match.stage_map(db, scope, project, version).get(version, "missing")
        new, _ = delivery_match.evaluate(db, scope, project, path, version, {}, match=True)
        reason = stage
        if progress != "ready":
            reason = "evidence"
        elif not expected or new["pins"].get("brief", {}).get("id") != expected:
            reason = "brief"
        if reason:
            db.execute("UPDATE delivery_repair SET phase='blocked',reason=? WHERE seq=?", (reason,row["seq"]))
            return
        generation = state["generation"] if edition_scope.scoped() else delivery_selection.record(
            db, scope, state, "select-"+key, digest([key, version]), new)
        db.execute("UPDATE delivery_repair SET phase='reviewed' WHERE seq=?", (row["seq"],))
        if not new["eligible"]:
            return
        view, _, plan = delivery_receipts._load(db, scope, project, path, pins)
        if not plan:
            return
        body = dict(name=store.name, project_id=store.project_id, action="review", budget=True, interview="skip",
                    generation=generation, combination_id=view["combination_id"], operation_id="review-"+key)
        task = delivery_receipts._reserve(store, db, scope, project, body, view, plan)
        if task:
            prompt = execution_runs.read(db, scope, task)["prompt"]
    if task:
        runtime._schedule(store, task, prompt)


def advance(runtime, store):
    """Only evidence completions can continue the original request. Reading the dialog never dispatches."""
    try:
        with store.index.project_observation(store.name, store.project_id) as (db, _, _, _key):
            if not gds_sources._present(db, "delivery_repair"):
                return
            latest = _latest(db, store.scope, delivery_selection.active(db, store.scope))
            if not latest or latest["phase"] != "checking":
                return
        _advance(runtime, store)
    except (ProjectError, ValueError, OSError, TimeoutError):
        # The revision is already durable. Never fail a completed evidence job or retry a provider.
        return
