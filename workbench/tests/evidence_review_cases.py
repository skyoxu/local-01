"""Service-level checks for save evidence boundaries (AD-10, ADR-0035)."""

from unittest.mock import patch

from workbench.tests.resume_edge import service


class ReviewCases:
    def test_automatic_mechanics_requires_its_exact_event(self):
        from threading import Event
        from workbench.tests.artifact_catalog_edge import until

        for revision, change in enumerate(("missing", "mismatch")):
            with self.subTest(change=change):
                entered = Event()

                def damaged(work, directory):
                    with self.server.project_index().project_transaction(**self.scope) as (db, _):
                        task = work.task["task_id"]
                        if change == "missing":
                            db.execute("DELETE FROM save_evidence WHERE task_id=?", (task,))
                        else:
                            db.execute("UPDATE save_evidence SET event_id=? WHERE task_id=?", ("f" * 64, task))
                    entered.set()
                    return self.respond(work, directory)

                self.server.execution.adapters["opencode"] = damaged
                self.save(op=change, revision=revision)
                self.assertTrue(entered.wait(6))
                until(lambda: not self.server.execution.running)
                with self.server.project_index().project_observation(**self.scope) as (db, *_):
                    row = db.execute("""SELECT t.diagnostic,r.uncertain,m.event_id FROM executor_mechanics m
                        JOIN executor_task t USING(workspace_id,project_id,task_id)
                        JOIN executor_run r USING(workspace_id,project_id,task_id,operation_id)
                        WHERE m.revision=?""", (revision + 1,)).fetchone()
                    self.assertEqual(tuple(row)[:2], ("evidence_changed", 0))
                    self.assertEqual(len(row["event_id"]), 64)
                self.assertFalse(self.sent)

    def test_manual_mechanics_does_not_require_an_automatic_receipt(self):
        from workbench.mechanics import MECHANICS_ROUTE
        from workbench.tests.artifact_catalog_edge import until
        with patch.object(self.server.execution, "saved"):
            self.save()
        source = self.rows()[0]["source_id"]
        self.api.request("POST", MECHANICS_ROUTE, dict(self.scope, operation_id="manual",
                         source_id=source, base_revision=1))
        until(lambda: not self.server.execution.running)
        self.assertEqual(self.sent, [source])

    def test_revise_generated_gdd_after_txt_uses_save_revision(self):
        import json
        from workbench import artifact_catalog, artifact_revisions
        from workbench.execution import RUN_ROUTE, EVENTS_ROUTE
        from workbench.tests.artifact_catalog_edge import until
        from workbench.tests.test_gds_execution import native_text
        from workbench.tests.test_mechanics import GDD

        def respond(work, directory):
            if work.mechanics or work.pillars:
                return self.respond(work, directory)
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            data = json.loads(native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)["text"])
            for item in data["artifacts"]:
                if item["name"] == "gdd.md":
                    item["markdown"] = GDD
            return {"text": json.dumps(data)}

        self.server.execution.adapters["opencode"] = respond
        post = lambda route, **fields: self.api.request("POST", route, dict(self.scope, **fields))
        read = lambda key: post(artifact_catalog.READ_ROUTE, version_id=key)["artifact"]
        for workflow in ("gds-create-game-brief", "gds-gdd"):
            post(RUN_ROUTE, operation_id=workflow, workflow_id=workflow, base_revision=0, prompt="Harbor")
            until(lambda: not self.server.execution.running)
        initial, _ = self.finish()
        root = read(initial["version_id"])
        self.save(GDD + "\nImported")
        self.finish(4)
        fields = dict(artifact_revisions._ref(root), operation_id="revise-root", markdown=GDD + "\nRevised")
        draft = post(artifact_revisions.ROUTE, **fields)["artifact"]
        self.assertEqual(draft["base_revision"], 1)
        jobs = self.finish(6)
        self.assertEqual([job["dispatches"] for job in jobs], [1] * 6)
        current = jobs[-1]
        self.assertEqual(current["source_revision"], 1)
        self.assertEqual(current["parent_source"], initial["source_id"])
        self.assertEqual(self.report(initial)["source_status"], "historical")
        self.assertEqual(self.report(current)["save_evidence"]["version_id"], draft["version_id"])
        options = post(EVENTS_ROUTE, cursor=0)["design_inputs"]
        new = next(i for i in options if i["id"] == current["source_id"])
        self.assertFalse(new.get("edit_blocked"))
        self.assertEqual(new["revision"], 1)
        self.assertEqual(read(root["version_id"])["base_revision"], 0)
        parent, = read(draft["version_id"])["lineage"]["sources"]
        self.assertEqual(parent["version_id"], root["version_id"])
        self.assertEqual(parent["sha256"], root["sha256"])
        self.save(GDD + "\nLater", "later", 1)
        self.finish(8)
        self.assertEqual(post(artifact_revisions.ROUTE, **fields)["artifact"], draft)
        self.assertEqual(len(self.rows()), 8)

    def test_failed_layer_precheck_never_counts_as_evaluation(self):
        from workbench import rule_checks
        with patch.object(rule_checks, "load_source", side_effect=ValueError("unavailable")):
            self.save()
            jobs = self.wait_for(lambda rows: rows[0]["state"] == "failed" and rows[1]["state"] == "completed")
        self.assertEqual(jobs[0]["dispatches"], 0)
        self.retry(jobs[0])
        self.assertEqual(self.finish()[0]["dispatches"], 1)

    def test_service_edit_evaluates_once_and_keeps_lineage(self):
        import json
        from workbench import rule_checks
        from workbench.tests.test_mechanics import GDD
        from workbench.tests.test_rule_check_lineage import _TEXT

        self.save(GDD + "\n" + _TEXT)
        first, _ = self.finish()
        updated = GDD + "\n" + _TEXT.replace("10 | 件", "11 | 件")
        with patch.object(rule_checks, "_evaluate", wraps=rule_checks._evaluate) as evaluate:
            self.save(updated, "edit", 1, first["source_id"])
            jobs = self.finish(4)
            self.save(updated, "edit", 1, first["source_id"])
            evaluate.assert_called_once()
        with self.server.project_index().project_observation(**self.scope) as (db, *_):
            payload = db.execute("SELECT payload FROM local_gdd_check_edit WHERE source_id=?",
                                 (jobs[2]["source_id"],)).fetchone()
            layers = json.loads(payload[0])["layers"]
            self.assertEqual(layers["G4"]["status"], "stale")
            self.assertEqual(layers["G2"]["evidence_origin"]["result_id"], first["result_id"])
        self.assertEqual(self.report(jobs[2])["layers"]["G4"]["status"], "issue")

    def test_expired_gdd_grant_rolls_back_final_save_and_both_events(self):
        from workbench import operation_access, save_evidence
        from workbench.execution import RUN_ROUTE
        from workbench.tests.artifact_catalog_edge import until
        from workbench.tests.test_gds_execution import native_text

        def respond(work, _):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            return native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)

        register = save_evidence.register
        def expire(*args):
            register(*args)
            operation_access.participation().end()

        self.server.execution.adapters["opencode"] = respond
        with patch.object(save_evidence, "register", side_effect=expire) as registered:
            for workflow in ("gds-create-game-brief", "gds-gdd"):
                task = self.api.request("POST", RUN_ROUTE, dict(self.scope, operation_id=workflow,
                                        workflow_id=workflow, base_revision=0, prompt="Harbor"))
                until(lambda: not self.server.execution.running)
            registered.assert_called_once()
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.counts["dispatches"], 2)
        with self.server.project_index().project_observation(**self.scope) as (db, *_):
            self.assertIsNone(db.execute("SELECT 1 FROM executor_parent_result WHERE task_id=?",
                                         (task["task_id"],)).fetchone())

    def test_restart_active_receipt_is_observed_without_dispatch(self):
        with patch.object(self.server.execution, "_schedule"):
            self.save()
            jobs = self.wait_for(lambda rows: rows[-1]["state"] == "running")
        job = jobs[-1]
        with self.server.project_index().project_transaction(**self.scope) as (db, _):
            db.execute("UPDATE executor_run SET pid=123, created=456 WHERE task_id=?", (job["task_id"],))
        self.server.shutdown()
        self.server.server_close()
        with patch("workbench.execution_runs.process_state", return_value="active") as inspect:
            with service(self.workspace, self.counts) as restarted:
                self.server = restarted
                inspect.assert_any_call(123, 456)
                self.assertEqual(restarted.execution.interrupted_evidence[job["event_id"]], "running")
                self.assertEqual(self.rows(), jobs)
                self.assertEqual(self.counts["dispatches"], 0)
