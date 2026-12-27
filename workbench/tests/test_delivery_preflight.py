"""11.2 Deterministic checks over isolated project publications (AD-11, ADR-0031/32/35)."""

from copy import deepcopy
import unittest

from workbench import delivery_preflight as review, delivery_selection as selection, save_evidence
from workbench.tests.test_delivery_match import DeliveryFixture


class PreflightFixture(DeliveryFixture):
    def change(self, generation, action, **fields):
        data = dict(self.address, generation=generation, action=action, operation_id="choose-" + str(generation), **fields)
        return self.instance.request("POST", selection.CHANGE, data)

    def selected_tree(self):
        self.ready()
        self.change(0, "root", version_id=self.root_id)
        return self.change(1, "match")

    def local(self, alter=None):
        with self.index.project_observation(**self.address) as (db, project, path, _):
            view, combination = selection.current(db, self.store.scope, project, path)
            if alter:
                combination = deepcopy(combination)
                alter(combination)
                view["combination_id"] = save_evidence.digest(combination["binding"])
            return review.inspect(db, self.store.scope, project, view, combination)


from workbench.tests.test_rule_check_lineage import _DBT
from workbench.tests.test_rule_check_led import HEADER, CAPACITY


class NumericWarnings(PreflightFixture, unittest.TestCase):
    gdd = DeliveryFixture.gdd.replace("G2: not applicable - No shared values.", "").replace(
        "G4: not applicable - No compound calculations.", "") + _DBT.replace("consumer | 2", "consumer | 9") + HEADER + CAPACITY

    def test_warn_without_blocking_selection_and_preflight(self):
        view = self.selected_tree()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertEqual(view["prototype"]["blockers"], 0)
        for key in ("G2","G4"):
            self.assertEqual(view["prototype"]["layers"][key], "warning")
        issues, plan = self.local()
        self.assertEqual(issues, [])
        self.assertIsNotNone(plan)


class LocalTests(PreflightFixture, unittest.TestCase):
    def test_only_members_not_other_ux_choices_and_no_authority(self):
        self.selected_tree()
        group = self.save_ux()
        issues, plan = self.local()
        self.assertEqual(issues, [])
        self.assertEqual(len(plan["refs"]), 3)
        self.assertEqual({p["focus"] for p in plan["pairs"].values()},
                         {"brief/gdd", "interaction/rules", "cross-file"})
        self.change(2, "select", kind="ux", id=group)
        issues, chosen = self.local()
        self.assertEqual(issues, [])
        self.assertEqual(len(chosen["pairs"]), 10)
        self.assertTrue(plan["pairs"].keys() <= chosen["pairs"].keys())
        self.damage(group)
        issues, plan = self.local()
        self.assertIsNone(plan)
        self.assertEqual(issues[0]["native_name"], "EXPERIENCE.md")
        self.assertTrue(issues[0]["version_id"])

    def test_all_structural_differences_have_locations(self):
        self.selected_tree()
        self.change(2, "select", kind="ux", id=self.save_ux())

        def alter(result):
            binding = result["binding"]
            binding["members"][0].update(native_name="other", sha256="a" * 64)
            binding["layers"]["G3"]["status"] = "unknown"
            binding["pins"]["ux"]["id"] = "mismatched"
            binding["pins"]["brief"]["files"][0] = dict(binding["pins"]["brief"]["files"][0], version_id="lost")
            fact = result["report"]["combination"]["mechanics"]["mechanisms"][0]["facts"][0]
            fact.update(quantity_id="missing", depends_on=["lost"])

        issues, plan = self.local(alter)
        self.assertIsNone(plan)
        self.assertTrue({"native_name", "sha256", "G3"} <= {i["location"] for i in issues})
        self.assertTrue({"unknown_reference", "group_mismatch", "unknown_parameter", "unknown_fact",
                         "digest_mismatch"} <= {i["actual"] for i in issues}, issues)
        self.assertTrue(all(i["filename"] and i["version_id"] and i["action"] for i in issues))


