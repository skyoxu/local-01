"""Check scoped mechanics rechecks and their current-versus-historical boundary (AD-1, AD-3)."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from test_mechanics import FIXTURES, GDD, native_result, reference
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


class TargetedRevisionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=FIXTURES, prefix="mechanics-recheck-")))
        self.workspace_id = uuid4().hex
        self.index = ProjectIndex(self.root / "projects", self.workspace_id)
        project = self.index.create("Harbor")["project"]
        self.owner = {"name": project["name"], "project_id": project["id"]}
        self.store = ExecutionStore(self.index, project["name"], project["id"], self.workspace_id, self.root, "worker")
        self.first_source = self.edit(0, GDD)
        first, _ = self.register(self.first_source, 1, "extract")
        first = self.store.transition(first, "running", session_id="native")
        original = self.store.load_mechanics(first)
        self.store.complete(first, original.project(first, json.dumps(native_result(self.first_source))))
        self.initial = first["task_id"]

    def edit(self, revision, text):
        parent = self.index.open("Harbor")["project"]["design_inputs"][-1]["id"] if revision else None
        self.index.submit_intake("Harbor", self.owner["project_id"], IntakeSubmission(
            f"intake-{revision}", revision, IntakeContent.txt("design.txt", text.encode("utf-8")), parent))
        return self.index.open("Harbor")["project"]["design_inputs"][-1]["id"]

    def register(self, source_id, revision, operation, **extra):
        intent = ExecutionIntent.from_payload({**self.owner, "base_revision": revision, "operation_id": operation,
                                               "source_id": source_id, **extra}, resume=False, mechanics=True)
        return self.store.register(intent)

    def result(self, task_id):
        return self.store.parent_history({**self.owner, "task_id": task_id})["history"][0]

    @staticmethod
    def facts(result):
        return {fact["id"]: fact for item in result["mechanisms"] for fact in item["facts"]}

    @staticmethod
    def candidate(source):
        raw = native_result(source)
        item = raw["mechanisms"][0]
        selected = [fact for fact in item["facts"] if fact["id"] in ("cap", "feedback", "overflow")]
        selected[0]["source_refs"] = [reference(5, "背包最多放 12 件", source)]
        selected[2].update(status="explicit", kind="result", detail=None,
                           source_refs=[reference(11, "多出的战利品留在原地", source)])
        return {"mechanisms": [{**item, "facts": selected}], "quantities": []}

    def test_paragraph_scope_insertion_and_possible_answer_cannot_leave_old_evidence_current(self):
        edited = GDD.replace("背包最多放 10 件。", "背包最多放 10 件。\r\n这条上限仅限公会仓库。")
        edited += "\r\n多出的战利品留在原地。\r\n"
        self.edit(1, edited)
        revised = self.result(self.initial)
        facts = self.facts(revised)
        self.assertEqual(facts["cap"]["review_reason"], "anchor_changed")
        self.assertEqual(facts["feedback"]["evidence_status"], "needs_review")
        self.assertEqual(facts["overflow"]["evidence_status"], "needs_review")
        self.assertEqual(facts["map"]["evidence_status"], "verified")
        self.assertIn(6, revised["review_lines"])
        self.assertEqual(facts["cap"]["sources"], [])

    def assert_pinned(self, task_id):
        from unittest.mock import patch
        from workbench import handoff_evidence, save_evidence
        result = self.result(task_id)
        self.assertEqual(result["rule_hash"], save_evidence.rules("mechanics"))
        source = dict(result["source"], id=result["source"]["source_id"])
        with self.index.project_observation(**self.owner) as (db, *_):
            choices = lambda: handoff_evidence._mechanics(db, self.store.scope, source)
            self.assertIn(result["result_id"], choices())
            with patch.dict(save_evidence.MECHANICS_RULES, anchors="new-anchors"):
                self.assertFalse(choices())
            from workbench import mechanics_state
            result.pop("rule_hash")
            self.assertFalse(mechanics_state.history(db, self.store.scope, result)["current_revision"])

    def test_targeted_recheck_merges_only_affected_facts_and_resolves_old_question(self):
        self.assert_pinned(self.initial)
        revised = GDD.replace("10 件", "12 件") + "\r\n多出的战利品留在原地。\r\n"
        source_id = self.edit(1, revised)
        scope = {"review_task_id": self.initial}
        task, _ = self.register(source_id, 2, "review", **scope)
        self.assertEqual(self.register(source_id, 2, "review", **scope), (task, False))
        with self.assertRaisesRegex(ProjectError, "verified extraction"):
            self.register(source_id, 2, "other", review_task_id="a" * 32)
        task = self.store.transition(task, "running", session_id="native-review")
        source = self.store.load_mechanics(task)
        data = json.loads(source.prompt("").split("\n", 1)[1])
        self.assertEqual({line[0] for line in data["lines"]}, {5, 7, 11})
        self.assertEqual(data["input_scope"]["kind"], "revision_sections")
        self.assertNotIn(GDD.splitlines()[8], [line[1] for line in data["lines"]])
        raw = self.candidate(source_id)
        for mutation in ("out_of_scope", "replace_untouched"):
            forged = deepcopy(raw)
            if mutation == "out_of_scope":
                forged["mechanisms"][0]["facts"][0]["source_refs"] = [reference(3, "按 E", source_id)]
            else:
                forged["mechanisms"][0]["facts"][0]["id"] = "trigger"
            with self.subTest(mutation=mutation), self.assertRaises(NativeOutcome):
                source.project(task, json.dumps(forged))
        old = self.facts(self.result(self.initial))
        self.store.complete(task, source.project(task, json.dumps(raw)))
        result = self.result(task["task_id"])
        facts = self.facts(result)
        self.assert_pinned(task["task_id"])
        self.assertEqual(result["review_of"]["task_id"], self.initial)
        self.assertEqual(result["review_lines"], [])
        self.assertEqual(facts["trigger"], old["trigger"])
        self.assertEqual(facts["map"], old["map"])
        self.assertEqual(facts["overflow"]["evidence_status"], "verified")
        self.assertEqual(facts["overflow"]["sources"][0]["excerpt"], "多出的战利品留在原地")
        self.assertEqual(facts["cap"]["sources"][0]["excerpt"], "背包最多放 12 件")

    def test_confirmed_successor_retires_parent_and_losing_attempts_transactionally(self):
        revised = GDD.replace("10 件", "12 件") + "\r\n多出的战利品留在原地。\r\n"
        source_id = self.edit(1, revised)
        before = self.result(self.initial)
        initial_owner = {**self.owner, "task_id": self.initial}
        cursor = self.store.read({**initial_owner, "cursor": 0})["cursor"]
        first, _ = self.register(source_id, 2, "first-review", review_task_id=self.initial)
        other, _ = self.register(source_id, 2, "other-review", review_task_id=self.initial)
        for task, valid in ((first, True), (other, False)):
            task = self.store.transition(task, "running", session_id=task["operation_id"])
            source = self.store.load_mechanics(task)
            self.store.complete(task, source.project(task, json.dumps(self.candidate(source_id))))
            self.assertEqual(self.result(task["task_id"])["current_revision"], valid)
        # Only committed effective revisions register a review, never a carry or the losing race.
        from workbench import save_evidence, pillar_feedback
        with self.index.project_observation(**self.owner) as (db, *_):
            jobs = [j for j in save_evidence.rows(db, self.store.scope) if j["kind"] == "pillars"]
            self.assertEqual([pillar_feedback.read(db, self.store.scope, j["event_id"])["task_id"]
                              for j in jobs], [self.initial, first["task_id"]])
        retired = self.result(self.initial)
        self.assertFalse(retired["current_revision"])
        self.assertEqual(retired["successor_task_id"], first["task_id"])
        events = self.store.read({**initial_owner, "cursor": cursor})["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["task"]["mechanics"]["successor_task_id"], first["task_id"])
        action = {**initial_owner, "operation_id": "old-view", "result_id": before["result_id"], "fact_id": "map",
                  "source_id": source_id, "reason": "Remove the map action."}
        with self.assertRaisesRegex(ProjectError, "current mechanics result"):
            self.store.discard_mechanics(action)
        current = self.result(first["task_id"])
        self.store.discard_mechanics({**action, "task_id": first["task_id"], "result_id": current["result_id"]})
        self.assertEqual(self.facts(self.result(first["task_id"]))["map"]["evidence_status"], "discarded")
        self.assertEqual(self.facts(self.result(self.initial))["map"]["evidence_status"], "historical")
        newer = self.edit(2, revised.replace("港口", "另一标题"))
        self.assertEqual(self.result(first["task_id"])["source"]["source_id"], newer)
        self.assertEqual(self.result(self.initial)["source"]["source_id"], source_id)

    def test_targeted_result_finished_after_new_source_is_historical(self):
        revised = GDD.replace("10 件", "12 件") + "\r\n多出的战利品留在原地。\r\n"
        source_id = self.edit(1, revised)
        task, _ = self.register(source_id, 2, "review", review_task_id=self.initial)
        task = self.store.transition(task, "running", session_id="native-review")
        source = self.store.load_mechanics(task)
        current = self.edit(2, revised.replace("12 件", "14 件"))
        self.store.complete(task, source.project(task, json.dumps(self.candidate(source_id))))
        result = self.result(task["task_id"])
        self.assertEqual(result["evidence_status"], "historical")
        self.assertEqual(result["source"]["source_id"], source_id)
        self.assertEqual(result["verified_fact_count"], 0)
        self.assertEqual(self.result(self.initial)["source"]["source_id"], current)

    def test_intermediate_snapshot_and_discard_event_are_scoped_and_idempotent(self):
        title = GDD.replace("港口", "港口标题扩展")
        intermediate = self.edit(1, title)
        latest = self.edit(2, title.replace("10 件", "12 件"))
        task = {**self.owner, "task_id": self.initial}
        selector = {**task, "source_id": intermediate, "source_revision": 2}
        original = self.store.parent_history({**task, "source_id": self.first_source, "source_revision": 1})["history"][0]
        history = self.store.parent_history(selector)["history"][0]
        active = self.result(self.initial)
        self.assertEqual(active["source"]["source_id"], latest)
        self.assertTrue(active["current_revision"])
        self.assertEqual(history["source"]["source_id"], intermediate)
        self.assertFalse(history["current_revision"])
        self.assertEqual(history["verified_fact_count"], 0)
        ref = self.facts(history)["trigger"]["sources"][0]
        self.assertGreater(ref["start"], self.facts(original)["trigger"]["sources"][0]["start"])
        self.assertEqual(title[ref["start"]:ref["end"]], ref["excerpt"])
        for bad in ({"source_revision": 3}, {"source_id": "a" * 64}):
            with self.subTest(bad=bad), self.assertRaisesRegex(ProjectError, "does not belong"):
                self.store.parent_history({**selector, **bad})
        with self.assertRaises(ProjectError):
            self.store.parent_history({**task, "source_id": intermediate})
        clock = self.index.create("Clock")["project"]
        foreign = ExecutionStore(self.index, clock["name"], clock["id"], self.workspace_id, self.root, "worker")
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            foreign.parent_history({**selector, "name": clock["name"], "project_id": clock["id"]})

        start = self.store.read({**task, "cursor": 0})["cursor"]
        discard = {**task, "operation_id": "creator-discard", "result_id": active["result_id"], "fact_id": "map",
                   "source_id": latest, "reason": "Remove the map mechanic."}
        receipt = self.store.discard_mechanics(discard)
        first = self.store.read({**task, "cursor": start})
        self.assertEqual(len(first["events"]), 1)
        self.assertEqual(first["task"]["mechanics"]["disposition_count"], 1)
        self.assertEqual(self.store.discard_mechanics(discard), receipt)
        self.assertEqual(self.store.read({**task, "cursor": first["cursor"]})["events"], [])
        self.assertEqual(self.store.parent_history(selector)["history"][0], history)
        self.assertEqual(self.facts(self.result(self.initial))["map"]["evidence_status"], "discarded")

    def test_archived_selector_can_read_a_snapshot_outside_the_bounded_history_list(self):
        first = self.edit(1, GDD.replace("港口", "港口第 2 版"))
        for revision in range(2, 67):
            self.edit(revision, GDD.replace("港口", f"港口第 {revision + 1} 版"))
        latest = self.result(self.initial)
        self.assertTrue(latest["revision_history_truncated"])
        self.assertEqual(len(latest["revision_history"]), 64)
        saved = self.store.parent_history({**self.owner, "task_id": self.initial, "source_id": first,
                                           "source_revision": 2})["history"][0]
        self.assertEqual(saved["source"]["source_id"], first)
        self.assertFalse(saved["current_revision"])

    def test_scope_in_its_own_paragraph_revokes_authority_until_the_block_is_covered(self):
        revised = GDD + "\r\n背包容量仅限公会仓库适用。\r\n"
        source_id = self.edit(1, revised)
        active = self.result(self.initial)
        facts = self.facts(active)
        self.assertEqual(facts["cap"]["review_reason"], "connected_scope_changed")
        self.assertEqual(facts["cap"]["review_origins"], [11])
        self.assertEqual(facts["map"]["evidence_status"], "verified")
        self.assertEqual([number for number, _ in active["pending_spans"]], [11])
        for operation, reply in (
            ("empty", {"mechanisms": [], "quantities": []}),
            ("partial", self._partial_scope(source_id)),
        ):
            task, _ = self.register(source_id, 2, operation, review_task_id=self.initial)
            task = self.store.transition(task, "running", session_id=operation)
            source = self.store.load_mechanics(task)
            self.store.complete(task, source.project(task, json.dumps(reply)))
            result = self.result(task["task_id"])
            self.assertIn(11, result["review_lines"])
            self.assertTrue(result["pending_spans"])
            if operation == "empty":
                self.assertFalse(result["current_revision"])
                self.assertTrue(self.result(self.initial)["current_revision"])
            else:
                self.assertTrue(result["current_revision"])
                self.assertEqual(self.facts(result)["cap"]["evidence_status"], "needs_review")
                self.assertEqual(self.facts(result)["map"]["evidence_status"], "verified")

    @staticmethod
    def _partial_scope(source_id):
        item = native_result(source_id)["mechanisms"][0]
        authority = item["facts"][2]
        partial = {**authority, "id": "scope", "kind": "scope",
                   "source_refs": [reference(11, "背包容量", source_id)]}
        return {"mechanisms": [{**item, "facts": [authority, partial]}], "quantities": []}

    def test_unrelated_map_changes_leave_overflow_open(self):
        self.edit(1, GDD.replace("按 M 打开地图", "按 N 打开地图"))
        result = self.result(self.initial)
        facts = self.facts(result)
        self.assertEqual(facts["overflow"]["evidence_status"], "open")
        self.assertEqual(facts["cap"]["evidence_status"], "verified")
        self.assertEqual(facts["map"]["review_reason"], "anchor_changed")
        self.assertEqual(result["review_lines"], [9])

    def test_empty_rule_text_records_withdrawal_without_a_model_recheck(self):
        source_id = self.edit(1, "# 只保留标题\r\n")
        result = self.result(self.initial)
        self.assertEqual(result["verified_fact_count"], 0)
        self.assertTrue(result["current_revision"])
        self.assertEqual(result["review_lines"], [])
        self.assertEqual(result["pending_spans"], [])
        self.assertTrue(all(fact["evidence_status"] == "withdrawn" for fact in self.facts(result).values()))
        self.assertEqual(self.facts(result["original"])["cap"]["sources"][0]["excerpt"], "背包最多放 10 件")
        with self.assertRaisesRegex(ProjectError, "no changed source sections"):
            self.register(source_id, 2, "empty-recheck", review_task_id=self.initial)

    def test_last_anchor_withdrawal_does_not_retire_unrelated_facts_or_require_a_recheck(self):
        self.edit(1, GDD.replace("按 M 打开地图。\r\n", ""))
        result = self.result(self.initial)
        facts = self.facts(result)
        self.assertEqual(facts["map"]["evidence_status"], "withdrawn")
        self.assertEqual(facts["cap"]["evidence_status"], "verified")
        self.assertEqual(result["review_lines"], [])
        self.assertEqual(self.facts(result["original"])["map"]["sources"][0]["excerpt"], "按 M 打开地图")

    def test_independent_surviving_anchor_is_available_in_review_without_qualifying_the_fact(self):
        text = GDD + "\r\n港口也可按 E 拾取。\r\n"
        extended = self.edit(1, text)
        task, _ = self.register(extended, 2, "extended")
        task = self.store.transition(task, "running", session_id="extended")
        source = self.store.load_mechanics(task)
        raw = native_result(extended)
        raw["mechanisms"][0]["facts"][0]["source_refs"].append(reference(11, "按 E 拾取", extended))
        self.store.complete(task, source.project(task, json.dumps(raw)))
        changed = self.edit(2, text.replace("𠮷按 E", "𠮷按 F"))
        current = self.result(task["task_id"])
        fact = self.facts(current)["trigger"]
        self.assertEqual((fact["evidence_status"], fact["sources"]), ("needs_review", []))
        self.assertEqual([(ref["source_id"], ref["line"]) for ref in fact["review_sources"]], [(changed, 11)])
        review, _ = self.register(changed, 3, "recheck-survivor", review_task_id=task["task_id"])
        worker = self.store.load_mechanics(review)
        request = json.loads(worker.prompt("").split("\n", 1)[1])
        self.assertTrue({3, 11}.issubset(line for line, _ in request["lines"]))
        candidate = request["prior"]["mechanisms"][0]["facts"][0]
        self.assertEqual(candidate["surviving_references"], [[11, "按 E 拾取"]])

    def test_connected_coverage_is_bound_to_the_affected_mechanism(self):
        revised = GDD + "\r\n背包容量仅限公会仓库适用。\r\n"
        source_id = self.edit(1, revised)
        review, _ = self.register(source_id, 2, "connected-check", review_task_id=self.initial)
        review = self.store.transition(review, "running", session_id="connected")
        worker = self.store.load_mechanics(review)
        proposal = self._partial_scope(source_id)
        item = proposal["mechanisms"][0]
        scope = item["facts"].pop()
        scope["source_refs"] = [reference(11, "背包容量仅限公会仓库适用", source_id)]
        proposal["mechanisms"].append({"id": "map", "title": "地图", "facts": [scope]})
        with self.assertRaises(NativeOutcome):
            worker.project(review, json.dumps(proposal))
        self.assertEqual(self.facts(self.result(self.initial))["cap"]["evidence_status"], "needs_review")
        item["facts"].append(scope)
        proposal["mechanisms"].pop()
        self.store.complete(review, worker.project(review, json.dumps(proposal)))
        current = self.result(review["task_id"])
        self.assertEqual(self.facts(current)["cap"]["evidence_status"], "verified")
        self.assertEqual(current["pending_spans"], [])

    def test_repeated_revisions_keep_earlier_unreviewed_text_on_the_same_line(self):
        first = "背包容量仅限公会仓库适用。预约后生效。"
        self.edit(1, GDD + "\r\n" + first + "\r\n")
        second = first.replace("预约后", "下午")
        self.edit(2, GDD + "\r\n" + second + "\r\n")
        result = self.result(self.initial)
        self.assertEqual([number for number, _ in result["pending_spans"]], [11])
        substrings = [second[start:end] for start, end in result["pending_spans"][0][1]]
        self.assertIn("背包容量仅限公会仓库适用", " ".join(substrings))
        self.assertIn("下午", " ".join(substrings))
        self.assertEqual(self.facts(result)["cap"]["review_origins"], [11])

    def test_withheld_replacement_does_not_consume_pending_spans(self):
        first = "背包容量仅限公会仓库适用。"
        second = "背包容量在冬季禁止扩充。"
        selected = self.edit(1, GDD + "\r\n" + first + "\r\n" + second + "\r\n")
        task, _ = self.register(selected, 2, "incomplete-scopes", review_task_id=self.initial)
        task = self.store.transition(task, "running", session_id="partial-native")
        source = self.store.load_mechanics(task)
        item = self._partial_scope(selected)["mechanisms"][0]
        cap, partial = item["facts"]
        cap["source_refs"].append(reference(11, first, selected))
        partial["source_refs"] = [reference(12, "背包容量", selected)]
        proposal = {"mechanisms": [item], "quantities": []}
        self.store.complete(task, source.project(task, json.dumps(proposal)))
        result = self.result(task["task_id"])
        self.assertTrue(result["current_revision"])
        self.assertEqual(self.facts(result)["cap"]["evidence_status"], "needs_review")
        remaining = dict(result["pending_spans"])
        self.assertIn(11, remaining)
        self.assertIn(12, remaining)
        self.assertEqual(result["line_context"]["11"], first)
        self.assertEqual("".join(second[start:end] for start, end in remaining[12]), "在冬季禁止扩充。")

    def test_scope_for_backpack_cannot_be_covered_by_stack_in_the_same_mechanism(self):
        text = GDD + "\r\n堆叠容量最多 3 件。\r\n"
        selected = self.edit(1, text)
        initial, _ = self.register(selected, 2, "two-capacities")
        initial = self.store.transition(initial, "running", session_id="two-capacities")
        worker = self.store.load_mechanics(initial)
        raw = native_result(selected)
        backpack = raw["mechanisms"][0]["facts"][2]
        raw["mechanisms"][0]["facts"].append({**backpack, "id": "stack-cap", "quantity_id": "stack",
                                            "source_refs": [reference(11, "堆叠容量最多 3 件", selected)]})
        raw["quantities"].append({"id": "stack", "label": "堆叠容量"})
        self.store.complete(initial, worker.project(initial, json.dumps(raw)))
        new_clause = "背包容量仅限公会仓库适用。"
        revised = self.edit(2, text + "\r\n" + new_clause + "\r\n")
        task, _ = self.register(revised, 3, "backpack-scope", review_task_id=initial["task_id"])
        task = self.store.transition(task, "running", session_id="backpack-scope")
        worker = self.store.load_mechanics(task)
        proposal = self._partial_scope(revised)
        scope = proposal["mechanisms"][0]["facts"][1]
        scope.update(quantity_id="stack", source_refs=[reference(13, new_clause, revised)])
        with self.assertRaises(NativeOutcome):
            worker.project(task, json.dumps(proposal))
        before = self.facts(self.result(initial["task_id"]))
        self.assertEqual(before["cap"]["evidence_status"], "needs_review")
        self.assertEqual(before["stack-cap"]["evidence_status"], "verified")
        scope["quantity_id"] = None
        self.store.complete(task, worker.project(task, json.dumps(proposal)))
        current = self.result(task["task_id"])
        self.assertEqual(current["pending_spans"], [])
        self.assertEqual(self.facts(current)["cap"]["evidence_status"], "verified")
