"""Preflight review regressions (AD-7/8/11, ADR-0031/32/35)."""

import unittest
from unittest.mock import patch

from workbench import delivery_receipts, execution_runs
from workbench.native import NativeOutcome
from workbench.tests.test_delivery_preflight import ServiceFixture, answer


class ReviewTests(ServiceFixture, unittest.TestCase):
    def test_staged_review_after_round_end_needs_new_operator_review(self):
        from workbench import operation_rounds
        from workbench.paths import ProjectError
        self.selected_tree()
        self.provider = lambda work: answer(work, "conflict")
        with patch.object(delivery_receipts, "publish", side_effect=NativeOutcome("paused", "outcome_unknown")):
            pending = self.run_review("interrupted")
        self.assertTrue(pending["reconcile"])
        self.instance.request("POST", operation_rounds.END, {"action": "end"})
        fresh = self.get()["preflight"]
        self.assertEqual(fresh["reason"], "pending_receipt")
        self.assertEqual(self.run_review("join")["operation_id"], "interrupted")
        self.assertEqual(len(self.calls), 1)
        control = dict(self.address, task_id=fresh["task_id"], operation_id="interrupted",
                       generation=0, action="reconcile")
        result = self.instance.request("POST", execution_runs.CONTROL_ROUTE, control)
        self.assertEqual(result["status"], "completed")
        state = self.get()["preflight"]
        self.assertEqual((state["status"], state["covered"]), ("ready", 3))
        self.assertNotIn("review_id", state)
        with self.assertRaises(ProjectError) as old:
            self.run_review("interrupted")
        self.assertEqual(old.exception.code, "operation_conflict")
        current = self.run_review("new-round", budget=False)
        self.assertEqual((current["status"], current["requested"]), ("conflict", 0))
        self.assertEqual(len(self.calls), 1)

    def test_reselect(self):
        self.selected_tree()
        with patch.object(delivery_receipts, "publish", side_effect=NativeOutcome("paused", "outcome_unknown")):
            original = self.run_review("pending")
        self.change(2, "directory")
        restored = self.change(3, "root", version_id=self.root_id)
        for state in (restored["preflight"], self.run_review("joined")):
            self.assertTrue(state["reconcile"])
            self.assertEqual(state["task_id"], original["task_id"])
            self.assertEqual(state["operation_id"], "pending")
        self.instance.request("POST", execution_runs.CONTROL_ROUTE, dict(self.address, task_id=state["task_id"],
                              operation_id=state["operation_id"], generation=0, action="reconcile"))
        after = self.get()["preflight"]
        self.assertEqual((after["status"], after["covered"]), ("ready", 3))
        self.assertNotIn("review_id", after)
        self.assertEqual(self.run_review("manual", budget=False)["status"], "passed")
        self.assertEqual(len(self.calls), 1)

    def test_partial(self):
        self.selected_tree()
        def add_unknown(checks, _):
            checks.append(dict(checks[0], finding="uncertain", decision="Unresolved second issue"))
        self.provider = lambda w: answer(w, "conflict", change=add_unknown)
        first = self.run_review("partial")
        self.assertEqual((first["status"], first["covered"]), ("incomplete", 2))
        old, = [i for i in first["findings"] if i["finding"] == "conflict"]
        self.provider = answer
        second = self.run_review("more")
        self.assertEqual((second["status"], second["requested"]), ("conflict", 1))
        self.assertIn(old, second["findings"])
        self.run_review("exclude", action="exclude", id=old["id"], side="left",
                        quote=old["left"]["excerpt"], reason="The modes have different scopes.")
        self.assertEqual(self.run_review("again", budget=False)["status"], "passed")
        self.assertEqual(len(self.calls), 2)

    def _grill_dispatch(self, *, expire=False):
        import json
        from workbench import interviews, operation_access
        from workbench.tests.artifact_catalog_edge import until
        self.selected_tree()
        self.provider = lambda w: answer(w, "conflict")
        self.run_review("find-conflict")
        state, = self.get()["issue_interviews"].values()
        active = self.instance.request("POST", interviews.ROUTE, dict(self.address, operation_id="open",
            action="accept", stage_task=state["offer"]["task_id"], interview_id=state["id"], version=0,
            revision=state["project_revision"], version_id=self.root_id))
        def respond(work):
            if expire:
                operation_access.participation().end()
            question, = work.interview["candidates"]
            from workbench.tests.dialogue_fixture import response
            return response(work)
        self.provider = respond
        task = self.instance.request("POST", interviews.NEXT_ROUTE, dict(self.address, operation_id="ask",
            interview_id=state["id"], version=active["version"], base_revision=state["project_revision"]))
        until(lambda: not self.server.execution.running)
        return state["id"], dict(self.address, action="reconcile", task_id=task["task_id"], operation_id="ask", generation=0)

    def test_round_expiry(self):
        from workbench import interviews
        identity, control = self._grill_dispatch(expire=True)
        fresh = self.get()
        self.assertNotIn("issue_interviews", fresh)
        self.assertNotEqual(fresh["preflight"]["status"], "passed")
        result = self.instance.request("POST", execution_runs.CONTROL_ROUTE, control)
        self.assertNotEqual(result["status"], "completed")
        with self.index.project_observation(**self.address) as (db, *_):
            original = interviews.lookup(db, self.store.scope, identity)
            self.assertFalse(original["asked"])
            self.assertFalse(db.execute("SELECT 1 FROM executor_parent_result WHERE task_id=?",
                                        (control["task_id"],)).fetchone())

    def test_round_recovery(self):
        with patch("workbench.interview_rounds.publish", side_effect=NativeOutcome("paused", "outcome_unknown")):
            identity, control = self._grill_dispatch()
        result = self.instance.request("POST", execution_runs.CONTROL_ROUTE, control)
        self.assertEqual(result["status"], "completed")
        restored, = self.get()["issue_interviews"].values()
        self.assertEqual((restored["id"], len(restored["asked"]), len(self.calls)), (identity, 1, 2))

    def test_short_values_keep_their_heading_and_original_coordinates(self):
        import json
        from workbench import delivery_preflight as preflight
        body = "Core loop: Rotate and test.\n## 玩家人数\n\n1 人\n## Network\nLAN\n## Notes\nunrelated\n"
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", body):
            self.selected_tree()
        with patch.object(preflight, "RULE", "cross-file-3"):
            self.assertEqual(self.run_review("legacy")["status"], "passed")
        self.assertEqual(self.get()["preflight"]["covered"], 0)
        self.assertEqual(self.run_review("current")["status"], "passed")
        payload = json.loads(self.calls[-1].model_prompt.split("\n", 1)[1])
        brief, = [s["lines"] for s in payload["sources"].values() if s["type"] == "brief.md"]
        self.assertEqual(brief, {"2": "Core loop: Rotate and test.", "3": "## 玩家人数",
                                 "5": "1 人", "6": "## Network", "7": "LAN"})
        self.assertEqual(preflight._excerpts(body, "domain-research.md"), {})

    def test_unknown_player_count_is_not_clearance(self):
        text = "Core loop: Rotate and test.\n## 玩家人数\n~~~\n1 人\n~~~\n## Notes\nunrelated\n"
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", text):
            self.selected_tree()
        report = self.run_review("missing-value")
        self.assertEqual(report["reason"], "local")
        self.assertTrue(any(i["actual"] == "missing_design_value" and i["location"] == "content/3"
                            for i in report["issues"]))
        self.assertFalse(self.calls)

    def test_research_preserves_explicit_requirements(self):
        from workbench import delivery_preflight as preflight
        body = "调查样本中，80% 的玩家使用手机。\n游玩方式：固定 1 人\n设计要求：无需网络"
        self.assertEqual(preflight._excerpts(body, "domain-research.md"),
                         {2: "游玩方式：固定 1 人", 3: "设计要求：无需网络"})

    def test_background_is_bound_without_semantic_pairs_and_decisions_still_compare(self):
        import json
        from workbench import artifact_lineage, project_options
        from workbench.design_projection import gds_evidence_result
        from workbench.execution import ExecutionIntent

        self.index.set_executor(self.store.name, self.store.project_id, "codex")
        self.ready()
        project_options.request(self.index, dict(self.address, scope="research", action="start",
                                                 operation_id="start", generation=0))
        root = next(i for i in self.catalog() if i["version_id"] == self.root_id)

        def record(op, text):
            request = dict(self.address, operation_id=op, base_revision=1, prompt="Harbors",
                           workflow_id="gds-domain-research")
            task, _ = self.store.register(ExecutionIntent.from_payload(request, resume=False))
            task = self.store.transition(task, "running", session_id="synthetic-" + op)
            url = "https://example.com/harbor/" + op
            result = {**gds_evidence_result(task, [], []), "citations": [url], "workflow_step": "final"}
            self.store.complete(task, result, (("domain-research.md", f"# Survey\n{text}\nSee [port]({url})."),))
            return next(i for i in self.catalog() if i["operation_id"] == op)

        def link(item):
            artifact_lineage.reuse(self.store, dict(self.address, operation_id="link-" + item["operation_id"],
                verified=True, target=artifact_lineage.reference(root), source=artifact_lineage.reference(item)))

        fact = "调查样本中，80% 的玩家使用手机。"
        decision = "Design constraint: campaign must also work offline."
        background = record("survey", fact)
        mixed = record("mixed", fact + "\n" + decision)
        broken = record("broken", fact + "\n[Missing](unknown.md)")
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(0, "root", version_id=self.root_id)
        original = self.change(1, "match")
        link(background)
        view = self.change(2, "match")
        self.assertNotEqual(original["combination_id"], view["combination_id"])
        self.assertIn(background["version_id"], [f["version_id"] for f in view["files"]])
        self.assertEqual(view["preflight"]["status"], "ready")
        self.assertEqual(self.calls, [])
        result = self.run_review("facts")
        self.assertEqual((result["status"], result["covered"]), ("passed", 3))
        self.assertNotIn("domain-research.md", self.calls[0].model_prompt)
        link(mixed)
        view = self.change(3, "match")
        self.assertFalse(view["owner"]["can_confirm"])
        result = self.run_review("mixed-review")
        self.assertEqual((result["status"], result["covered"]), ("passed", 6))
        payload = json.loads(self.calls[-1].model_prompt.split("\n", 1)[1])
        self.assertEqual([s["lines"] for s in payload["sources"].values()
                          if s["type"] == "domain-research.md"], [{"3": decision}])
        link(broken)
        view = self.change(4, "match")
        self.assertTrue(any(i["actual"] == "unresolved_reference" for i in view["preflight"]["issues"]))
        self.assertEqual(len(self.calls), 2)

    def test_excerpts(self):
        import json
        from workbench import artifact_lineage, project_options
        from workbench.design_projection import gds_evidence_result
        from workbench.execution import ExecutionIntent
        self.index.set_executor(self.store.name, self.store.project_id, "codex")
        self.ready()
        project_options.request(self.index, dict(self.address, scope="research", action="start",
                                                 operation_id="start", generation=0))
        payload = dict(self.address, operation_id="used", base_revision=1, prompt="Public harbors",
                       workflow_id="gds-domain-research")
        task, _ = self.store.register(ExecutionIntent.from_payload(payload, resume=False))
        task = self.store.transition(task, "running", session_id="synthetic-used")
        link = "https://example.com/harbor"
        result = {**gds_evidence_result(task, [], []), "citations": [link], "workflow_step": "final"}
        background = "".join(f"Survey {i} on player demographics, local census and markets.\n" for i in range(650))
        decision = "Design constraint: campaign must also work offline."
        text = f"# Study\n{background}{decision}\nSee [harbor]({link})."
        self.store.complete(task, result, (("domain-research.md", text),))
        root = next(i for i in self.catalog() if i["version_id"] == self.root_id)
        used = next(i for i in self.catalog() if i["operation_id"] == "used")
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="use-report", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(used)))
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(0, "root", version_id=self.root_id)
        self.change(1, "match")
        report = self.run_review("excerpts")
        self.assertEqual(report["status"], "passed", report)
        prompt = self.calls[0].model_prompt
        self.assertNotIn("demographics", prompt)
        self.assertNotIn("团队也考虑", prompt)
        self.assertEqual(prompt.count("先支付盐币并翻牌"), 1)
        sources = json.loads(prompt.split("\n", 1)[1])["sources"]
        docs = {d["type"]: d["lines"] for d in sources.values()}
        self.assertEqual(docs["domain-research.md"], {"652": decision})
        for n, ref in docs["mechanics"].items():
            self.assertEqual(ref["line"], int(n))
            self.assertEqual(sources[ref["source"]]["lines"][n], self.gdd.splitlines()[int(n)-1])
        self.assertEqual(report["covered"], 6)

    def test_relevant_limit(self):
        text = "".join(f"Rule {i}: offline players must pay {i+1} coins to unlock the next port.\n"
                       for i in range(540))
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", text):
            self.selected_tree()
        self.assertEqual(self.run_review("limit")["reason"], "coverage")
        self.assertFalse(self.calls)

    def test_long_quote(self):
        from workbench.delivery_semantics import exclusion
        from workbench.paths import ProjectError
        ref = dict(version_id="root", sha256="a"*64, line=12, excerpt="𠮷"*650+"Only one player allowed.")
        issue = dict(id="dispute", finding="conflict", left=ref, right=dict(ref, line=43, version_id="brief"))
        body = dict(id="dispute", side="right", reason="Tutorial only", quote=ref["excerpt"][-300:],
                    offset=len(ref["excerpt"])-300)
        saved = exclusion(body, [issue])
        self.assertEqual((saved["version_id"], saved["line"]), ("brief", 43))
        for change in (dict(quote="Only"), dict(offset=-1), dict(offset=body["offset"]-1), dict(offset=True)):
            with self.assertRaises(ProjectError):
                exclusion({**body, **change}, [issue])


class AttachmentTests(ServiceFixture, unittest.TestCase):
    gdd = ServiceFixture.gdd + "[Notes](assets/notes.txt)\r\n[Rules](missing.md)\r\n"

    def test_attachment_sources(self):
        from hashlib import sha256
        data = b"Rules for the harbor.\n[More](missing.txt)\n"
        (self.project / "assets/notes.txt").write_bytes(data)
        self.selected_tree()
        failed = self.run_review("attachment")
        self.assertEqual(failed["reason"], "local")
        self.assertFalse(self.calls)
        by_name = {i["filename"]: i for i in failed["issues"] if i.get("line")}
        self.assertEqual(by_name["gdd.md"]["version_id"], self.root_id)
        item = by_name["assets/notes.txt"]
        digest = sha256(data).hexdigest()
        key = sha256(f"{self.source['id']}/assets/notes.txt/{digest}".encode()).hexdigest()
        self.assertEqual((item["version_id"], item["source_id"], item["sha256"], item["line"]), (key, key, digest, 2))
