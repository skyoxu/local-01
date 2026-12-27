"""Manual preflight attempts, reusable receipts and current clearance (AD-7/8/11, ADR-0031/32/34/35)."""

from contextlib import ExitStack
from datetime import datetime, timezone
import json

from . import artifact_catalog, delivery_preflight as review, delivery_selection, delivery_semantics as semantic
from . import execution_results, execution_runs, gds_sources, operation_access, request_policy
from .execution_intent import ExecutionIntent, _check_request, _json, _operation
from .execution_schema import initialize
from .native import NativeOutcome
from .operation_rounds import LOCAL
from .paths import ProjectError
from .projects import DEFAULT_EXECUTOR
from .save_evidence import digest


_TABLE = """CREATE TABLE IF NOT EXISTS delivery_preflight (
    sequence INTEGER PRIMARY KEY, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
    operation_id TEXT NOT NULL, payload TEXT NOT NULL, checksum TEXT NOT NULL,
    UNIQUE(workspace_id, project_id, operation_id))"""


def _actor():
    access = operation_access.participation()
    if not access:
        raise ProjectError("observer_only", "Preflight requires the current operator.")
    # Keep request replay and reconciliation bound to the actual participant.
    return digest([access.epoch, access.subject])


def _records(db, scope):
    if not gds_sources._present(db, "delivery_preflight"):
        return []
    rows = []
    for op, payload, checksum in db.execute("""SELECT operation_id,payload,checksum FROM delivery_preflight
            WHERE workspace_id=? AND project_id=? ORDER BY sequence""", scope):
        if checksum != digest([scope, op, payload]):
            raise ProjectError("delivery_unverified", "Check the recorded preflight evidence.")
        rows.append(dict(json.loads(payload), operation=op))
    return rows


def _record(db, scope, op, data):
    payload = _json(data)
    db.execute(_TABLE)
    db.execute("INSERT INTO delivery_preflight(workspace_id,project_id,operation_id,payload,checksum) VALUES(?,?,?,?,?)",
               (*scope, op, payload, digest([scope, op, payload])))


def _result(db, scope, row):
    if not row.get("task"):
        return None
    return db.execute("""SELECT t.status,t.diagnostic,t.worker_id,t.session_id,r.uncertain,w.published,w.digest,
            p.result_id,p.payload FROM executor_task t JOIN executor_run r USING(workspace_id,project_id,task_id,operation_id)
            LEFT JOIN executor_result_write w USING(workspace_id,project_id,task_id,operation_id,generation)
            LEFT JOIN executor_parent_result p USING(workspace_id,project_id,task_id)
            WHERE t.workspace_id=? AND t.project_id=? AND t.task_id=? AND t.operation_id=? AND t.role=?
            AND r.generation=0 AND t.executor='opencode'""", (*scope, row["task"], row["operation"], review.ROLE)).fetchone()


def _available(db, scope, plan, rows, worker=None):
    cache, pending, conflicts = {}, None, {}
    for row in rows:
        if not set(row.get("keys", ())).intersection(plan["pairs"]):
            continue
        result = _result(db, scope, row)
        if not result:
            raise ProjectError("delivery_unverified", "Check the original preflight attempt.")
        state = result["status"]
        if state in execution_runs.ACTIVE or (state == "paused" and result["uncertain"]):
            if worker and worker != result["worker_id"] and not result["uncertain"]:
                continue
            pending = row
        if state != "completed":
            continue
        receipt = json.loads(result["payload"] or "{}")
        identity = receipt.pop("result_id", None)
        if (not result["published"] or not result["uncertain"] or result["digest"] != receipt.get("digest")
                or not result["session_id"] or result["session_id"] != receipt.get("session")
                or identity != digest([scope, row, receipt]) or identity != result["result_id"]):
            raise ProjectError("delivery_unverified", "Recheck the preflight receipt and session.")
        for key, items in receipt["checks"].items():
            if key not in plan["pairs"]:
                continue
            # A partial verdict may contain a grounded dispute alongside an unknown.
            # Completion of the remaining coverage cannot withdraw that dispute.
            for item in items:
                if item["finding"] == "conflict":
                    conflicts.setdefault(key, {})[digest(item)] = item
            if not any(i["finding"] == "uncertain" for i in items):
                cache[key] = (identity, items)
    return cache, pending, conflicts


