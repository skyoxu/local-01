"""AD-6/8/9, ADR-0031/35/48. Paired Windows Edge and isolated synthetic model replies."""

from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Timer
from uuid import uuid4

from workbench import artifact_catalog, brief_progress, interviews
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.gds_registry import GDSRegistry
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service, snapshot
from workbench.tests.test_guide_brief import DATA, envelope, review


def run_sample(stack, server, counts, defer=None, supplement=False):
    calls, briefs = [], {}

    def respond(work, _):
        run = work.workflow
        role = run.workflow.id if run else work.task["role"]
        task = work.task["task_id"]
        calls.append(role)
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + task)
        work.before_send(running=True)
        if work.design_flow:
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                    workflow_id=brief_progress.ID, mode="create", source_id=""))}
        if role == brief_progress.ID:
            data = briefs.setdefault(task, dict(DATA, scope="One room" if not briefs else "Two rooms"))
            if work.prompt == "采纳简报":
                return {"text": envelope(brief_progress.REVIEW, data, "", state="completed", stage_output="")}
            return {"text": envelope(brief_progress.REVIEW, data)}
        if defer and role == "project-chat":
            if defer == "panel":
                assert work.prompt.startswith("只判断访谈答复") and "Still unsure" in work.prompt
                return {"text":"DEFER"}
            assert work.prompt == "Still unsure" and "换组提问" in work.model_prompt
            return {"text":"OK.\n换组提问：Another topic?｜【建议】One turn｜Two turns"}
        if supplement and role == "project-chat" and work.prompt.startswith("请为当前创作问题"):
            assert "Which returning players?" in work.prompt
            return {"text": "【建议】Puzzle veterans｜Casual players"}
        if role == "project-chat" and work.prompt.startswith("只判断访谈答复"):
            assert "Which returning players?" in work.prompt and "Puzzle veterans" in work.prompt and "同意建议" in work.prompt
            return {"text":"ANSWER"}
        if role == "project-chat" and work.prompt == "Focus on returning players":
            context = json.loads(work.model_prompt.rsplit("\n", 1)[1])["requested_child_context"]
            assert context["can_propose"] and context["interview"] and "哪类玩家" in context["question"]
            suffix = "" if supplement else "｜【建议】Puzzle veterans｜Casual players"
            return {"text": "Let's narrow it down.\n更新问题：Which returning players?" + suffix}
        if role == "project-chat":
            return {"text": "A separate design discussion.", "messages": [
                {"type": "idle", "id": "msg_" + work.task["operation_id"], "outcome": "succeeded"}]}
        assert role == interviews.COMMAND
        question, = work.interview["candidates"]
        assert question["sources"][0]["excerpt"] in work.model_prompt
        from workbench.tests.dialogue_fixture import response
        if work.interview["round"] == 2 and not defer:
            prior = json.loads(work.model_prompt.rsplit("\n", 1)[1])[0]["prior_decisions"][0]
            assert prior["decision"] == "Which returning players?" and prior["answer"] == "同意建议"
            assert prior["selection"]["text"] == prior["suggested_answer"] == "Puzzle veterans"
        return response(work, answers=["Learn by exploring", "Start with one guided turn"], recommended=2, finish=work.interview["round"] == 3 and not defer)

    api = server.instance
    server.execution.adapters = {"opencode": respond}
    server.execution.gds = GDSRegistry()
    server.execution.login.status = lambda: {"workspace_id": server.workspace.id, "status": "unknown"}
    project = api.request("POST", PROJECTS_ROUTE, dict(name="Harbor", skip_research=True))["project"]
    scope = dict(name="Harbor", project_id=project["id"])
    ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
    file = server.workspace.path / "pair.html"
    file.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
    foreign = api.request("POST", PROJECTS_ROUTE, dict(name="Clock", skip_research=True))["project"]
    browser = dict(defer=defer, bootstrap=file.as_uri(), project=project["id"], foreign=foreign["id"],
                   profile=str(server.workspace.path / "private" / "isolated-edge"))
    # Pause only the test driver at each boundary. No monitoring endpoint or production state changes.
    if defer:
        run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, input=json.dumps(browser)+"\n",
                             capture_output=True, timeout=85, encoding="utf-8")
        assert not run.returncode, (run.stderr[-1100:], calls)
        state = api.request("POST", interviews.ROUTE, dict(**scope, stage_task=next(iter(briefs))))
        first = state["asked"][0]
        if defer == "complete":
            assert state["status"] == "ended" and not state.get("adoption")
            assert state["asked"] and all(q["status"] == "answered" for q in state["asked"])
            assert len(api.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]) == 1
            return {"status": state["status"], "answers": len(state["asked"]), "revisions": 0}
        if defer == "button":
            assert first["status"] == "answered" and first["answer"] == "Learn by exploring"
            assert calls.count("project-chat") == 0
            return {"answer": first["answer"]}
        assert first["status"] == "deferred" and "answer" not in first, (state["status"], first["status"])
        assert calls.count("project-chat") == 1
        assert state["status"] == "completed" or len(state["asked"]) > 1 and state["asked"][1]["id"] != first["id"]
        return {"status":state["status"], "questions":len(state["asked"])}
    measurements = {}
    with subprocess.Popen(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as run:
        timer = Timer(170, run.kill)
        timer.start()
        try:
            print(json.dumps(browser), file=run.stdin, flush=True)
            for phase in ("empty", "returned", "before", "after", "restart", "reconnected"):
                if run.stdout.readline().strip() != phase:
                    raise AssertionError(phase + " " + run.stderr.read()[-2800:] + str(calls))
                if phase == "restart":
                    assert server.browser_sessions.used(ticket)
                    workspace, port, identity = server.workspace, server.server_port, api.instance_id
                    stack.close()
                    server = stack.enter_context(service(workspace, counts, port))
                    api = server.instance
                    assert identity != api.instance_id and server.server_port == port
                    server.execution.adapters = {"opencode": respond}
                    server.execution.gds = GDSRegistry()
                    ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
                    second_file = workspace.path / "second.html"
                    second_file.write_text(bootstrap_form(api.url, ticket), encoding="utf-8", newline="\n")
                    print(second_file.as_uri(), file=run.stdin, flush=True)
                    continue
                state = snapshot(server, [scope], counts)
                state["counts"]["adapter_requests"] = len(calls)
                state["sessions"] = {}
                for task in briefs:
                    session = api.request("POST", interviews.ROUTE, dict(**scope, stage_task=task))
                    state["sessions"][task] = {k: session[k] for k in ("status", "version", "id", "offer", "round", "asked") if k in session}
                measurements[phase] = state
                print(state["projects"]["Harbor"]["cursor"], file=run.stdin, flush=True)
            stdout, stderr = run.communicate()
            if run.returncode:
                raise AssertionError(stderr[-2800:] + " " + str(calls))
        finally:
            timer.cancel()
            timer.join()
    assert server.browser_sessions.used(ticket)
    view = json.loads(stdout)
    empty, returned, before, after, reconnected = measurements.values()
    assert empty == returned and before == reconnected
    initial, = empty["sessions"].values()
    assert initial["round"] == 1 and initial["asked"][0]["status"] == "awaiting_answer"
    assert initial["asked"][0]["id"] == before["sessions"][next(iter(briefs))]["asked"][0]["id"]
    assert set(before["counts"]) == {"dispatches", "publication_hooks", "result_writes", "adapter_requests"}
    delta = {key: after["counts"][key] - value for key, value in before["counts"].items()}
    assert before == after and not any(delta.values()) and view["restoreRequests"] == 0
    first, second = briefs
    first_state = before["sessions"][first]
    assert first_state["status"] == "paused" and first_state["round"] == 2
    answered, pending = first_state["asked"]
    assert answered["answer"] == "同意建议" and pending["status"] == "awaiting_answer"
    assert answered["decision"] == "Which returning players?"
    assert answered["answer_options"] == dict(answers=["Puzzle veterans", "Casual players"], recommended=1)
    assert answered["selection"]["text"] == "Puzzle veterans"
    assert before["sessions"][second]["status"] == "declined"
    assert before["projects"]["Harbor"]["cursor"] == view["cursor"]
    items = api.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]
    assert len(items) == 3
    originals = {}
    for item in items:
        version = item["version_id"]
        original = api.request("POST", artifact_catalog.READ_ROUTE, dict(**scope, version_id=version))["artifact"]
        if item["publication"] == "manual":
            assert item["parent"]["version_id"] == first_state["offer"]["materials"][0]["version_id"]
            decision = original["markdown"].split("## 访谈决定")[-1]
            assert answered["decision"] in decision and answered["answer_preview"] in decision
            assert "同意建议" in decision and "Puzzle veterans" in decision
            assert not any(x in decision for x in ("Retry hint", "Casual players", "Start with one guided turn"))
            assert original["markdown"].startswith(review(briefs[first]))
        else:
            assert original["markdown"] == review(briefs[item["task_id"]])
        originals[version] = dict(task=item["task_id"], sha256=item["sha256"], parent=item["parent"])
    state = api.request("POST", interviews.ROUTE, dict(**scope, stage_task=first))
    assert state["adoption"]["question_id"] == answered["id"]
    assert state["asked"][1]["answer"] == "Retry hint"
    assert all(counts[key] == len(calls) for key in ("dispatches", "publication_hooks", "result_writes"))
    assert bool(answered.get("question_supplement")) == supplement
    assert calls.count(interviews.COMMAND) == 3 and calls.count("project-chat") == 3 + supplement
    assert len(calls) == 12 + supplement
    return dict(browser=view, originals=originals, adoption=state["adoption"], counts=dict(counts),
                saved_decision=decision, supplement=supplement, selected_index=answered["selection"]["index"],
                controlled_requests=dict(Counter(calls)), same_workspace_new_service=True, reload={**measurements, "delta": delta})


def main(defer=None, supplement=False):
    run = uuid4().hex
    counts = Counter()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="guided-grill-edge-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        with ExitStack() as stack:
            server = stack.enter_context(service(Workspace(root, run, private / "service.json"), counts))
            evidence = run_sample(stack, server, counts, defer, supplement)
    if defer:
        print("PASS Edge: interview", defer, evidence)
        return
    output = ROOT / "logs/local01/workflow-build/checks" / f"8.3-edge-{run}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(run_id=run, story="8.3", finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Windows Edge, pairing, Studio, service, SQLite, installed GDS manifests",
                  controlled="Synthetic projects, isolated login status, synthetic adapter and replies",
                  live_login_tested=False, external_search_requests=0,
                  live_model_requests=0, launcher_tested=False, **evidence)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--supplement", action="store_true", help="Answer immediately after automatic option generation.")
    main(supplement=parser.parse_args().supplement)
