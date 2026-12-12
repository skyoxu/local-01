"""Exercise interview caps through the real runtime using marked adapter fixtures (ADR-0031)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
from types import SimpleNamespace
import unittest
from uuid import uuid4

from workbench.execution import PARENT_RESULT_ROUTE
from workbench.execution_runtime import ExecutionRuntime
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interviews import COMMAND, NEXT_ROUTE, request
from workbench.pillars import PILLAR_ROUTE
from workbench.tests.pillar_fixtures import GDD, fixture_result
from workbench.tests.test_mechanics import GDD as MECHANICS_GDD, native_result as mechanic_fixture
from workbench.projects import ProjectIndex


def design(number):
    rows = [
        "# Inventory GDD", "", "The player decides whether to accept a reward.", "", "## RT",
        "| route | id | role | condition | action | initial state | expected branch |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        "| Rewards | take | branch | capacity >= 0 | Store reward | | |",
    ]
    rows.extend(f"| Rewards | review-{index} | branch | capacity = {index} | Confirm reward {index} | | |"
                for index in range(number))
    rows.extend(["| Rewards | reject | default | otherwise | Reject offer | | |",
                 "| Rewards | check | scenario | | | capacity=0 | take |",
                 "| Rewards | negative | scenario | | | capacity=-1 | reject |", ""])
    return "\n".join(rows)



class InterviewCase(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(
            dir=Path(__file__).resolve().parents[2] / "logs", prefix="test-interview-rounds-",
        )))
        self.index = ProjectIndex(root / "projects", "interview-fixture")
        self.calls = []
        self.prompts = []
        self.reply_invalid = False
        self.fixture_limit = None
        self.pillar_fixture = fixture_result
        self.reply_empty = False
        self.fixture_started = Event()
        self.fixture_release = None
        (root / "private").mkdir()
        workspace = SimpleNamespace(id=self.index.workspace_id, record=root / "private" / "instance.json")
        self.runtime = ExecutionRuntime(workspace, "test-fixture", {"opencode": self.fixture, "codex": self.fixture})
        self.addCleanup(self.runtime.close)


    def fixture(self, task, _):
        task.transition("running", session_id="interview-fixture-" + task.task["task_id"])
        self.assertIsNone(task.workflow)
        if task.mechanics is not None:
            return {"text": json.dumps(mechanic_fixture(task.mechanics.source_id)), "fixture": "mechanics-structured-replay"}
        if task.pillars is not None:
            return {"text": json.dumps(self.pillar_fixture()), "fixture": "pillar-structured-replay"}
        self.assertEqual(task.task["role"], COMMAND)
        candidates = task.interview["candidates"]
        self.calls.append((task.task["executor"], len(candidates)))
        self.prompts.append(task.model_prompt)
        if self.fixture_release is not None:
            self.fixture_started.set()
            self.fixture_release.wait(5)
        if self.fixture_limit is not None:
            candidates = candidates[:self.fixture_limit]
        recommendations = [{"candidate_id": "not-from-this-scope" if self.reply_invalid else item["id"],
                            "recommendation": "first"} for item in candidates]
        return {"text": json.dumps({"recommendations": [] if self.reply_empty else recommendations}),
                "fixture": "interview-structured-replay"}


    def setup_interview(self, name, count, topic="G3"):
        project = self.index.create(name)["project"]
        scope = {"name": name, "project_id": project["id"]}
        self.index.submit_intake(name, project["id"], IntakeSubmission(
            "gdd", 0, IntakeContent.txt("design.txt", design(count).encode()),
        ))
        state = request(self.index, scope)
        request(self.index, {**scope, "action": "start", "topic": topic, "source_id": state["sources"][0]["id"],
                             "operation_id": "start", "version": state["version"], "revision": state["revision"]})
        return scope


    def next_fields(self, scope):
        state = request(self.index, scope)
        return {**scope, "operation_id": uuid4().hex, "base_revision": state["revision"],
                "version": state["version"], "interview_id": state["interview"]["id"]}


    def run_next(self, scope, *, expected="awaiting_answer"):
        fields = self.next_fields(scope)
        queued = self.runtime.dispatch(NEXT_ROUTE, self.index, fields)
        self.assertEqual(queued, self.runtime.dispatch(NEXT_ROUTE, self.index, fields))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            state = request(self.index, scope)
            interview = state["interview"]
            if interview["status"] == expected or any(item["status"] == expected for item in interview["asked"]):
                return state
            if (interview["in_flight"] or {}).get("status") == expected:
                return state
            time.sleep(0.02)
        self.fail(f"Expected {expected}, got status={interview['status']}, in_flight={interview['in_flight']}")


    def save_answer(self, scope, state):
        question = next(item for item in state["interview"]["asked"] if item["status"] == "awaiting_answer")
        self.assertTrue(question["decision"] and question["impact"] and question["suggested_answer"])
        self.assertTrue(all(ref["excerpt"] for ref in question["sources"]))
        request(self.index, {**scope, "action": "answer", "interview_id": state["interview"]["id"],
                             "operation_id": uuid4().hex, "version": state["version"], "revision": state["revision"],
                             "question_id": question["id"], "answer": "Use the suggested rule for this fixture."})


    def reviewed_spine(self):
        project = self.index.create("Spine")["project"]
        scope = {"name": "Spine", "project_id": project["id"]}
        self.index.submit_intake("Spine", project["id"], IntakeSubmission(
            "gdd", 0, IntakeContent.txt("design.txt", GDD.encode()),
        ))
        state = request(self.index, scope)
        source = state["sources"][0]["id"]
        review = self.runtime.dispatch(PILLAR_ROUTE, self.index, {
            **scope, "operation_id": "pillar-review", "base_revision": 1, "source_id": source,
        })
        for _ in range(200):
            status = self.runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**scope, "task_id": review["task_id"]})
            if status["status"] == "completed":
                break
            time.sleep(0.02)
        self.assertEqual(status["status"], "completed")
        return scope, state, source, GDD.splitlines()[5].removeprefix("### ")


    def mutate(self, scope, action, **fields):
        state = request(self.index, scope)
        return request(self.index, {**scope, "action": action, "interview_id": state["interview"]["id"],
                                    "operation_id": uuid4().hex, "version": state["version"],
                                    "revision": state["revision"], **fields})


    def answer_batch(self, scope, current):
        while any(item["status"] == "awaiting_answer" for item in current["interview"]["asked"]):
            self.save_answer(scope, current)
            current = request(self.index, scope)
        return current


    def replace_source(self, scope, text):
        state = request(self.index, scope)
        self.index.submit_intake(scope["name"], scope["project_id"], IntakeSubmission(
            uuid4().hex, state["revision"], IntakeContent.txt("revised.txt", text.encode()), state["sources"][0]["id"],
        ))
        return request(self.index, scope)["sources"][0]["id"]


    def new_interview(self, scope):
        state = request(self.index, scope)
        return request(self.index, {**scope, "action": "start", "topic": "G3", "source_id": state["sources"][0]["id"],
                                    "operation_id": uuid4().hex, "version": state["version"], "revision": state["revision"]})