def _findings(plan, cache):
    for key, (_, group) in cache.items():
        for item in group:
            yield dict(item, id=digest(item), **{side: semantic.source(plan, key, side, item[side])
                                                for side in ("left", "right")})


def _same(row, view, plan):
    # A remote arrival must not invalidate an existing local clearance or change its author.
    access = operation_access.participation()
    if not access:
        raise ProjectError("observer_only", "Preflight requires a current session.")
    authors = {LOCAL, access.rounds.operator} - {None}
    return (row["generation"] == view["generation"] and row["fingerprint"] == plan["fingerprint"]
            and any(row["actor"] == digest([access.epoch, author]) for author in authors))


def local_failure(issues):
    return dict(status="incomplete", reason="local", issues=issues, pairs=0, covered=0, findings=[])


def summary(db, scope, view, plan, *, worker=None):
    if not plan:
        return local_failure(review.locations(view))
    rows = _records(db, scope)
    cache, pending, conflicts = _available(db, scope, plan, rows, worker)
    current = [row for row in rows if "joined" not in row and _same(row, view, plan)]
    info = dict(status="ready", pairs=len(plan["pairs"]), covered=len(cache), findings=[])
    if pending and not _same(pending, view, plan):
        original = _result(db, scope, pending)
        busy = original["status"] in execution_runs.ACTIVE and (not worker or original["worker_id"] == worker)
        return dict(info, status="running" if busy else "incomplete", reason="pending_receipt",
                    reconcile=not busy, operation_id=pending["operation"], task_id=pending["task"])
    if not current:
        return info
    last = current[-1]
    info.update(operation_id=last["operation"], requested=len(last.get("keys", [])),
                reused=len(last.get("used", {})))
    if last.get("reason"):
        return dict(info, status="incomplete", reason=last["reason"])
    result = _result(db, scope, last)
    if result and result["status"] != "completed":
        busy = result["status"] in execution_runs.ACTIVE
        if busy and (not worker or result["worker_id"] == worker):
            return dict(info, status="running")
        return dict(info, status="incomplete", reason=result["diagnostic"] or "interrupted",
                    reconcile=bool(pending), task_id=last["task"])
    exclusions = {r["exclude"]["id"]: r["exclude"] for r in current if "exclude" in r}
    findings = list(_findings(plan, {k: ("", group.values()) for k, group in conflicts.items()}))
    findings.extend(i for i in _findings(plan, cache) if i["finding"] != "conflict"
                    and not (i["finding"] == "consistent" and i["pair"] in conflicts))
    # Preserve both citations for undecidable checks, but never treat them as cached clearance.
    if result:
        raw = json.loads(result["payload"])["checks"]
        unresolved = {k: ("", group) for k, group in raw.items() if k not in cache}
        findings.extend(i for i in _findings(plan, unresolved) if i["finding"] != "conflict")
    for finding in findings:
        if finding["id"] in exclusions:
            finding["exclusion"] = exclusions[finding["id"]]
    info.update(findings=findings)
    if review.local_path(info):
        return local_failure([review._issue(view["root"], "review", "local_absolute_path")])
    if last.get("exclude"):
        return dict(info, status="incomplete", reason="recheck")
    if len(cache) != len(plan["pairs"]):
        return dict(info, status="incomplete", reason="uncertain")
    if any(i["finding"] == "conflict" and "exclusion" not in i for i in findings):
        return dict(info, status="conflict")
    receipt = digest([scope, view["combination_id"], last, exclusions, conflicts, sorted((k,v[0]) for k,v in cache.items())])
    return dict(info, status="passed", review_id=receipt)


def _load(db, scope, project, path, pins):
    view, composition = delivery_selection.current(db, scope, project, path, material_pins=pins)
    issues, plan = review.inspect(db, scope, project, view, composition)
    return view, issues, plan


def project_view(db, scope, project, view, composition, worker=None):
    if view["eligible"]:
        issues, plan = review.inspect(db, scope, project, view, composition)
        view["preflight"] = (summary(db, scope, view, plan, worker=worker) if plan else
                             local_failure(issues))
    else:
        view["preflight"] = local_failure(review.locations(view))
    from .delivery_grill import attach
    from . import delivery_owner
    attach(db, scope, project, view, worker)
    if worker:
        delivery_owner.attach(db, scope, view, composition)
    return view


