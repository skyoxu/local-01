"""Exercise real GDS projection and scoped publication rereads (AD-4, AD-6, ADR-0031)."""

from copy import deepcopy
import json

from workbench import gds_stage_sequence as stages
from workbench.execution import EVENTS_ROUTE, ExecutionIntent, ExecutionStore
from workbench.gds_validation import CHECKLIST
from workbench.gds_workflow import checkpoint
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture, gds
from workbench.tests.test_gds_validation import CHECKS, TEXT


def record(source, quote, line=1):
    return {"topic": "resource", "finding": "confirmed", "decision": "retain",
            "source_refs": [{"source_id": source["source_id"], "line": line, "quote": quote}]}


class PublicationEvidenceTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start()
        self.store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                                    self.workspace.record.parent, "test-worker")

    def launch_task(self, workflow, revision=0, **fields):
        req = {**self.scope(self.harbor), "base_revision": revision, "operation_id": "seed",
               "workflow_id": workflow, "prompt": "Quiet docks.\r\nWind powers sails.", **fields}
        task, _ = self.store.register(ExecutionIntent.from_payload(req, resume=False))
        return self.store.transition(task, "running", session_id="synthetic-source")

    def latest(self, task):
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            payload, saved = db.execute(
                """SELECT payload, checkpoint FROM executor_parent_result
                   JOIN executor_gds USING (workspace_id, project_id, task_id) WHERE task_id=?""",
                (task["task_id"],),
            ).fetchone()
        return json.loads(payload), json.loads(saved)

    def replace(self, result):
        self.change("UPDATE executor_parent_result SET payload=? WHERE result_id=?",
                    (json.dumps(result), result["result_id"]))

    def test_recheck_original_creator_intent_and_every_location_field(self):
        task = self.launch_task("gds-create-game-brief")
        workflow = self.store.load_workflow(task, gds.SyntheticRegistry())
        source, = workflow.evidence_sources(task, workflow.initial_prompt)
        native = gds.native_text("completed", "SKILL.md", artifacts=workflow.filenames,
                                 records=[record(source, "Wind", 2)])
        _, result, materials = workflow.parse_result(task, workflow.initial_prompt, native["text"])
        damaged = deepcopy(result)
        del damaged["records"][0]["sources"][0]["start"]
        with self.assertRaises(ProjectError):
            self.store.complete(task, damaged, materials)
        self.assertEqual(self.items(), [])
        self.store.complete(task, result, materials)
        item, = self.items()
        valid, _ = self.latest(task)
        for name, bad in (("line", 1), ("start", False), ("end", 99), ("kind", "creator_answer"),
                          ("name", "fake.txt"), ("source_id", "unknown"), ("sha256", "wrong"), ("excerpt", "Winds")):
            with self.subTest(field=name):
                changed = deepcopy(valid)
                changed["records"][0]["sources"][0][name] = bad
                self.replace(changed)
                self.assertEqual(self.items(), [])
                with self.assertRaises(ProjectError):
                    self.original(item)
        for field in ("topic", "finding", "decision"):
            changed = deepcopy(valid)
            del changed["records"][0][field]
            self.replace(changed)
            self.assertEqual(self.items(), [])
        self.replace(valid)
        self.assertEqual(self.items(), [item])
        self.change("UPDATE executor_gds SET initial_prompt='Something unrelated.'")
        self.assertEqual(self.items(), [])

    def final_answer(self, *, menu=False):
        workflow_id = "gds-brainstorm-game"
        task = self.launch_task(workflow_id)
        steps = stages.native_steps(workflow_id)
        prior = [{"step": step, "markdown": "Approved."} for step in steps[:-1]]
        point = checkpoint(task["task_id"], task["operation_id"], steps[-1], "Final idea?",
                           ["Finish"] if menu else [], metadata={"approved_sections": prior})
        saved = self.store.save_checkpoint(task, "awaiting_answer", None, point)
        answer = "Finish" if menu else "Hold time.\r\nKeep the fog."
        owner = {k: saved[k] for k in gds.OWNERSHIP}
        req = {**self.scope(self.harbor), **owner, "operation_id": "answer", "prompt": answer, "checkpoint_id": point["id"]}
        task, _ = self.store.register(ExecutionIntent.from_payload(req, resume=True))
        task = self.store.transition(task, "running")
        workflow = self.store.load_workflow(task, gds.SyntheticRegistry())
        sources = workflow.evidence_sources(task, answer)
        records = [] if menu else [record(sources[-1], "fog", 2)]
        output = json.loads(gds.native_text("completed", steps[-1], artifacts=workflow.filenames, records=records)["text"])
        output["stage_output"] = ""
        _, result, materials = workflow.parse_result(task, answer, json.dumps(output))
        return task, result, materials

    def test_final_free_reply_uses_the_matching_attempt_and_no_duplicate_private_text(self):
        task, result, materials = self.final_answer()
        done = self.store.complete(task, result, materials)
        item, = self.items()
        valid, saved = self.latest(task)
        self.assertNotIn("Hold time", json.dumps(saved))
        self.assertNotIn("reply_sha256", done["gds"]["checkpoint"])
        self.assertEqual(self.original(item)["lineage"]["sources"], [])
        self.assertIn("reply_sha256", saved)
        self.change("UPDATE executor_gds SET checkpoint=json_set(checkpoint, '$.reply_sha256', 'wrong')")
        self.assertEqual(self.items(), [])
        self.change("UPDATE executor_gds SET checkpoint=?", (json.dumps(saved),))
        changed = deepcopy(valid)
        changed["records"][0]["sources"][0]["end"] = 999
        self.replace(changed)
        self.assertEqual(self.items(), [])
        self.replace(valid)
        self.assertEqual(self.items(), [item])
        self.change("UPDATE executor_run SET prompt='Unrelated' WHERE operation_id='answer'")
        self.assertEqual(self.items(), [])
        self.change("UPDATE executor_run SET prompt=? WHERE operation_id='answer'", ("Hold time.\r\nKeep the fog.",))
        self.change("UPDATE executor_gds SET checkpoint=json_remove(checkpoint, '$.reply_sha256')")
        self.assertEqual(self.items(), [item])
        self.change("DELETE FROM executor_event")
        self.assertEqual(self.items(), [])

    def test_control_choice_is_not_a_creator_reply_even_if_the_attempt_text_matches(self):
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources

        task, result, materials = self.final_answer(menu=True)
        answer, = gds_evidence_sources(task, (), None, "Finish")
        fake = gds_evidence_result(task, [answer], [record(answer, "Finish")])
        with self.assertRaises(ProjectError):
            self.store.complete(task, {**result, **fake}, materials)
        self.store.complete(task, result, materials)
        self.assertEqual(len(self.items()), 1)

    def test_facilitation_uses_the_actual_checkpoint_and_stage(self):
        self.release("brief")
        brief, = self.items()
        task = self.launch_task("gds-gdd", mode="interactive")
        rows = [{"step": step, "checkpoint_id": str(i) * 64, "text": "Quiet fog."}
                for i, step in enumerate(("pillars", "core-loop", "mechanics", "genre"), 1)]
        saved = checkpoint(task["task_id"], "seed", "genre", "Genre?",
                           metadata={"gdd_brief": task["gds"]["checkpoint"]["gdd_brief"], "working_mode": "facilitative", "design_replies": rows,
                                     "reviewed_steps": ["pillars", "core-loop", "mechanics"]})
        self.change("UPDATE executor_gds SET checkpoint=? WHERE task_id=?", (json.dumps(saved), task["task_id"]))
        workflow = self.store.load_workflow(task, gds.SyntheticRegistry())
        sources = workflow.evidence_sources(task, "Quiet fog.")
        native = gds.native_text("completed", "finalize", artifacts=workflow.filenames, records=[record(sources[2], "fog")])
        _, result, materials = workflow.parse_result(task, "Quiet fog.", native["text"])
        self.store.complete(task, result, materials)
        valid, _ = self.latest(task)
        self.assertEqual(len(self.items()), 4)
        changed = deepcopy(valid)
        changed["records"][0]["sources"][0]["step"] = "pillars"
        self.replace(changed)
        self.assertEqual(self.items(), [brief])
        self.replace(valid)
        self.change("UPDATE executor_gds SET checkpoint=json_set(checkpoint, '$.design_replies[1].text', 'Different')")
        self.assertEqual(self.items(), [brief])

    def test_validation_requirements_match_the_parser_and_rendered_report(self):
        upload = IntakeSubmission("input", 0, IntakeContent.txt("Old.txt", TEXT.encode()))
        self.index.submit_intake("Harbor", self.harbor["id"], upload)
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        task = self.launch_task("gds-gdd", 1, source_id=source["id"], mode="validate")
        workflow = self.store.load_workflow(task, gds.SyntheticRegistry())
        workflow.files[CHECKLIST] = CHECKS
        selected, = workflow.evidence_sources(task, workflow.initial_prompt)
        citation = {"source_id": selected["source_id"], "line": 2, "quote": "three ships"}
        finding = {"id": "Q-1", "status": "pass", "severity": "low", "note": "Clear condition.",
                   "suggested_fix": "", "location": citation}
        output = json.loads(gds.native_text("completed", "SKILL.md")["text"])
        output["validation"] = {"synthesis": "Clear.", "findings": [finding]}
        _, result, materials = workflow.parse_result(task, workflow.initial_prompt, json.dumps(output))
        self.store.complete(task, result, materials)
        valid, _ = self.latest(task)
        self.assertEqual(len(self.items()), 2)
        for findings in ([], [dict(finding, status="n/a")], [dict(finding, location=dict(citation, line=1))]):
            with self.assertRaises(NativeOutcome):
                workflow.parse_result(task, workflow.initial_prompt,
                                      json.dumps({**output, "validation": dict(output["validation"], findings=findings)}))
        entry, = valid["validation_findings"]
        for findings in (None, [], {}, [entry, entry], [dict(entry, status="n/a")], [dict(entry, id="Q-99")],
                         [dict(entry, status="warn")], [dict(entry, severity="high")], [dict(entry, note="")],
                         [dict(entry, location=dict(entry["location"], start=0))], [dict(entry, location={})]):
            changed = deepcopy(valid)
            if findings is None:
                del changed["validation_findings"]
            else:
                changed["validation_findings"] = findings
            self.replace(changed)
            self.assertEqual(len(self.items()), 1, findings)
        self.replace(valid)
        self.assertEqual(len(self.items()), 2)
