"""GDD publication and execution invariants (AD-6/8/10, ADR-0031/32/35)."""

import json
import unittest
from unittest.mock import patch
from workbench.paths import ProjectError
from workbench.tests.test_mechanics import GDD, native_result
from workbench import artifact_revisions, interviews, save_evidence as ledger
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.tests import test_guided_grill as grill
from workbench.tests.evidence_review_cases import ReviewCases
from workbench.tests.evidence_service import EvidenceService
from workbench.tests.test_artifact_catalog import CatalogFixture


class Registration(CatalogFixture):
    view, act, ask, begin = grill.GuidedGrill.view, grill.GuidedGrill.act, grill.GuidedGrill.ask, grill.GuidedGrill.begin

    def setUp(self):
        super().setUp()
        self.index.workspace_id = self.workspace.id
        self.saved = []
        self.index.on_publication = lambda index, name, project, key: self.saved.append(key)
        self.start(ready=True)

    def jobs(self):
        with self.index.project_observation("Harbor") as (db, _, _, project):
            return ledger.rows(db, (self.workspace.id, project))

    def check_pairs(self, versions):
        rows = self.jobs()
        self.assertCountEqual([r["event_id"] for r in rows], self.saved)
        self.assertCountEqual([(r["version_id"], r["kind"]) for r in rows],
                              [(v, k) for v in versions for k in ("layers", "mechanics")])
        for row in rows:
            self.assertEqual(row["rule_hash"], ledger.rules(row["kind"]))
            self.assertEqual(row["dispatches"], 0)
            self.assertIsNone(row["epoch"])
        self.assertEqual(len({r["source_id"] for r in rows}), len(versions))
        self.assertEqual(len({r["event_id"] for r in rows}), 2 * len(versions))

    def test_direct_parent_replay_and_failure_between_registrations(self):
        self.release("brief")
        self.check_pairs([])
        self.release("create", "gds-gdd")
        root, = [i for i in self.items() if i["native_name"] == "gdd.md"]
        self.release("create", "gds-gdd")
        self.check_pairs([root["version_id"]])
        fields = dict(**artifact_revisions._ref(root), operation_id="edit", markdown="Limit 10")
        with patch.object(ledger, "rules", side_effect=["rules", RuntimeError("interrupted")]):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.request(artifact_revisions.ROUTE, **fields)
        self.assertFalse(any(i["operation_id"] == "edit" for i in self.items()))
        self.check_pairs([root["version_id"]])
        draft = self.request(artifact_revisions.ROUTE, **fields)
        self.assertEqual(draft, self.request(artifact_revisions.ROUTE, **fields))
        self.check_pairs([root["version_id"], draft["artifact"]["version_id"]])
        rows = self.jobs()
        self.assertEqual(rows[2]["parent_source"], root["design_id"])
        self.assertEqual({r["source_revision"] for r in rows}, {0})

    def test_grill_only_committed_adoption_publishes(self):
        self.release("brief")
        task = self.release("design", "gds-gdd")
        session = self.ask(self.begin(task["task_id"]))
        question = session["asked"][0]
        root = session["source"]["version_id"]
        session = self.act(session, "answer", question_id=question["id"], answer="Limit 10")
        action = dict(question_id=question["id"], version_id=root, operation_id="approve")
        with patch.object(interviews, "save", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.act(session, "adopt", **action)
        self.check_pairs([root])
        receipt = self.act(session, "adopt", **action)
        self.assertEqual(receipt, self.act(session, "adopt", **action))
        self.check_pairs([root, receipt["adoption"]["revision"]["version_id"]])

    def test_only_new_accepted_txt_not_open_chat_or_competing_input(self):
        save = lambda op, content: self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(op, 0, content))
        txt = IntakeContent.txt("Level.txt", b"Rule A")
        save("save", txt)
        save("save", txt)
        save("competing", txt)
        save("message", IntakeContent.chat("Talk"))
        self.index.open("Harbor")
        item, = self.items()
        self.check_pairs([item["version_id"]])