def require_passed(db, scope, project, path, generation, combination_id, review_id, *, material_pins=None):
    operation_access.check_write()
    view, issues, plan = _load(db, scope, project, path, material_pins)
    if type(generation) is not int or generation != view["generation"] or combination_id != view.get("combination_id"):
        delivery_selection._changed()
    state = summary(db, scope, view, plan)
    if issues or state["status"] != "passed" or state["review_id"] != review_id:
        raise ProjectError("delivery_preflight_required", "Review this exact combination first.")
    return state


def _reserve(store, db, scope, project, body, view, plan):
    operation = _operation(body)
    rows = _records(db, scope)
    previous = next((r for r in rows if r["operation"] == operation), None)
    if previous:
        if previous["request"] != digest(body) or previous["actor"] != _actor():
            raise ProjectError("operation_conflict", "This operation already belongs to another review.")
        return None
    data = dict(actor=_actor(), generation=view["generation"], fingerprint=plan["fingerprint"], request=digest(body),
                recorded=datetime.now(timezone.utc).isoformat())
    from .delivery_owner import versions
    data.update(sections=plan["sections"], versions=versions(view))
    cache, pending, _ = _available(db, scope, plan, rows, store.worker_id)
    missing = sorted(plan["pairs"].keys() - cache.keys())
    task = None
    if body["action"] == "exclude":
        state = summary(db, scope, view, plan)
        if state["status"] not in ("conflict", "incomplete") or not state["findings"]:
            delivery_selection._changed()
        data.update(exclude=semantic.exclusion(body, state["findings"]))
    elif pending:
        _record(db, scope, operation, dict(data, joined=pending["operation"]))
        return None
    elif missing and body["budget"] is not True:
        data.update(reason="budget")
    elif missing and json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR) != "opencode":
        data.update(reason="opencode_required")
    else:
        data["used"] = {k: cached[0] for k, cached in cache.items()}
        if missing:
            prompt = semantic.prompt(plan, missing)
            if len(prompt.encode()) > semantic.MAX_INPUT:
                data.update(reason="coverage")
            elif request_policy.restricted(prompt):
                data.update(reason="restricted_request")
            else:
                initialize(db)
                # Like other structured tasks, keep the generic execution input short and reconstruct
                # private passages from the verified selection. Recovery checks an 8 KiB input file.
                intent = ExecutionIntent(operation, digest(prompt), project["revision"], None, role=review.ROLE)
                if db.execute("SELECT 1 FROM executor_attempt WHERE workspace_id=? AND project_id=? AND operation_id=?",
                              (*scope, operation)).fetchone():
                    raise ProjectError("operation_conflict", "Choose a new preflight operation.")
                key = store._insert_task(db, intent, "opencode", project)
                store._insert_attempt(db, key, intent)
                task = store._record(db, key)
                data.update(task=key, keys=missing, calls=1, input=digest(prompt))
    _record(db, scope, operation, data)
    return task


def request(runtime, store, body):
    if body.get("action") in ("suggest","suggest_status","suggest_pair"):
        from . import inspection_suggestion
        return inspection_suggestion.request(runtime,store,body)
    if body.get("action") == "revise":
        from . import delivery_repair
        return delivery_repair.request(runtime, store, body)
    operation_access.check_write()
    fields = {"name","project_id","action","generation","combination_id","operation_id"}
    if body.get("action") == "review" and type(body.get("budget")) is bool and body.get("interview", "skip") in ("skip","returned"):
        _check_request(body, fields | {"budget"}, {"interview"})
    elif body.get("action") == "exclude":
        _check_request(body, fields | {"id","side","quote","reason"}, {"offset"})
    else:
        raise ProjectError("invalid_request", "Explicitly confirm the review allowance.")
    scope = store.scope
    with operation_access.commit(), ExitStack() as pins, store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        artifact_catalog.require_visible(store.index, path)
        view, issues, plan = _load(db, scope, project, path, pins)
        if not plan:
            return local_failure(issues)
        if (type(body["generation"]) is not int or view["generation"] != body["generation"]
                or view["combination_id"] != body["combination_id"]):
            delivery_selection._changed()
        task = _reserve(store, db, scope, project, body, view, plan)
        if task:
            prompt = execution_runs.read(db, scope, task)["prompt"]
        result = summary(db, scope, view, plan, worker=store.worker_id)
    if task:
        runtime._schedule(store, task, prompt)
    return result


