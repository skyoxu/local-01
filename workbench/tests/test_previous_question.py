"""AD-8, ADR-0035. Only the preceding confirmed main answer of this exact task may be revised."""

import sqlite3
from unittest import TestCase

from workbench import previous_question as history
from workbench.paths import ProjectError


class PreviousQuestionTests(TestCase):
    def setUp(self):
        db = self.db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE executor_run (
            workspace_id, project_id, task_id, operation_id, prompt, uncertain)""")
        db.execute("INSERT INTO executor_run VALUES ('w','p','task','answer','one player',1)")
        self.owner = ("w", "p")
        self.task = dict(task_id="task", operation_id="answer", session_id="session", base_revision=3,
                         status="awaiting_answer")
        self.flow = dict(mode="guided", workflow_id="gds-create-game-brief")
        self.current = dict(id="now", question="What repeats?")
        self.before = dict(id="before", question="Who plays?", choices=[], step="players")
        self.guard = dict(main_reply=True, previous_question="before")
        history.remember(db, self.owner, self.task, self.flow, self.before, "answer", {})

    def choose(self, **overrides):
        args = dict(db=self.db, scope=self.owner, task=self.task, workflow=self.flow,
                    current=self.current, guard=self.guard)
        return history.choose(**{**args, **overrides})

    def test_revision_only_on_explicit_selection(self):
        self.assertEqual(self.choose(), self.before)
        self.assertEqual(self.choose(guard=dict(main_reply=True)), self.current)
        card = dict(self.task, gds=dict(self.flow, checkpoint=self.current))
        history.describe(self.db, self.owner, card)
        self.assertEqual(card["previous_question"]["answer"], "one player")
        self.assertNotIn("step", card["previous_question"])

    def test_other_task_changed_route_and_stale_revision_are_rejected(self):
        cases = [dict(scope=("w", "other")), dict(workflow=dict(self.flow, mode="interactive")),
                 dict(current=dict(self.current, branch_input={"source_id": "other"})),
                 dict(current=dict(self.current, pending_reply="sent")),
                 dict(guard=dict(self.guard, previous_question="older")), dict(guard=dict(self.guard, main_reply=False)),
                 dict(guard=dict(self.guard, mentions=[]))]
        cases.extend(dict(task=dict(self.task, **change)) for change in [
            dict(task_id="foreign"), dict(operation_id="later"), dict(session_id="other"), dict(base_revision=4),
            dict(status="running"), dict(status="completed"), dict(status="paused")])
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ProjectError):
                self.choose(**case)

    def test_corrupt_checkpoint_or_unconfirmed_attempt_does_not_authorize_revision(self):
        self.db.execute("UPDATE executor_run SET uncertain=0")
        with self.assertRaises(ProjectError):
            self.choose()
        self.db.execute("UPDATE executor_run SET uncertain=1")
        self.db.execute("UPDATE project_step_return SET checkpoint='{}'")
        with self.assertRaises(ProjectError):
            self.choose()
