"""Real paired Studio and CLI. Only synthetic native turns and login status (AD-8, ADR-0035)."""

from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog, execution_runs
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.mechanics import MECHANICS_ROLE
from workbench.gdd_focus import ROLE as FOCUS_ROLE
from workbench.native import NativeOutcome
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service
from workbench.tests.artifact_catalog_edge import until


def controlled(sends, entered, lock):
    def run(work, directory):
        # ADR-0036. Saved GDDs can schedule both extraction and independent focus work.
        if work.task["role"] in (MECHANICS_ROLE, FOCUS_ROLE):
            raise NativeOutcome("unavailable", "executor_not_installed")
        key = work.store.name
        generation = work.task["run"]["generation"]
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        entered[key].append((work.task["operation_id"], generation, work.prompt))
        if key.endswith("Before") and not generation:
            if not work.stop.wait(50):
                raise AssertionError("Missing explicit pre-dispatch stop")
            work.check_stop()
        work.before_send(running=True)
        # This call, not the uncertain flag, is the boundary of the controlled native service.
        return respond(key, work)

    def respond(key, work):
        with lock:
            sends[key].append(dict(task=work.task["task_id"], operation=work.task["operation_id"],
                                   revision=work.task["base_revision"], session=work.task["session_id"],
                                   generation=work.task["run"]["generation"]))
        if key == "ChatAfter":
            work.reply_delta("Streaming")
            for _ in range(250):
                if work.stop.wait(.2):
                    break
                work.reply_delta(" .")
            assert work.stop.is_set(), "Missing keyboard stop during preview"
        elif key.endswith("After") and not work.stop.wait(50):
            raise AssertionError("Missing explicit post-dispatch stop")
        if work.workflow:
            return {"text": json.dumps(dict(state="awaiting_answer", step=work.workflow.steps[0],
                                            choices=["C"], question="Confirm public scope?",
                                            proposed_topic=work.workflow.initial_prompt,
                                            stage_output="## Game Domain Research Scope Confirmation\nHarbor games.",
                                            artifacts=[], records=[], citations=[]))}
        return {"text": "Verified late reply " + key}
    return run


def stop_probe(sends, samples, lock):
    save_stop = execution_runs._save_stop

    def sample(store, connection, row, saved):
        # Capture actual calls before the production stop transaction records its checkpoint.
        with lock:
            address = (row["project_id"], row["task_id"], row["operation_id"], saved["generation"])
            assert address not in samples
            samples[address] = list(sends[store.name])
        return save_stop(store, connection, row, saved)
    return patch.object(execution_runs, "_save_stop", sample)