def _validate(store, db, project, path, row, run, pins, *, recovering=False):
    scope = store.scope
    artifact_catalog.require_visible(store.index, path)
    item = next((r for r in _records(db, scope) if r.get("task") == row["task_id"]), None)
    if recovering and item:
        # ADR-0055: recover the original verified owner from the sealed root,
        # never from a new caller selection. The complete plan must still match.
        from . import artifact_revisions, edition_scope
        items, _ = artifact_revisions.history(db, scope, project)
        root = item.get("sections", {}).get("root")
        owner = items.get(root, {}).get("thread_id")
        if owner:
            pins.enter_context(edition_scope.bind(owner))
            if edition_scope.current(db, scope, items=items)["gdd"] != root:
                raise NativeOutcome("invalid_result", "delivery_changed")
    view, issues, plan = _load(db, scope, project, path, pins)
    # A verified staged reply can return to the original operation after a selection
    # round trip. Its original generation never becomes the current generation.
    # Explicit recovery may verify the original staged evidence under the current
    # operator's lock. It never adopts the old actor's review, exclusions or authority.
    actor = _actor()
    if recovering:
        operation_access.check_write()
    if (not item or issues or (not recovering and item["actor"] != actor) or item["fingerprint"] != plan["fingerprint"]
            or (not recovering and item["generation"] != view["generation"])
            or row["operation_id"] != item["operation"]
            or row["executor"] != "opencode" or json.loads(project["options"]).get("executor", DEFAULT_EXECUTOR) != "opencode"
            or item["calls"] != 1 or run["generation"] or run["prompt"] != item["input"]
            or digest(semantic.prompt(plan, item["keys"])) != item["input"]):
        raise NativeOutcome("invalid_result", "delivery_changed")
    return item, plan


def model_prompt(work):
    store = work.store
    with work.dispatch_permission(), ExitStack() as pins, store.index.project_observation(
            store.name, store.project_id) as (db, project, path, _):
        row = store._owned_attempt(db, work.task)
        run = execution_runs.read(db, store.scope, row)
        item, plan = _validate(store, db, project, path, row, run, pins)
        if work.prompt != item["input"]:
            raise NativeOutcome("invalid_result", "delivery_changed")
        return semantic.prompt(plan, item["keys"])


def before_send(store, db, project, path, row, saved, pins):
    if not saved or saved["uncertain"]:
        raise NativeOutcome("paused", "outcome_unknown")
    _validate(store, db, project, path, row, saved, pins)


def publish(work, result):
    store = work.store
    scope = store.scope
    with operation_access.commit(), ExitStack() as pins, store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        row = store._owned_attempt(db, work.task)
        run = execution_runs.read(db, scope, row)
        execution_results.permit_publication(db, scope, row, run, recovered=work.recovered)
        if (not run["uncertain"] or execution_runs.blocked(run) or not row["session_id"]
                or row["session_id"] != work.task["session_id"] or row["status"] not in ("running","paused")):
            raise NativeOutcome("invalid_result", "preflight_unverified")
        item, plan = _validate(store, db, project, path, row, run, pins, recovering=work.recovered)
        staged = _result(db, scope, item)
        if staged["digest"] != digest(result) or staged["published"]:
            raise NativeOutcome("invalid_result", "preflight_unverified")
        checks = semantic.parse(result.get("text"), plan, item["keys"])
        receipt = dict(digest=staged["digest"], session=row["session_id"], checks=checks, base_revision=row["base_revision"],
                       current_revision=True, records=[], record_count=0)
        if work.recovered:
            receipt["reconciled_by"] = _actor()
        receipt["result_id"] = digest([scope, item, receipt])
        execution_results.publish(db, scope, row, run)
        store._complete(db, row["task_id"], receipt)
