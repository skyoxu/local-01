"""Stage synthetic review receipts through the normal publication boundary (AD-10, ADR-0032/35)."""

import json

from workbench import evidence_runtime, execution_results, operation_access, save_evidence
from workbench.native_task import NativeTask
from workbench.tests import pillar_fixtures


def isolate(fixture):
    # The fixture owns both service and project index. No automatic external adapter is used.
    service = fixture.server
    service.execution.adapters = {}
    fixture.index.on_publication = None
    token = operation_access._current.set(service.rounds.enter(service.rounds.epoch))
    fixture.addCleanup(operation_access._current.reset, token)


def publish(fixture, source, raw):
    store = fixture.store_for(fixture.opened)
    runtime = fixture.server.execution
    with store.index.project_observation(store.name, store.project_id) as (db, *_):
        jobs = save_evidence.rows(db, store.scope, source["id"])
    event = next(job["event_id"] for job in jobs if job["kind"] == "pillars" and job["state"] == "pending")
    with operation_access.commit():
        _, queued = evidence_runtime._claim(runtime, store, event, None)
    work = NativeTask(store, store.start(queued), "", runtime.stop)
    payload = {"text": json.dumps(raw if raw is not None else pillar_fixtures.fixture_result(mechanic_quote="先支付盐币并翻牌"))}
    with work.directory() as directory:
        work.transition("session_ready", session_id="ses_" + queued["task_id"])
        work.before_send(running=True)
        execution_results.stage(work, directory, payload)
    result = store.load_pillars(work.task).project(work.task, payload["text"])
    store.complete(work.task, result)
    return work.task, result
