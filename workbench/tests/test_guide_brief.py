"""Guided native checkpoints under AD-8, AD-9 and ADR-0031."""

import json
import unittest

from workbench import brief_progress as brief
from workbench.design_flow import DesignFlowTurn
from workbench.execution import PARENT_RESULT_ROUTE
from workbench.gds_registry import GDSRegistry
from workbench.gds_workflow import WorkflowRun
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests import test_gds_execution as fixtures


DATA = dict(players="Puzzle fans", loop="Rotate and test", scope="One room", pillars="Readable feedback")


def review(data=DATA):
    return "# Harbor\n" + "\n".join(data.values())


def envelope(step, data, question="Check this?", **kwargs):
    return json.dumps(dict({"step": step, "state": "awaiting_answer", "brief": data,
                            "stage_output": review(data) if step == brief.REVIEW else "", "question": question,
                            "choices": [], "artifacts": [], "records": []}, **kwargs))


class GuidedBriefTests(unittest.TestCase):
    fixture = fixtures.GDSExecutionTests
    setUp = fixture.setUp
    runtime = fixture.runtime
    launch = fixture.launch
    status = fixture.status
    scope = staticmethod(fixture.scope)
    wait = fixture.wait
    resume = fixture.resume

    def test_clarify_revise_then_adopt_exact_readback(self):
        revised = dict(DATA, scope="Two rooms")
        calls = []

        def reply(work, _):
            calls.append(work.prompt)
            work.transition("session_ready", session_id="fixture-session")
            work.before_send(running=True)
            if len(calls) == 1:
                text = envelope("players", dict(DATA, players=""), "Who, for example a puzzle fan?")
            elif len(calls) == 2:
                text = envelope(brief.REVIEW, DATA)
            elif len(calls) == 3:
                text = envelope(brief.REVIEW, revised)
            else:
                text = envelope(brief.REVIEW, revised, "", state="completed", stage_output="")
            return {"text": text}

        runtime = self.runtime(reply)
        first = self.wait(runtime, self.launch(runtime, brief.ID, "create", mode="guided"), "awaiting_answer")
        self.assertEqual(first["gds"]["checkpoint"]["step"], "players")
        with self.assertRaisesRegex(ProjectError, "proposed brief"):
            self.resume(runtime, first, "early", "accept")
        preview = self.wait(runtime, self.resume(runtime, first, "answer", "Puzzle fans"), "awaiting_answer")
        self.assertEqual(preview["gds"]["stage_review"], review())
        for value in ["C", "continue"]:
            with self.assertRaisesRegex(ProjectError, "explicitly accept"):
                self.resume(runtime, preview, "no-save", value)
        revised_task = self.wait(runtime, self.resume(runtime, preview, "edit", "Two rooms"), "awaiting_answer")
        self.assertEqual(revised_task["gds"]["stage_review"], review(revised))
        self.assertNotEqual(revised_task["gds"]["checkpoint"]["id"], preview["gds"]["checkpoint"]["id"])
        with self.assertRaisesRegex(ProjectError, "checkpoint ID"):
            self.resume(runtime, preview, "stale", "采纳简报")
        done = self.wait(runtime, self.resume(runtime, revised_task, "approve", "采纳简报"), "completed")
        result = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, dict(self.scope(self.harbor), task_id=done["task_id"]))
        self.assertEqual(result["artifacts"][0]["markdown"], review(revised))
        self.assertEqual(done["gds"]["checkpoint"]["brief_approval"]["checkpoint"], revised_task["gds"]["checkpoint"]["id"])
        self.assertEqual(calls[1:], ["Puzzle fans", "Two rooms", "采纳简报"])

    def test_explicit_target_and_legacy(self):
        registry = GDSRegistry()
        task = dict(project_id="a", base_revision=0)
        context = {"guide":{"target":brief.routes("Create a brief")}}
        turn = DesignFlowTurn.build(task, (), (), registry.routes(), context)
        proposal = dict(task, workflow_id=brief.ID, mode="create", source_id="")
        self.assertEqual(turn.proposal(json.dumps(proposal), registry).mode, "guided")
        with self.assertRaises(NativeOutcome):
            turn.proposal(json.dumps(dict(proposal, workflow_id="gds-ux")), registry)
        direct = DesignFlowTurn.build(task, (), (), registry.routes())
        self.assertEqual(direct.proposal(json.dumps(proposal), registry).mode, "create")

    def test_no_assumed_answers_or_early_publication(self):
        task = dict(task_id="child", operation_id="begin")
        run = WorkflowRun(GDSRegistry.require(brief.ID), {}, "guided", "brief", (), {"step":"players"}, 1)
        for text in [envelope("players", DATA), envelope(brief.REVIEW, dict(DATA, loop="")),
                     envelope(brief.REVIEW, DATA, "", state="completed", stage_output=""),
                     envelope("scope", {}, "No fields?")]:
            with self.assertRaises(NativeOutcome):
                run.parse_result(task, "", text)

    def test_continue_cannot_decide_or_skip_a_gap(self):
        task = dict(task_id="child", operation_id="continue")
        answers = dict(DATA, loop="", scope="")
        saved = dict(step="loop", brief=answers, question="What repeats?")
        run = WorkflowRun(GDSRegistry.require(brief.ID), {}, "guided", "brief", (), saved, 2)
        for command in ["c", "continue", "继续"]:
            for step, data in [("scope", answers), ("loop", dict(answers, players="Other audience")),
                               ("loop", dict(answers, scope="One room")), (brief.REVIEW, DATA)]:
                with self.assertRaises(NativeOutcome):
                    run.parse_result(task, command, envelope(step, data))
            state, updated, artifacts = run.parse_result(task, command, envelope("loop", answers, "Repeat which action?"))
            self.assertEqual((state, updated["step"], updated["brief"], artifacts), ("awaiting_answer", "loop", answers, ()))
