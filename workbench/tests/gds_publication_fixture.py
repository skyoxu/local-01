"""Publish controlled GDD bytes through the real projection, including source identity (AD-6, ADR-0031)."""

import json



def publish_draft(store, task, materials):
    from workbench.tests.test_gds_execution import SyntheticRegistry
    workflow = store.load_workflow(task, SyntheticRegistry())
    if workflow.workflow.id != "gds-gdd" or workflow.mode != "draft":
        raise AssertionError("A fresh GDD draft is required.")
    reply = {"state": "completed", "step": "SKILL.md", "question": "", "choices": [], "records": [],
             "artifacts": [{"name": name, "markdown": text} for name, text in materials]}
    state, result, originals = workflow.parse_result(task, workflow.initial_prompt, json.dumps(reply))
    if state != "completed" or tuple(materials) != originals:
        raise AssertionError("The controlled publication must preserve every supplied original.")
    store.complete(task, result, originals)


DRAFT_BODY = "Core loop: Rotate and test.\nMechanics: Dial speed.\nTarget experience: Mastery.\n"


def publish_brief(store, revision, operation="fixture-brief"):
    from workbench.execution import ExecutionIntent
    from workbench.gds_workflow import WorkflowRequest

    request = WorkflowRequest("gds-create-game-brief", "create", None)
    task, _ = store.register(ExecutionIntent(operation, "Harbor concept", revision, None, request))
    task = store.transition(task, "running", session_id="brief-" + task["task_id"])
    from workbench.tests.test_gds_execution import SyntheticRegistry
    run = store.load_workflow(task, SyntheticRegistry())
    response = dict(state="completed", step="SKILL.md", question="", choices=[], records=[],
                    artifacts=[dict(name="brief.md", markdown="# Harbor\n" + DRAFT_BODY)])
    _, result, materials = run.parse_result(task, run.initial_prompt, json.dumps(response))
    store.complete(task, result, materials)
    return task


def fixture_store(case):
    from workbench.execution import ExecutionStore

    return ExecutionStore(case.index, case.harbor["name"], case.harbor["id"], case.workspace.id,
                          case.workspace.record.parent, "fixture-worker")


def prepare_draft(store, revision=0):
    from workbench.execution import ExecutionIntent
    from workbench.gds_workflow import WorkflowRequest
    from workbench.gds_sources import _source_id

    publish_brief(store, revision)
    request = WorkflowRequest("gds-gdd", "draft", None)
    task, _ = store.register(ExecutionIntent("fixture-gdd", "Draft a dial", revision, None, request))
    task = store.transition(task, "running", session_id="fixture-gdd-session")
    publish_draft(store, task, (("gdd.md", DRAFT_BODY), ("epics.md", "# Epics"), ("decision-log.md", "# Decisions")))
    from workbench.gds_execution_state import candidate_identity
    version = candidate_identity(store.scope, task["task_id"], "fixture-gdd", "gdd.md")
    return _source_id(store.project_id, "generated", version)


def link_brief(store, source):
    """Make an explicit, verified association for a synthetic fixed input via the public reuse contract."""
    from workbench import artifact_catalog, artifact_lineage
    body = dict(name=store.name, project_id=store.project_id)
    items = artifact_catalog.query(store, body, artifact_catalog.LIST_ROUTE)["artifacts"]
    target, = [i for i in items if i.get("design_id") == source["id"]]
    if not any(i["native_name"] == "brief.md" for i in items):
        publish_brief(store, source["revision"])
        items = artifact_catalog.query(store, body, artifact_catalog.LIST_ROUTE)["artifacts"]
    brief, = [i for i in items if i["native_name"] == "brief.md"]
    return artifact_lineage.reuse(store, dict(body, operation_id="fixture-link-" + source["id"], verified=True,
        target=artifact_lineage.reference(target), source=artifact_lineage.reference(brief)))["receipt"]