class Delivery(ReviewCases, EvidenceService, unittest.TestCase):
    def save(self, text=GDD, op="save", revision=0, parent=None):
        return super().save(text, op, revision, parent)

    def rows(self):
        return [j for j in super().rows() if j["kind"] != "pillars"]

    def respond(self, work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        if work.pillars:
            from workbench.tests.pillar_fixtures import insufficient
            return {"text": json.dumps(insufficient())}
        self.sent.append(work.mechanics.source_id)
        return {"text": json.dumps(native_result(self.sent[-1]))}

    def finish(self, count=2):
        def done(jobs):
            all_jobs = EvidenceService.rows(self)
            return (len(jobs) == count and len(all_jobs) == count + count // 2
                    and all(j["state"] == "completed" for j in all_jobs))
        return self.wait_for(done)

    def test_linked_limit_rechecks_only_changed_layers_and_mechanics_dependents(self):
        from workbench.tests.test_rule_check_lineage import _TEXT
        text = GDD + "\n" + _TEXT
        self.save(text)
        first, native = self.finish()
        report = self.report(first)
        self.assertEqual(report["counts"]["passed"], 3)
        self.assertEqual(report["layers"]["G3"]["applicability"], "excluded")
        self.assertEqual(report["save_evidence"]["mechanics"]["result_id"], native["result_id"])
        self.assertEqual(report["save_evidence"]["version_id"], first["version_id"])
        self.assertEqual({job["dispatches"] for job in report["save_evidence"]["jobs"] if job["kind"] != "pillars"}, {1})
        def updated(work, directory):
            if work.pillars:
                return self.respond(work, directory)
            self.respond(work, directory)
            return {"text": json.dumps(native_result(self.sent[-1]), ensure_ascii=False).replace("10 件", "11 件")}
        self.server.execution.adapters["opencode"] = updated
        second = text.replace("10 件", "11 件").replace("10 | 件", "11 | 件")
        self.save(second, "edit", 1, first["source_id"])
        jobs = self.finish(4)
        report = self.report(jobs[-1])
        self.assertEqual(report["layers"]["G4"]["status"], "issue")
        observed = report["save_evidence"]
        self.assertEqual(observed["comparison"]["parent_version"], first["version_id"])
        self.assertIn("G4", observed["comparison"]["changed"])
        reuse = observed["comparison"]["reused"]["G2"]
        self.assertEqual(reuse["rule"], ledger.LAYER_RULES["G2"])
        self.assertEqual(len(reuse["inputs"]), 64)
        self.assertTrue(reuse["references"])
        impact = observed["mechanics"]["comparison"]
        self.assertTrue({"cap", "feedback"} <= {i["id"] for i in impact["affected"]})
        self.assertEqual(impact["result_id"], native["result_id"])
        self.assertEqual(self.report(first)["counts"]["passed"], 0)
        self.assertNotIn("mechanics", self.report(first)["save_evidence"])
        self.assertEqual(self.counts["dispatches"], 2 + 2)  # Two extractions and two reviews.

    def test_rule_only_change_invalidates_dependent_layers_without_sending(self):
        from workbench.tests.test_rule_check_lineage import _TEXT
        self.save(GDD + "\n" + _TEXT)
        job, native = self.finish()
        with patch.dict(ledger.LAYER_RULES, G2="changed-dbt"):
            report = self.report(job)
            self.assertEqual(report["layers"]["G1"]["status"], "pass")
            self.assertEqual(report["layers"]["G2"]["status"], "stale")
            self.assertEqual(report["layers"]["G4"]["status"], "stale")
            self.assertEqual(report["counts"]["passed"], 1)
            self.assertEqual(report["save_evidence"]["jobs"][0]["state"], "stale")
        with patch.dict(ledger.MECHANICS_RULES, anchors="changed"):
            evidence = self.report(native)["save_evidence"]
            self.assertEqual(evidence["jobs"][1]["state"], "stale")
            self.assertNotIn("mechanics", evidence)
        self.assertEqual(self.counts["dispatches"], 1 + 1)  # One extraction and one review.

    def test_service_layer_failures_sources_and_unsubstantiated_number(self):
        from workbench.tests.test_rule_check_applicability import _TABLE
        def unsupported(work, directory):
            if work.pillars:
                return self.respond(work, directory)
            self.respond(work, directory)
            raw = native_result(self.sent[-1])
            raw["mechanisms"][0]["facts"][-1]["detail"] = "Costs 77 coins"
            return {"text": json.dumps(raw)}
        self.server.execution.adapters["opencode"] = unsupported
        text = GDD + "\n[missing](unknown.md)\n" + _TABLE["G2"] + "fare | harbor | consumer | 3 | coins\n"
        text += _TABLE["G3"].replace("x < 0","x = 1") + _TABLE["G4"].replace("3 | coins","6 | coins")
        self.save(text)
        first, _ = self.finish()
        report = self.report(first)
        for layer, code in zip(report["layers"].values(), ("missing_file", "dbt_value_conflict",
                                                        "rt_branch_shadowed", "led_result_mismatch")):
            self.assertEqual(layer["status"], "issue")
            self.assertEqual(layer["applicability"], "applicable")
            finding = next(f for f in layer["findings"] if f["code"] == code)
            for ref in finding["sources"]:
                self.assertEqual(text[ref["start"]:ref["end"]], ref["excerpt"])
        facts = report["save_evidence"]["mechanics"]["mechanisms"][0]["facts"]
        self.assertEqual(facts[-1]["status"], "open")
        self.assertNotIn("77", facts[-1]["detail"])
        for key in ("G2", "G3", "G4"):
            self.assertTrue(report["layers"][key]["table"]["rows"])

    def test_replay_and_restart_are_read_only(self):
        from workbench.tests.resume_edge import service
        saved = self.save()
        jobs = self.finish()
        self.assertEqual([1, 1], [job["dispatches"] for job in jobs])
        self.assertEqual(saved, self.save())
        self.assertEqual(self.sent, [jobs[1]["source_id"]])
        self.assertEqual(self.counts["dispatches"], 1 + 1)  # One extraction and one review.
        self.assertEqual(self.rows(), jobs)
        with self.assertRaisesRegex(ProjectError, "exact attempt"):
            self.retry(jobs[1])
        self.server.shutdown()
        self.server.server_close()
        with service(self.workspace, self.counts) as restarted:
            self.server = restarted
            self.assertFalse(restarted.execution.interrupted_evidence)
            self.assertEqual(self.rows(), jobs)
            self.assertEqual(self.counts["dispatches"], 1 + 1)  # One extraction and one review.

    def test_correction_uses_latest_error_and_stops_on_valid_result(self):
        prompts = []
        def repair(work, directory):
            response = self.respond(work, directory)
            if not work.mechanics:
                return response
            prompts.append(work.model_prompt)
            if len(prompts) == 1:
                return {"text": "{}"}
            if len(prompts) == 2:
                raw = json.loads(response["text"])
                raw["mechanisms"][0]["facts"][0]["depends_on"] = ["trigger"]
                return {"text": json.dumps(raw)}
            self.assertIn("facts", work.output_schema["properties"])
            corrected = json.loads(response["text"])["mechanisms"][0]["facts"][0]
            return {"text": json.dumps(dict(facts=[corrected], quantities=[]))}
        self.server.execution.adapters["opencode"] = repair
        self.save()
        layers, done = self.finish()
        self.assertEqual(done["dispatches"], 3)
        self.assertEqual(layers["dispatches"], 1)
        self.assertEqual(len(prompts), 3)
        self.assertIn("Invalid mechanics result fields", prompts[1])
        self.assertIn("Invalid mechanics result fields", prompts[2])
        self.assertIn('"round":2', prompts[2])
        self.assertIn("trigger", prompts[2])
        self.assertIn("Circular mechanics dependency", prompts[2])

    def test_targeted_failure_retry_does_not_recheck_layers(self):
        def invalid(work, directory):
            self.respond(work, directory)
            return {"text":"{}"}
        self.server.execution.adapters["opencode"] = invalid
        self.save()
        layers, failed = self.wait_for(lambda j: j[-1]["attempt"] == 6 and j[-1]["diagnostic"] == "invalid_mechanics_result")
        self.assertEqual(self.report(failed)["save_evidence"]["jobs"][1]["correction"], 5)
        self.assertEqual(self.sent, [failed["source_id"]] * 6)
        self.server.execution.adapters["opencode"] = self.respond
        self.retry(failed)
        old, done = self.finish()
        self.assertEqual(old, layers)
        self.assertEqual((7, 7), (done["dispatches"], done["attempt"]))
        self.assertNotEqual(failed["task_id"], done["task_id"])
        self.assertEqual(self.sent, [failed["source_id"]] * 7)
        with self.assertRaisesRegex(ProjectError, "exact attempt"):
            self.retry(failed)

    def test_cancel_after_handoff_preserves_original_and_no_second_send(self):
        from threading import Event
        from workbench.execution_runs import CONTROL_ROUTE
        from workbench.artifact_catalog import LIST_ROUTE, READ_ROUTE
        started, release = Event(), Event()
        def pause(work, directory):
            result = self.respond(work, directory)
            started.set()
            release.wait(8)
            return result
        self.server.execution.adapters["opencode"] = pause
        self.save()
        try:
            self.assertTrue(started.wait(6))
            job = self.rows()[-1]
            self.api.request("POST", CONTROL_ROUTE, dict(self.scope, action="stop", generation=0,
                             task_id=job["task_id"], operation_id=job["operation_id"]))
        finally:
            release.set()
        self.wait_for(lambda j: j[-1]["diagnostic"]=="stopped_outcome_unknown")
        self.save()
        with self.assertRaisesRegex(ProjectError, "exact attempt"):
            self.retry(job)
        item, = self.api.request("POST", LIST_ROUTE, self.scope)["artifacts"]
        original = self.api.request("POST", READ_ROUTE, dict(self.scope, version_id=item["version_id"]))
        self.assertEqual(original["artifact"]["markdown"], GDD)
        self.assertEqual(self.sent, [job["source_id"]])
        self.assertEqual(self.rows()[-1]["state"], "cancelled_unknown")

    def stop_extraction_before_send(self):
        from threading import Event
        from workbench.execution_runs import CONTROL_ROUTE
        started, release = Event(), Event()

        def pause(work, directory):
            started.set()
            release.wait(8)
            return self.respond(work, directory)

        self.server.execution.adapters["opencode"] = pause
        self.save()
        try:
            self.assertTrue(started.wait(6))
            job = self.rows()[-1]
            self.api.request("POST", CONTROL_ROUTE, dict(self.scope, action="stop", generation=0,
                             task_id=job["task_id"], operation_id=job["operation_id"]))
        finally:
            release.set()
        job = self.wait_for(lambda rows: rows[-1]["diagnostic"] == "dispatch_not_sent")[-1]
        self.server.execution.adapters["opencode"] = self.respond
        self.assertEqual((job["kind"], job["dispatches"]), ("mechanics", 0))
        self.assertFalse(self.sent)
        return job

    def test_unsent_mechanics_retries_exactly_once_after_unrelated_note(self):
        from workbench.intake import INTAKE_ROUTE
        job = self.stop_extraction_before_send()
        note = IntakeSubmission("note", 1, IntakeContent.chat("Unrelated project note."))
        self.api.request("POST", INTAKE_ROUTE, note.payload(**self.scope))
        card = next(j for j in self.report(job)["save_evidence"]["jobs"] if j["kind"] == "mechanics")
        self.assertTrue(card["retry"])
        with patch("workbench.operation_access.browser_action", return_value=True):
            self.retry(job)
        done = self.finish()[-1]
        for key in ("event_id", "input_hash", "rule_hash", "task_id", "operation_id", "source_id",
                    "version_id", "executor", "epoch", "subject"):
            self.assertEqual(done[key], job[key])
        self.assertEqual((done["last_generation"], done["dispatches"]), (1, 1))
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertEqual(self.sent, [job["source_id"]])

    def test_unsent_mechanics_rejects_wrong_generation_and_executor(self):
        from workbench.intake import INTAKE_ROUTE
        job = self.stop_extraction_before_send()
        note = IntakeSubmission("note", 1, IntakeContent.chat("Unrelated project note."))
        self.api.request("POST", INTAKE_ROUTE, note.payload(**self.scope))
        index = self.server.project_index()
        index.set_executor(self.scope["name"], self.scope["project_id"], "codex")
        with self.assertRaises(ProjectError) as refused:
            self.retry(job)
        self.assertEqual(refused.exception.code, "invalid_executor")
        index.set_executor(self.scope["name"], self.scope["project_id"], "opencode")
        with index.project_transaction(**self.scope) as (db, _):
            db.execute("UPDATE save_evidence SET last_generation=2 WHERE event_id=?", (job["event_id"],))
        card = next(j for j in self.report(job)["save_evidence"]["jobs"] if j["kind"] == "mechanics")
        self.assertFalse(card["retry"])
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertFalse(self.sent)

    def test_unsent_mechanics_cannot_retry_after_source_replacement(self):
        job = self.stop_extraction_before_send()
        self.save(GDD + "\nRevised rule.", "replace", 1, job["source_id"])
        self.wait_for(lambda rows: len(rows) == 4 and rows[-1]["state"] == "completed")
        with self.assertRaises(ProjectError):
            self.retry(job)
        self.assertNotIn(job["source_id"], self.sent)
        self.assertEqual(len(self.sent), 1)

    def test_round_ends_between_schedule_and_send(self):
        from threading import Event
        from workbench.operation_rounds import END
        started, release = Event(), Event()
        def pause(work, directory):
            started.set()
            release.wait(8)
            return self.respond(work, directory)
        self.server.execution.adapters["opencode"] = pause
        self.save()
        try:
            self.assertTrue(started.wait(6))
            self.api.request("POST", END, {"action":"end"})
        finally:
            release.set()
        job = self.wait_for(lambda j:j[-1]["diagnostic"]=="dispatch_not_sent")[-1]
        self.assertEqual(job["dispatches"], 0)
        with self.assertRaises(ProjectError) as caught:
            self.retry(job)
        self.assertEqual(caught.exception.code, "access_expired")
        self.assertFalse(self.sent)

    def test_local_failure_retries_only_its_layer_event(self):
        from workbench import rule_checks
        with patch.object(rule_checks, "_evaluate", side_effect=TimeoutError("sample")):
            self.save()
            jobs = self.wait_for(lambda j:j[0]["state"]=="failed" and j[1]["state"]=="completed")
        self.assertEqual(jobs[0]["dispatches"], 1)
        self.save()
        self.assertEqual(self.rows(), jobs)
        self.retry(jobs[0])
        done = self.finish()
        self.assertEqual(done[0]["dispatches"], 2)
        self.assertEqual(done[1],jobs[1])
        self.assertEqual(done[0]["attempt"], 2)
        self.assertEqual(self.counts["dispatches"], 1 + 1)  # One extraction and one review.

    def test_pause_after_handoff_never_repeats_an_unknown_send(self):
        from workbench.native import NativeOutcome
        def timeout(work, directory):
            self.respond(work, directory)
            raise NativeOutcome("paused", "outcome_unknown")
        self.server.execution.adapters["opencode"] = timeout
        self.save()
        jobs = self.wait_for(lambda j:j[-1]["diagnostic"]=="outcome_unknown")
        self.save()
        with self.assertRaisesRegex(ProjectError, "exact attempt"):
            self.retry(jobs[-1])
        self.assertEqual(self.rows(), jobs)
        self.assertEqual(self.counts["dispatches"], 1)

    def test_expired_before_claim_allows_explicit_recovery_only(self):
        from workbench import evidence_runtime
        from threading import Event
        interrupted = Event()
        claim = evidence_runtime._claim
        def expire(runtime, store, key, retry):
            if key == self.rows()[-1]["event_id"]:
                interrupted.set()
                raise ProjectError("round_ended", "Remote reservation expired.")
            return claim(runtime, store, key, retry)
        with patch.object(evidence_runtime, "_claim", expire):
            self.save()
            self.assertTrue(interrupted.wait(10))
        job = self.rows()[-1]
        card = next(j for j in self.report(job)["save_evidence"]["jobs"] if j["kind"] == "mechanics")
        self.assertEqual(card["state"], "unsent")
        self.assertTrue(card["retry"])
        self.assertFalse(self.sent)
        self.retry(job)
        self.finish()
        self.assertEqual(self.sent, [job["source_id"]])

    def test_interrupted_save_does_not_acquire_fresh_authority(self):
        from workbench.operation_rounds import END
        from workbench.tests.resume_edge import service
        with patch.object(self.server.execution, "saved"):
            self.save()
        jobs = self.rows()
        self.server.shutdown()
        self.server.server_close()
        with service(self.workspace, self.counts) as restarted:
            self.server, self.api = restarted, restarted.instance
            self.assertEqual(set(restarted.execution.interrupted_evidence), {j["event_id"] for j in jobs})
            self.assertEqual(self.rows(), jobs)
            self.assertEqual(self.counts["dispatches"], 0)
            self.api.request("POST", END, {"action":"end"})
            for job in jobs:
                with self.assertRaises(ProjectError) as denied:
                    self.retry(job)
                self.assertEqual(denied.exception.code, "access_expired")
            self.assertEqual(self.counts["dispatches"], 0)


    def test_grill_adoption_runs_each_check_once_through_service(self):
        from workbench.execution import RUN_ROUTE
        from workbench.tests.artifact_catalog_edge import until
        from workbench.tests.test_gds_execution import native_text
        from workbench.tests.test_rule_check_lineage import _TEXT
        def respond(work, directory):
            if work.mechanics or work.pillars:
                return self.respond(work, directory)
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            if work.interview:
                key = work.interview["candidates"][0]["id"]
                from workbench.tests.dialogue_fixture import response
                return response(work)
            data = json.loads(native_text("completed","SKILL.md",artifacts=work.workflow.filenames)["text"])
            for item in data["artifacts"]:
                if item["name"]=="gdd.md":
                    item["markdown"] = GDD + "\nCore loop: Rotate and test.\n" + _TEXT
            return {"text":json.dumps(data)}
        self.server.execution.adapters["opencode"] = respond
        post = lambda route, **fields: self.api.request("POST", route, dict(self.scope, **fields))
        for workflow in ("gds-create-game-brief","gds-gdd"):
            task = post(RUN_ROUTE, operation_id=workflow, workflow_id=workflow, base_revision=0, prompt="Harbor")
            until(lambda: not self.server.execution.running)
        first = self.finish()[0]
        stage = dict(stage_task=task["task_id"])
        offer = post(interviews.ROUTE, **stage)
        stage.update(revision=0, interview_id=offer["id"])
        def act(state, action, **fields):
            return post(interviews.ROUTE, **stage, version=state["version"], operation_id=action, action=action, **fields)
        state = act(offer, "accept", version_id=first["version_id"])
        post(interviews.NEXT_ROUTE, interview_id=state["id"],version=state["version"],operation_id="ask",base_revision=0)
        until(lambda: not self.server.execution.running)
        state = post(interviews.ROUTE, stage_task=task["task_id"])
        question = dict(question_id=state["asked"][0]["id"])
        state = act(state,"answer", **question,answer="Rotate and reset")
        self.assertEqual(len(self.rows()), 2)
        adopted = lambda: act(state, "adopt", **question, version_id=first["version_id"])
        self.assertEqual(adopted(), adopted())
        jobs = self.finish(4)
        self.assertEqual([j["dispatches"] for j in jobs], [1]*4)
        self.assertEqual(self.report(jobs[-1])["save_evidence"]["comparison"]["parent_version"], first["version_id"])