def answer(work, finding="consistent", category="design", *, change=None):
    import json
    payload = json.loads(work.model_prompt.split("\n", 1)[1])
    checks = []
    for key, pair in payload["pairs"].items():
        a, b = [payload["sources"][pair[side]] for side in ("left", "right")]
        left, right = [int(next(iter(i["lines"]))) for i in (a, b)]
        checks.append(dict(pair=key, finding=finding if not checks else "consistent", category=category,
                           left=left, right=right, decision="Connectivity", reason="Compare play requirements",
                           needs_creator_decision=finding in ("conflict", "uncertain") and not checks,
                           action="Verify offline or online play"))
    if change:
        change(checks, payload)
    return {"text": json.dumps(dict(checks=checks))}


class ServiceFixture(PreflightFixture):
    def setUp(self):
        super().setUp()
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.calls = []
        self.provider = answer
        self.server.execution.adapters = dict(opencode=self.reply)

    def reply(self, work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        work.before_send(running=True)
        self.calls.append(work)
        return self.provider(work)

    def get(self):
        return self.instance.request("POST", selection.READ, self.address)

    def run_review(self, op, *, wait=True, budget=True, tree=None, **other):
        from workbench.tests.artifact_catalog_edge import until
        tree = tree or self.get()
        body = dict(self.address, generation=tree["generation"], combination_id=tree.get("combination_id"),
                    operation_id=op, action="review", interview="skip", budget=budget)
        if other:
            del body["interview"], body["budget"]
            body.update(other)
        result = self.instance.request("POST", review.ROUTE, body)
        if wait and result["status"] == "running":
            until(lambda: not self.server.execution.running)
            return self.get()["preflight"]
        return result


class ServiceTests(ServiceFixture, unittest.TestCase):
    def test_budget_and_local_failure_then_positive_receipt_reuse_and_generation(self):
        from workbench import delivery_receipts as ledger
        from workbench.paths import ProjectError
        self.assertEqual(self.run_review("none")["reason"], "local")
        tree = self.selected_tree()
        self.assertEqual(self.run_review("short", budget=False)["reason"], "budget")
        self.assertFalse(self.calls)
        first = self.run_review("approved")
        self.assertNotIn("preflight_history", self.get())
        self.assertEqual(first["status"], "passed", first)
        self.assertEqual(self.run_review("approved"), first)
        again = self.run_review("check", budget=False)
        self.assertEqual((again["requested"], again["reused"]), (0, 3))
        self.assertEqual(len(self.calls), 1)
        def guard():
            with self.index.project_observation(**self.address) as (db, row, path, _):
                return ledger.require_passed(db, self.store.scope, row, path, 2, tree["combination_id"], again["review_id"])
        self.assertEqual(guard(), again)
        self.change(2, "directory")
        restored = self.change(3, "root", version_id=self.root_id)
        self.assertEqual(restored["preflight"]["status"], "ready")
        with self.assertRaises(ProjectError):
            guard()
        self.assertEqual(self.run_review("back", budget=False)["status"], "passed")
        self.assertEqual(len(self.calls), 1)

    def test_numeric_advice_is_not_a_design_conflict(self):
        self.selected_tree()
        self.provider = lambda work: answer(work, "conflict", "numeric")
        report = self.run_review("numeric")
        self.assertIn("preference", [i["finding"] for i in report["findings"]])
        self.assertEqual(report["status"], "passed")

    def test_conflict_exclusion_recheck_and_preference_only(self):
        from workbench.paths import ProjectError
        self.selected_tree()
        self.provider = lambda work: answer(work, "conflict")
        report = self.run_review("conflict")
        self.assertEqual(report["status"], "conflict", report)
        issue = next(i for i in report["findings"] if i["finding"] == "conflict")
        fields = dict(action="exclude", id=issue["id"], side="left", reason="Optional mode only")
        with self.assertRaises(ProjectError) as error:
            self.run_review("unverified", quote="Wrong", **fields)
        self.assertEqual(error.exception.code, "preflight_evidence_required")
        self.assertEqual(self.run_review("reason", quote=issue["left"]["excerpt"], **fields)["reason"], "recheck")
        self.assertEqual(self.run_review("again", budget=False)["status"], "passed")
        self.assertEqual(len(self.calls), 1)
        self.provider = lambda work: answer(work, "conflict", "pillar")
        self.change(2, "select", kind="ux", id=self.save_ux())
        self.assertEqual(self.run_review("codex-denied")["reason"], "opencode_required")
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        updated = self.run_review("increment")
        self.assertEqual((updated["requested"], updated["reused"]), (7, 3))
        self.assertIn("preference", [i["finding"] for i in updated["findings"]])
        self.assertEqual(updated["status"], "conflict")
        self.assertEqual(len(self.calls), 2)

    def test_missing_coverage_wrong_location_unavailable_and_uncertain(self):
        from workbench.native import NativeOutcome
        self.selected_tree()
        def unavailable(work):
            raise NativeOutcome("unavailable", "model_call_failed")
        for n, (provider, reason) in enumerate([
                (unavailable, "model_call_failed"),
                (lambda w: answer(w, change=lambda checks, _: checks.pop()), "preflight_unverified"),
                (lambda w: answer(w, change=lambda checks, _: checks[0].update(left=500)), "preflight_unverified"),
                (lambda w: answer(w, "uncertain"), "uncertain")]):
            self.provider = provider
            outcome = self.run_review("fail-" + str(n))
            self.assertEqual(outcome.get("reason"), reason, outcome)
            self.assertEqual(self.get()["preflight"]["status"], "incomplete")
        self.provider = lambda work: answer(work, "conflict", "style")
        result = self.run_review("style")
        self.assertEqual((result["requested"], result["status"]), (1, "passed"))
        self.assertEqual(len(self.calls), 5)

    def test_concurrent_reconnect_late_reply_and_old_request(self):
        from threading import Event
        from workbench.paths import ProjectError
        first = self.selected_tree()
        sent, release = Event(), Event()
        def wait_for_change(work):
            sent.set()
            release.wait(15)
            return answer(work)
        self.provider = wait_for_change
        try:
            self.run_review("original", wait=False)
            self.assertTrue(sent.wait(5), self.get())
            for op in ("second", "original"):
                pending = self.run_review(op, wait=False)
                self.assertEqual((pending["status"], pending["operation_id"]), ("running", "original"))
            self.change(2, "directory")
            self.change(3, "root", version_id=self.root_id)
            with self.assertRaises(ProjectError) as caught:
                self.run_review("stale", tree=first)
            self.assertEqual(caught.exception.code, "delivery_changed")
        finally:
            release.set()
        from workbench.tests.artifact_catalog_edge import until
        until(lambda: not self.server.execution.running)
        self.assertNotEqual(self.get()["preflight"]["status"], "passed")
        self.assertEqual(len(self.calls), 1)


    def test_timeout_only_reconciles_and_ambiguous_outcome_never_resends(self):
        from workbench.native import NativeOutcome
        self.selected_tree()
        def timeout(work):
            raise NativeOutcome("paused", "outcome_unknown")
        self.provider = timeout
        self.assertEqual(self.run_review("slow")["reason"], "outcome_unknown")
        self.assertTrue(self.run_review("another")["reconcile"])
        self.assertEqual(len(self.calls), 1)

    def test_authority_rechecked_at_dispatch_and_stale_rule_fingerprint(self):
        from unittest.mock import patch
        self.selected_tree()
        first = self.run_review("first")
        self.assertEqual(first["status"], "passed")
        self.server.rounds.enter(self.server.rounds.epoch, "b"*64)
        with patch.object(review, "RULE", "next"):
            self.assertEqual(self.get()["preflight"]["covered"], 0)
            def revoked(work, _):
                from workbench import operation_access
                work.transition("session_ready", session_id="ses_" + work.task["task_id"])
                token = operation_access._current.set(self.server.rounds.enter(self.server.rounds.epoch, "a"*64))
                try:
                    work.before_send(running=True)
                    raise AssertionError("Observer cannot dispatch.")
                finally:
                    operation_access._current.reset(token)
            self.server.execution.adapters["opencode"] = revoked
            self.assertEqual(self.run_review("blocked")["reason"], "dispatch_not_sent")
        self.assertEqual(len(self.calls), 1)

    def test_only_live_user_decisions_have_distinct_sessions(self):
        from workbench.delivery_grill import offers
        self.selected_tree()
        def classify(rows, payload):
            rows[0].update(finding="conflict", needs_creator_decision=True)
            rows[1].update(finding="uncertain", needs_creator_decision=True)
            rows[2].update(finding="uncertain", needs_creator_decision=False)
        self.provider = lambda w: answer(w, change=classify)
        self.assertEqual(self.run_review("mixed")["reason"], "uncertain")
        tree = self.get()
        states = tree["issue_interviews"]
        self.assertEqual(len(states), 2)
        self.assertEqual(len({s["id"] for s in states.values()}), 2)
        for key, state in states.items():
            self.assertEqual(state["offer"]["context"]["issue"]["id"], key)
        for issue in tree["preflight"]["findings"]:
            if issue.get("needs_creator_decision"):
                issue["exclusion"] = {"reason": "different modes"}
        self.assertFalse(list(offers(self.store.scope, {}, tree)))

    def test_optional_checkpoint_and_targeted_interview_return_without_edit(self):
        import json
        from workbench import interviews
        from workbench.tests.artifact_catalog_edge import until
        from workbench.paths import ProjectError
        self.selected_tree()
        def act(session, action, **kwargs):
            return self.instance.request("POST", interviews.ROUTE, dict(self.address, stage_task=session["offer"]["task_id"],
                interview_id=session["id"], revision=session["project_revision"], version=session["version"],
                operation_id=action + session["id"], action=action, **kwargs))
        original = self.get()
        self.assertNotIn("issue_interviews", original)
        self.provider = lambda work: answer(work, "conflict")
        self.assertEqual(self.run_review("dispute")["status"], "conflict")
        failed, = self.get()["issue_interviews"].values()
        active = act(failed, "accept", version_id=self.root_id)
        from workbench.tests.dialogue_fixture import response
        self.provider = lambda w: response(w, question="Connectivity 适用于哪个模式？")
        self.instance.request("POST", interviews.NEXT_ROUTE, dict(self.address, operation_id="question",
            interview_id=active["id"], base_revision=active["project_revision"], version=active["version"]))
        until(lambda: not self.server.execution.running)
        asked, = self.get()["issue_interviews"].values()
        question, = asked["asked"]
        self.assertEqual(len(question["sources"]), 2)
        self.assertIn("Connectivity", question["decision"])
        paused = act(asked, "pause")
        resumed = act(paused, "resume")
        done = act(resumed, "answer", question_id=question["id"], answer="Different modes")
        with self.assertRaises(ProjectError):
            act(done, "adopt", version_id=self.root_id, question_id=question["id"])
        self.assertEqual(act(done, "end")["status"], "ended")
        tree = self.get()
        self.assertEqual(tree["combination_id"], original["combination_id"])
        issue = next(i for i in tree["preflight"]["findings"] if i["finding"] == "conflict")
        self.run_review("exclude", action="exclude", id=issue["id"], side="left",
                        quote=issue["left"]["excerpt"], reason="Different modes")
        self.assertEqual(self.run_review("again", budget=False)["status"], "passed")
        passed = self.get()
        self.assertNotIn("issue_interviews", passed)
        self.assertEqual(passed["preflight_history"], [dict(decision=question["decision"], answer="Different modes")])
        self.change(2, "directory")
        self.change(3, "root", version_id=self.root_id)
        self.assertEqual(self.run_review("new-selection", budget=False)["status"], "conflict")
        self.assertEqual(next(iter(self.get()["issue_interviews"].values()))["status"], "offered")
        self.run_review("new-exclusion", action="exclude", id=issue["id"], side="left",
                        quote=issue["left"]["excerpt"], reason="Different modes")
        self.assertEqual(self.run_review("new-review", budget=False)["status"], "passed")
        self.assertNotIn("preflight_history", self.get())
        self.assertEqual(len(self.calls), 2)

    def test_real_brief_revision_rechecks_only_its_two_associations(self):
        from workbench import artifact_revisions, artifact_lineage
        self.selected_tree()
        self.assertEqual(self.run_review("one")["status"], "passed")
        root = next(i for i in self.catalog() if i["version_id"] == self.root_id)
        first = next(i for i in self.catalog() if i["native_name"] == "brief.md")
        text = "---\nowner: unrelated_metadata\n---\nNew campaign: offline.\n```\nprivate_example\n```\n"
        second = artifact_revisions.save(self.store, dict(self.address, operation_id="alternate", markdown=text,
            **artifact_revisions._ref(first)))["artifact"]
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="confirm-alternate", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(second)))
        self.assertEqual(self.get()["preflight"]["status"], "passed")
        self.change(2, "select", kind="brief", id=second["version_id"])
        self.assertEqual(self.get()["preflight"]["status"], "ready")
        again = self.run_review("two")
        self.assertEqual((again["status"], again["requested"], again["reused"]), ("passed", 2, 1))
        prompt = self.calls[-1].model_prompt
        self.assertIn("New campaign", prompt)
        for excluded in ("unrelated_metadata", "private_example", "No shared values", "Rotate and test"):
            self.assertNotIn(excluded, prompt)
        self.assertEqual(self.run_review("three")["requested"], 0)
        self.assertEqual(len(self.calls), 2)

    def test_attachment_loss_and_oversize_do_not_dispatch(self):
        from unittest.mock import patch
        from workbench import delivery_semantics
        self.selected_tree()
        with patch.object(delivery_semantics, "MAX_INPUT", 16):
            self.assertEqual(self.run_review("large")["reason"], "coverage")
        (self.project / "assets" / "map.png").rename(self.project / "assets" / "map.hidden")
        state = self.run_review("missing")
        self.assertEqual(state["reason"], "local")
        self.assertTrue(any(i.get("line") == 15 for i in state["issues"]), state)
        self.assertFalse(self.calls)

    def test_recover_scoped_receipt_without_project_selection(self):
        from unittest.mock import patch
        from workbench import delivery_receipts, execution_runs, project_chat
        from workbench.native import NativeOutcome
        from workbench.tests.gds_publication_fixture import publish_brief, publish_draft
        from workbench.tests.test_delivery_inheritance import ExecutionIntent, WorkflowRequest
        self.index.set_executor(self.store.name, self.store.project_id, "codex")
        publish_brief(self.store, 1)
        task, _ = self.store.register(ExecutionIntent("parent", "Draft", 1, None, WorkflowRequest("gds-gdd", "draft", None)))
        task = self.store.transition(task, "running", session_id="fixture-parent")
        publish_draft(self.store, task, (("gdd.md", self.gdd), ("epics.md", "Players must reach the harbor."),
                                        ("decision-log.md", "Players must inspect the weather.")))
        root = next(i for i in self.catalog() if i["operation_id"] == "parent" and i["native_name"] == "gdd.md")
        self.source = dict(id=root["design_id"], revision=1)
        self.selected("local01-check-gdd", "--operation-id", "rules")
        self.save_mechanics()
        self.save_pillars()
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        address = self.address.copy()
        thread = "a"*32
        with self.index.project_transaction(**address) as (db, project):
            project_chat._initialize(db)
            db.execute("INSERT INTO project_chat_thread (workspace_id,project_id,thread_id) VALUES (?,?,?)",
                       (*self.store.scope, thread))
            db.execute("""INSERT INTO project_chat_turn(workspace_id,project_id,thread_id,task_id,
                       operation_id,source_id,kind) SELECT workspace_id,project_id,?,task_id,
                       operation_id,-1,'design' FROM executor_task""", (thread,))
        self.address["thread_id"] = thread
        tree = self.get()
        self.assertTrue(tree["eligible"], tree["gaps"])
        with patch.object(delivery_receipts, "publish", side_effect=NativeOutcome("paused", "outcome_unknown")):
            pending = self.run_review("interrupted-edition")
        self.assertEqual(pending["reason"], "outcome_unknown")
        self.instance.request("POST", execution_runs.CONTROL_ROUTE,
            dict(address, task_id=pending["task_id"], operation_id="interrupted-edition", generation=0, action="reconcile"))
        self.assertEqual(self.get()["preflight"]["status"], "passed")
        self.assertEqual(len(self.calls), 1)

    def test_large_interrupted_receipt_reconciled_without_second_dispatch(self):
        from unittest.mock import patch
        from workbench import delivery_receipts, execution_runs
        from workbench.native import NativeOutcome
        self.selected_tree()
        # Simulate a crash between validated staging and publication, with a transport body
        # larger than the generic native input readback cap.
        from workbench import delivery_semantics
        original = delivery_semantics.prompt
        def longer(plan, keys):
            return " " * 8300 + original(plan, keys)
        with patch.object(delivery_semantics, "prompt", longer):
            with patch.object(delivery_receipts, "publish", side_effect=NativeOutcome("paused", "outcome_unknown")):
                pending = self.run_review("pending")
            self.assertEqual(pending["reason"], "outcome_unknown")
            self.assertEqual(len(self.calls[0].prompt), 64)
            self.assertGreater(len(self.calls[0].model_prompt), 8192)
            self.instance.request("POST", execution_runs.CONTROL_ROUTE,
                dict(self.address, task_id=pending["task_id"], operation_id="pending", generation=0, action="reconcile"))
            self.assertEqual(self.get()["preflight"]["status"], "passed")
            self.assertEqual(len(self.calls), 1)

    def test_observer_sees_only_progress_and_cannot_use_clearance(self):
        from workbench import delivery_receipts, operation_access
        from workbench.paths import ProjectError
        tree = self.selected_tree()
        report = self.run_review("sample")
        self.server.rounds.enter(self.server.rounds.epoch, "b"*64)
        self.assertEqual(self.get()["preflight"]["review_id"], report["review_id"])
        observer = self.server.rounds.enter(self.server.rounds.epoch, "a"*64)
        token = operation_access._current.set(observer)
        try:
            with self.index.project_observation(**self.address) as (db, project, path, _):
                state = selection.observed(db, self.store.scope, project, path)
                self.assertEqual(state["preflight"], {"status":"passed"})
                self.assertNotIn("issue_interviews", state)
                self.assertNotIn("owner", state)
                with self.assertRaises(ProjectError) as blocked:
                    delivery_receipts.require_passed(db, self.store.scope, project, path, 2, tree["combination_id"],
                                                     report["review_id"])
                self.assertEqual(blocked.exception.code, "observer_only")
        finally:
            operation_access._current.reset(token)

    def test_narrative_and_ux_payload_and_origins(self):
        import json
        from workbench import project_options
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources
        from workbench.gds_sources import select_design_input
        self.ready()
        ux = self.save_ux()
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                operation_id="enable", generation=0))
        store, task = self.start("story", "narrative", workflow_id="gds-create-narrative", prompt="Draft story")
        with self.index.project_observation(**self.address) as (db, *_):
            docs = select_design_input(db, store.project_id, self.source["revision"], self.source["id"], store.scope[0])
        evidence = gds_evidence_sources(task, docs, None)
        files = [{k: ref[k] for k in ("source_id", "name", "sha256")} for ref in evidence]
        result = {**gds_evidence_result(task, evidence, []), "workflow_step": "fixture",
                  "selected_source": {"id": self.source["id"], "files": files}}
        story = "The keeper reveals the cost before the player pays."
        store.complete(task, result, (("narrative-design.md", "# Harbor\n" + story),))
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(0, "root", version_id=self.root_id)
        self.change(1, "match")
        tree = self.change(2, "select", kind="ux", id=ux)
        self.assertEqual(self.run_review("combined")["status"], "passed")
        work, = self.calls
        payload = json.loads(work.model_prompt.split("\n", 1)[1])
        findings = {i["pair"]: i for i in self.get()["preflight"]["findings"]}
        for focus, name, text in (("narrative/mechanics", "narrative-design.md", story),
                                  ("interaction/rules", "EXPERIENCE.md", "Confirm the route to see the cost.")):
            ids = {doc["type"]: key for key, doc in payload["sources"].items()}
            key, = [k for k, p in payload["pairs"].items() if p["focus"] == focus and
                    {p["left"], p["right"]} == {ids[name], ids["mechanics"]}]
            self.assertEqual(payload["sources"][ids[name]]["lines"]["2"], text)
            refs = {findings[key][s]["native_name"]: findings[key][s] for s in ("left", "right")}
            original, = [i for i in tree["members"] if i["native_name"] == name]
            self.assertEqual((refs[name]["version_id"], refs[name]["line"], refs[name]["excerpt"]),
                             (original["version_id"], 2, text))
            rule = refs["mechanics"]
            self.assertEqual((rule["version_id"], rule["evidence"]), (self.root_id, tree["pins"]["mechanics"]["id"]))
            self.assertIn(rule["line"], (12, 14))
            self.assertEqual(rule["excerpt"], self.gdd.splitlines()[rule["line"]-1])
