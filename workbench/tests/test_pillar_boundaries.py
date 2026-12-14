"""E09 cross-ticket publication and evidence limits (AD-8/10, ADR-0031/32/35)."""

import json
import unittest
from unittest.mock import patch

from workbench import pillar_feedback, pillars, save_evidence
from workbench.paths import ProjectError
from workbench.tests import pillar_fixtures
from workbench.tests.test_pillar_feedback import ReviewService


class Boundaries(ReviewService, unittest.TestCase):
    def test_many_facts_share_one_numbered_line_without_changing_the_snapshot(self):
        line = pillar_fixtures.MECHANIC + "游戏规则。" * 55
        text = pillar_fixtures.GDD.replace(pillar_fixtures.MECHANIC, line)
        def repeated(work, directory):
            native = self.respond(work, directory)
            if work.mechanics:
                raw = json.loads(native["text"])
                facts = raw["mechanisms"][0]["facts"]
                facts.extend(dict(facts[0], id=f"extra-{i}") for i in range(122))
                return {"text":json.dumps(raw)}
            return native
        self.server.execution.adapters["opencode"] = repeated
        with patch.object(pillar_fixtures, "GDD", text):
            self.save()
        _, mechanics, job = self.done()
        with self.server.project_index().project_observation(**self.scope) as (db, _, _, identity):
            pinned = pillar_feedback.read(db, (self.workspace.id, identity), job["event_id"])
        self.assertGreater(len(json.dumps(pinned, ensure_ascii=False, separators=(",", ":")).encode()), 128*1024)
        self.assertEqual(save_evidence.digest(pinned), job["input_hash"])
        self.assertEqual(pinned["mechanisms"][0]["facts"][-1]["sources"][0]["line_text"], line)
        prompt, = self.inputs
        self.assertLess(len(prompt.encode()), 128*1024)
        self.assertEqual(prompt.count(line), 1)
        self.assertNotIn("line_text", prompt)
        summary = json.loads(prompt.splitlines()[-1])
        self.assertEqual(summary["result_id"], mechanics["result_id"])
        number, start, end = summary["mechanisms"][0]["facts"][-1]["sources"][0]
        self.assertEqual(text.splitlines()[number-1][start:end], "先支付盐币并翻牌")

    def test_actual_prompt_limit_has_no_futile_retry(self):
        with patch.object(pillars, "_MAX_PROMPT_BYTES", 512):
            self.save()
            failed = self.wait_for(lambda j:j[-1]["diagnostic"]=="pillar_source_too_large")[-1]
            self.assertFalse(self.review(failed)["retry"])
            with self.assertRaises(ProjectError):
                self.retry(failed)
            self.assertEqual(self.rows()[-1], failed)
        self.assertFalse(self.inputs)

    def test_reconcile_staged_mechanics_twice_registers_one_unsent_review(self):
        from workbench.execution_runs import CONTROL_ROUTE
        runtime = self.server.execution
        # Interrupt after the actual result journal and file have been staged.
        with patch.object(runtime, "_publish", side_effect=OSError("interrupted before publication")):
            self.save()
            layer, original = self.wait_for(lambda rows:rows[1]["diagnostic"]=="outcome_unknown"
                                             and rows[0]["state"]=="completed")
        def published():
            with self.server.project_index().project_observation(**self.scope) as (db, *_):
                return db.execute("""SELECT published FROM executor_result_write
                    WHERE task_id=? AND operation_id=? AND generation=?""",
                    (original["task_id"], original["operation_id"], original["last_generation"])).fetchone()[0]
        self.assertEqual(published(), 0)
        self.assertEqual(original["dispatches"], 1)
        receipt = dict(task_id=original["task_id"], operation_id=original["operation_id"],
                       generation=original["last_generation"], action="reconcile")
        first = self.post(CONTROL_ROUTE, **receipt)
        self.assertEqual(first["status"], "completed")
        self.assertEqual(published(), 1)
        rows = self.rows()
        _, mechanics, review = rows
        self.assertEqual(mechanics["task_id"], original["task_id"])
        self.assertEqual(mechanics["dispatches"], 1)
        self.assertEqual((review["kind"], review["state"], review["dispatches"]), ("pillars","pending",0))
        self.assertIsNone(review["task_id"])
        self.assertEqual(self.post(CONTROL_ROUTE, **receipt), first)
        self.assertEqual(self.rows(), rows)
        card = self.review(review)
        self.assertEqual((card["state"], card["retry"], card["mechanics_result_id"]),
                         ("unsent", True, mechanics["result_id"]))
        self.assertEqual(self.inputs, [])
        self.retry(review)
        self.assertEqual(self.done()[:2], [layer, mechanics])
        with self.assertRaises(ProjectError):
            self.retry(review)
        self.assertEqual(len(self.inputs), 1)
        completed = self.rows()[-1]
        self.assertEqual((completed["event_id"], completed["dispatches"]), (review["event_id"], 1))

    def test_damaged_pillar_publication_excludes_only_its_review_and_decisions(self):
        from workbench.handoff_review import ROUTE
        self.save()
        _, mechanics, job = baseline = self.done()
        review = self.review(job)["review"]
        self.decide(job, review, "individual_validation", "prior", choice="reject")
        def combination(**selection):
            return self.post(ROUTE, source_id=job["source_id"], source_revision=job["source_revision"],
                             mechanics_result_id=mechanics["result_id"], mechanic_ids=["flip"],
                             **selection)["combination"]
        selected = dict(pillar_result_id=job["result_id"])
        prior = combination(**selected)["pillars"]["dispositions"]
        self.assertEqual(len(prior), 1)
        index = self.server.project_index()
        key = (job["task_id"],)
        with index.project_observation(**self.scope) as (db, *_):
            original = db.execute("SELECT payload FROM executor_parent_result WHERE task_id=?", key).fetchone()[0]
        altered = json.loads(original)
        altered["pillar_review"]["aspects"]["mechanic_fit"]["reason"] = "Different judgment."
        def set_receipt(published, generation, body):
            with index.project_transaction(**self.scope) as (db, _):
                db.execute("UPDATE executor_result_write SET published=?,generation=? WHERE task_id=?",
                           (published, generation, *key))
                db.execute("UPDATE executor_parent_result SET payload=? WHERE task_id=?", (body, *key))
        generation = job["last_generation"]
        for failure, fields in (("unpublished", (0, generation, original)),
                                ("generation", (1, generation+1, original)),
                                ("body", (1, generation, json.dumps(altered)))):
            with self.subTest(failure=failure):
                set_receipt(*fields)
                card = self.review(job)
                self.assertNotIn("review", card)
                self.assertFalse(card.get("retry"))
                combined = combination()
                self.assertEqual(combined["mechanics"]["result_id"], mechanics["result_id"])
                self.assertEqual(combined["choices"]["pillars"], [])
                self.assertIsNone(combined["pillars"])
                with self.assertRaises(ProjectError) as rejected:
                    combination(**selected)
                self.assertEqual(rejected.exception.code, "review_evidence_mismatch")
                with self.assertRaises(ProjectError) as denied:
                    self.decide(job, review, "individual_validation", failure, choice="reject")
                self.assertEqual(denied.exception.code, "pillar_finding_mismatch")
                set_receipt(1, generation, original)
                self.assertEqual(combination(**selected)["pillars"]["dispositions"], prior)
                self.assertEqual(self.rows(), baseline)
                self.assertEqual(len(self.inputs), 1)