def verify(server, result, sends, entered, samples):
    key = result["name"]
    before = key.endswith("Before")
    with server.project_index().project_observation(key, result["project"]) as (db, project, *_):
        target = (result["task"],)
        siblings = db.execute("SELECT role FROM executor_task WHERE task_id<>?", target).fetchall()
        assert all(key == "ChatAfter" and item["role"] in (MECHANICS_ROLE, FOCUS_ROLE) for item in siblings), [i["role"] for i in siblings]
        row, = db.execute("SELECT * FROM executor_task WHERE task_id=?", target).fetchall()
        run, = db.execute("SELECT * FROM executor_run WHERE task_id=?", target).fetchall()
        write, = db.execute("SELECT * FROM executor_result_write WHERE task_id=?", target).fetchall()
        events = db.execute("SELECT cursor, task FROM executor_event WHERE task_id=? ORDER BY cursor", target).fetchall()
        observed = [json.loads(event["task"]) for event in events]
        operation = row["operation_id"]
        for task in observed:
            for field in ("task_id", "operation_id", "workspace_id", "project_id", "base_revision", "executor"):
                assert row[field] == task[field], field
            assert task["session_id"] in (None, row["session_id"])
        assert [(item["operation"], item["generation"]) for item in sends[key]] == [(operation, int(before))]
        assert entered[key] == [(operation, generation, run["prompt"]) for generation in range(int(before) + 1)]
        assert write["published"] == 1 and write["operation_id"] == operation and write["generation"] == int(before)
        assert write["task_id"] == row["task_id"] == run["task_id"] == sends[key][0]["task"]
        assert result["session"] == sends[key][0]["session"] == row["session_id"]
        assert result["revision"] == row["base_revision"] == sends[key][0]["revision"]
        assert result["operation"] == operation == run["operation_id"]
        assert result["task"] == row["task_id"] and result["status"] == row["status"]
        assert events[-1]["cursor"] == result["finalCursor"]
        assert result["stoppedCursor"] < result["finalCursor"]
        assert [t["status"] for t in observed].count(result["status"]) == 1
        states = [t["diagnostic"] for t in observed if t["status"] == "paused"]
        assert states == ["dispatch_not_sent" if before else "stopped_outcome_unknown"]
        for name, expected in (("initialCursor", "session_ready" if before else "running"),
                               ("stoppedCursor", "paused"), ("finalCursor", result["status"])):
            assert json.loads(next(e["task"] for e in events if e["cursor"] == result[name]))["status"] == expected
        captured = samples.pop((row["project_id"], row["task_id"], operation, 0))
        assert captured == ([] if before else sends[key])
        if key == "ChatAfter":
            assert result["preview"]["after"] > result["preview"]["before"] > 0 and result["preview"]["focus"]
            assert project["revision"] == 2 and row["base_revision"] == 1
            turn, = db.execute("SELECT * FROM project_chat_turn")
            assert turn["operation_id"] == operation and turn["task_id"] == row["task_id"]
            assert turn["reply"] == "Verified late reply ChatAfter"
            scope = row["workspace_id"], row["project_id"]
            original, selected = result["versions"]
            assert original["version"] != selected["version"] and selected["parent"] == original["design"]
            for revision, record in enumerate(result["versions"], 1):
                items, rejected = artifact_catalog.originals(db, scope, project, record["version"])
                assert len(items) == 2 and not rejected
                item = items[record["version"]]
                assert item["base_revision"] == revision and item["design_id"] == record["design"]
                assert item["sha256"] == record["digest"] and item["source_id"] == record["parent"]
                assert item["markdown"] == f"# Harbor puzzle\nGate opens at tide {revision}."
            assert result["selectedAfterReplay"] == selected["version"]
        result.update(native_sends_before_stop=len(captured), native_sends_after_recovery=len(sends[key]),
                      generations=[t[1] for t in entered[key]], dispatches=sends[key], publications=write["published"],
                      recorded_states=[task["status"] for task in observed])


def main(keys=("ChatBefore", "ChatAfter", "ResearchBefore", "ResearchAfter")):
    run_id = uuid4().hex
    sends, entered = ({key: [] for key in keys} for _ in range(2))
    counts = Counter()
    samples, lock = {}, Lock()
    with TemporaryDirectory(dir=ROOT / "logs", prefix="reconcile-edge-") as tmp:
        root = Path(tmp).resolve()
        with patch.dict(os.environ, {"LOCALAPPDATA": str(root)}):
            workspace = Workspace.select(root)
        with workspace.claim() as acquired, service(workspace, counts) as server, stop_probe(sends, samples, lock):
            assert acquired
            workspace.publish(server.instance)
            assert workspace.find_instance() == server.instance
            server.execution.adapters = {"opencode": controlled(sends, entered, lock)}
            projects = [server.instance.request("POST", PROJECTS_ROUTE, {"name": key, "start_research": True})
                        ["project"]["id"] for key in keys]
            ticket = server.instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
            form = root / "pair.html"
            form.write_text(bootstrap_form(server.instance.url, ticket), encoding="utf-8", newline="\n")
            sample = dict(workspace=str(root), python=sys.executable, bootstrap=form.as_uri(),
                          projects=dict(zip(keys, projects)))
            run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                 input=json.dumps(sample), capture_output=True, timeout=145, encoding="utf-8")
            if run.returncode:
                raise AssertionError(run.stderr[-2300:])
            assert server.browser_sessions.used(ticket)
            report = json.loads(run.stdout)
            until(lambda: not server.execution.running)
            assert [row["name"] for row in report] == list(keys)
            for result in report:
                verify(server, result, sends, entered, samples)
            assert not samples
            assert counts["result_writes"] == len(keys)
    output = ROOT / "logs/local01/workflow-build/checks" / f"7.3-edge-{run_id}.json"
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(dict(run_id=run_id, story="7.3", finished_utc=datetime.now(timezone.utc).isoformat(),
                                      real="Windows, Edge, launcher ticket pairing, Studio, service, CLI, SQLite",
                                      controlled="Synthetic projects, native replies, stop timing and login status",
                                      real_model_requests=0, counts=dict(counts), results=report), indent=2) + "\n",
                      encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
