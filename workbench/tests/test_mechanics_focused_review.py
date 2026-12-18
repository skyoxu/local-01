"""Exercise a focused extraction and its refreshed row in the same GDD lineage (AD-1, AD-4)."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from test_mechanics import FIXTURES, reference
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


_TABLE = ("## Mode rules\r\n| Row | Condition | Single Result |\r\n|---|---|---|\r\n"
          "| M1 | TITLE, Start is selected, and RT-NAV N4 | Execute RT-INIT |\r\n")


def _row_result(source_id, line, effect):
    def claim(identity, kind, *quotes):
        return {"id": identity, "kind": kind, "status": "explicit", "detail": None, "quantity_id": None,
                "depends_on": [], "source_refs": [reference(line, quote, source_id) for quote in quotes]}
    return {"mechanisms": [{"id": "M1", "title": "Start", "facts": [
        claim("input", "trigger", "RT-NAV N4"), claim("states", "condition", "TITLE", "Start is selected"),
        claim("effect", "result", effect),
    ]}], "quantities": []}


class FocusedRevisionTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=FIXTURES, prefix="mechanics-focused-review-")))
        workspace = uuid4().hex
        self.index = ProjectIndex(root / "projects", workspace)
        self.pid = self.index.create("Modes")["project"]["id"]
        self.scope = {"name": "Modes", "project_id": self.pid}
        self.store = ExecutionStore(self.index, "Modes", self.pid, workspace, root, "worker")

    def edit(self, text, revision):
        parent = self.index.open("Modes")["project"]["design_inputs"][-1]["id"] if revision else None
        self.index.submit_intake("Modes", self.pid, IntakeSubmission(
            f"intake-{revision}", revision, IntakeContent.txt("rules.txt", text.encode()), parent))
        return self.index.open("Modes")["project"]["design_inputs"][-1]["id"]

    def start(self, source_id, revision, operation, **fields):
        intent = ExecutionIntent.from_payload({**self.scope, "base_revision": revision, "operation_id": operation,
                                               "source_id": source_id, **fields}, resume=False, mechanics=True)
        task, _ = self.store.register(intent)
        return self.store.transition(task, "running", session_id="fixture-" + operation)

    def result(self, task):
        return self.store.parent_history({**self.scope, "task_id": task["task_id"]})["history"][0]

    def scoped_list(self, identity, period, *, full):
        def entry(key, kind, line, quote, *links):
            return dict(id=key, kind=kind, status="explicit", detail=None, quantity_id=None,
                        depends_on=list(links), source_refs=[reference(line, quote, identity)])
        effects = [entry("gain", "result", 2, "恢复能量"), entry("draw", "result", 3, "抽牌")]
        if not full:
            effects.insert(0, entry("time", "condition", 1, period))
        groups = [dict(id="phase", title=period+"效果", facts=effects)]
        if full:
            groups.append(dict(id="map", title="地图", facts=[entry("map_view", "result", 5, "查看地图")]))
        return json.dumps(dict(mechanisms=groups, quantities=[]))

    def revise_period(self):
        # ADR-0047. Preserve an independent sibling section in the persisted revision.
        text = "白天：\n- 恢复能量\n- 抽牌\n探索：\n- 查看地图"
        identity = self.edit(text, 0)
        first = self.start(identity, 1, "extract-period")
        doc = self.store.load_mechanics(first)
        self.store.complete(first, doc.project(first, self.scoped_list(identity, "白天", full=True)))
        revision = self.edit(text.replace("白天", "夜晚"), 1)
        return first, revision

    def test_intro_change_reopens_the_list_but_not_the_next_section(self):
        first, revision = self.revise_period()
        revised = self.result(first)
        states = {f["id"]: f["evidence_status"] for m in revised["mechanisms"] for f in m["facts"]}
        self.assertEqual(states, {"gain":"needs_review", "draw":"needs_review", "map_view":"verified"})
        update = self.start(revision, 2, "revise-period", review_task_id=first["task_id"])
        doc = self.store.load_mechanics(update)
        data = json.loads(doc.prompt("").split("\n", 1)[1])
        self.assertEqual(data["lines"], [[1,"夜晚："],[2,"- 恢复能量"],[3,"- 抽牌"]])
        merged = doc.project(update, self.scoped_list(revision, "夜晚", full=False))
        self.assertEqual(merged["review_lines"], [])
        self.assertTrue(merged["review_progress"])

    def test_only_a_verified_replacement_updates_the_mechanism_title(self):
        # ADR-0047. A proposal is not authority to relabel an unaffected mechanism.
        first, revision = self.revise_period()
        update = self.start(revision, 2, "retitle-period", review_task_id=first["task_id"])
        doc = self.store.load_mechanics(update)
        raw = json.loads(self.scoped_list(revision, "夜晚", full=False))
        partial = deepcopy(raw)
        partial["mechanisms"][0]["facts"] = partial["mechanisms"][0]["facts"][:1]
        preview = doc.project(update, json.dumps(partial))
        self.assertEqual(preview["mechanisms"][0]["title"], "白天效果")
        self.assertTrue(preview["review_lines"])
        self.store.complete(update, doc.project(update, json.dumps(raw)))
        saved = self.result(update)
        self.assertEqual([(g["id"],g["title"]) for g in saved["mechanisms"]],
                         [("phase","夜晚效果"),("map","地图")])
        self.assertEqual(saved["review_lines"], [])
        self.assertEqual(self.result(first)["mechanisms"][0]["title"], "白天效果")

    def test_indented_paragraph_keeps_outer_condition_through_saved_review(self):
        # ADR-0047. An intervening paragraph must not detach a nested list.
        text = "- 白天：\n\n  我方回合：\n  - 恢复能量\n  - 抽牌\n\n## 探索\n- 查看地图"

        def response(identity, period, full):
            raw = json.loads(self.scoped_list(identity, period, full=full))
            rows = {f["id"]:f for g in raw["mechanisms"] for f in g["facts"]}
            for key, row in rows.items():
                row["source_refs"][0]["line"] = dict(time=1, gain=4, draw=5, map_view=8)[key]
            rows["draw"]["depends_on"] = ["gain"]
            return raw

        identity = self.edit(text, 0)
        first = self.start(identity, 1, "day")
        doc = self.store.load_mechanics(first)
        self.store.complete(first, doc.project(first, json.dumps(response(identity, "白天", True))))
        revision = self.edit(text.replace("白天", "夜晚"), 1)
        current = self.result(first)
        self.assertEqual([f["evidence_status"] for g in current["mechanisms"] for f in g["facts"]],
                         ["needs_review", "needs_review", "verified"])
        task = self.start(revision, 2, "night", review_task_id=first["task_id"])
        doc = self.store.load_mechanics(task)
        data = json.loads(doc.prompt("").split("\n", 1)[1])
        self.assertEqual([n for n, _ in data["lines"]], [1, 3, 4, 5])
        raw = response(revision, "夜晚", False)
        incomplete = deepcopy(raw)
        incomplete["mechanisms"][0]["facts"] = incomplete["mechanisms"][0]["facts"][:1]
        self.assertTrue(doc.project(task, json.dumps(incomplete))["review_lines"])
        self.store.complete(task, doc.project(task, json.dumps(raw)))
        saved = self.result(task)
        self.assertTrue(saved["current_revision"])
        self.assertEqual(saved["review_lines"], [])
        self.assertEqual([g["title"] for g in saved["mechanisms"]], ["夜晚效果", "地图"])
        self.assertEqual(self.result(first)["mechanisms"][0]["title"], "白天效果")

    def test_registration_uses_the_selected_executor_before_creating_a_task(self):
        # ADR-0047. Same body fits a separate schema file but not the OpenCode text.
        identity = self.edit("x"*123000, 0)
        self.index.set_executor("Modes", self.pid, "opencode")
        with self.assertRaises(ProjectError) as too_large:
            self.start(identity, 1, "budget")
        self.assertEqual(too_large.exception.code, "mechanics_input_too_large")
        with self.index.project_observation("Modes", self.pid) as (db, *_):
            # A rejected first request can also roll back creation of the task table.
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='executor_task'").fetchone():
                self.assertEqual(db.execute("SELECT count(*) FROM executor_task").fetchone()[0], 0)
        self.index.set_executor("Modes", self.pid, "codex")
        task = self.start(identity, 1, "budget")
        self.assertEqual(task["executor"], "codex")

    def test_list_recheck_persists_only_changed_rule_and_retains_sibling(self):
        # ADR-0047. Exercise registration, frozen prompt, merge and readback together.
        def extraction(identity, value, full):
            def fact(key, line, quote):
                return dict(id=key, kind="result", status="explicit", detail=None, quantity_id=None,
                            depends_on=[], source_refs=[reference(line, quote, identity)])
            facts = [fact("score", 2, value)]
            if full:
                facts.append(fact("draw", 3, "Draw a card"))
            return json.dumps(dict(mechanisms=[dict(id="hand",title="Hand",facts=facts)], quantities=[]))

        original = "# Demo\n- Gain a point\n- Draw a card\n"
        identity = self.edit(original, 0)
        first = self.start(identity, 1, "extract-list")
        doc = self.store.load_mechanics(first)
        self.store.complete(first, doc.project(first, extraction(identity, "Gain a point", True)))
        revision = self.edit(original.replace("a point","three points"), 1)
        update = self.start(revision, 2, "revise-list", review_task_id=first["task_id"])
        doc = self.store.load_mechanics(update)
        prompt = json.loads(doc.prompt("").split("\n", 1)[1])
        self.assertEqual(prompt["lines"], [[2, "- Gain three points"]])
        self.store.complete(update, doc.project(update, extraction(revision, "Gain three points", False)))
        readback = self.result(update)
        self.assertTrue(readback["current_revision"])
        self.assertEqual(readback["verified_fact_count"], 2)
        facts = readback["mechanisms"][0]["facts"]
        self.assertEqual([(f["id"], f["sources"][0]["excerpt"]) for f in facts],
                         [("score", "Gain three points"), ("draw", "Draw a card")])
        self.assertTrue(all(f["sources"][0]["source_id"] == revision for f in facts))

    def extract(self, text, focus, effect="Execute RT-INIT"):
        original = self.edit(text, 0)
        task = self.start(original, 1, "focused", focus=focus)
        source = self.store.load_mechanics(task)
        self.store.complete(task, source.project(task, json.dumps(_row_result(original, 4, effect)), focus))
        return task

    def test_refreshed_row_rejects_misclassified_merges_and_retains_its_scope(self):
        task = self.extract(_TABLE, "M1")
        changed = "# Revision title\r\n\r\n" + _TABLE.replace("Execute RT-INIT", "Execute RT-INIT and announce startup")
        revision = self.edit(changed + "\r\nUnrelated design paragraph.\r\n", 1)
        recheck = self.start(revision, 2, "recheck", review_task_id=task["task_id"])
        source = self.store.load_mechanics(recheck)
        request = json.loads(source.prompt("").split("\n", 1)[1])
        self.assertEqual(request["input_scope"]["focused_row"], {"row_id": "M1", "line": 6})
        self.assertNotIn("Unrelated design paragraph.", json.dumps(request["lines"]))
        correct = _row_result(revision, 6, "Execute RT-INIT and announce startup")
        for field, role in ((0, "condition"), (2, "feedback")):
            mutation = deepcopy(correct)
            mutation["mechanisms"][0]["facts"][field]["kind"] = role
            with self.subTest(role=role), self.assertRaises(NativeOutcome):
                source.project(recheck, json.dumps(mutation))
        self.store.complete(recheck, source.project(recheck, json.dumps(correct)))
        result = self.result(recheck)
        self.assertTrue(result["current_revision"])
        self.assertEqual(result["focused_rule"], {"row_id": "M1", "line": 6})
        self.assertEqual(result["verified_fact_count"], 3)

    def test_removed_focus_stays_historical_when_another_table_reuses_the_id(self):
        unrelated = _TABLE.replace("Mode rules", "Other scene").replace("Execute RT-INIT", "Reveal a puzzle")
        task = self.extract(_TABLE + "\r\n" + unrelated, "M1@4")
        revised = self.edit(unrelated, 1)
        history = self.result(task)
        self.assertFalse(history["current_revision"])
        self.assertIsNone(history["focused_rule"]["line"])
        self.assertEqual(history["original"]["mechanisms"][0]["facts"][-1]["sources"][0]["excerpt"], "Execute RT-INIT")
        with self.assertRaises(ProjectError):
            self.start(revised, 2, "wrong-table", review_task_id=task["task_id"])
        selected = self.start(revised, 2, "explicit-new-table", focus="M1@4")
        source = self.store.load_mechanics(selected)
        result = source.project(selected, json.dumps(_row_result(revised, 4, "Reveal a puzzle")), "M1@4")
        self.assertEqual(result["focused_rule"], {"row_id": "M1", "line": 4})

    def test_focused_recheck_includes_connected_prose_and_keeps_the_row_roles(self):
        task = self.extract(_TABLE, "M1")
        limitation = "RT-NAV N4 applies only to the tutorial foyer."
        edited = _TABLE + "\r\n" + limitation + "\r\n\r\nThe exhibit light glows blue.\r\n"
        revised = self.edit(edited, 1)
        before = self.result(task)
        self.assertEqual([line for line, _ in before["pending_spans"]], [6])
        self.assertIn(limitation, before["line_context"]["6"])
        recheck = self.start(revised, 2, "focused-scope", review_task_id=task["task_id"])
        source = self.store.load_mechanics(recheck)
        request = json.loads(source.prompt("").split("\n", 1)[1])
        self.assertIn([6, limitation], request["lines"])
        self.assertFalse(any(line == 8 for line, _ in request["lines"]))
        raw = _row_result(revised, 4, "Execute RT-INIT")
        facts = raw["mechanisms"][0]["facts"]
        facts.append({**facts[0], "id": "foyer", "kind": "scope",
                      "source_refs": [reference(6, limitation, revised)]})
        invalid = deepcopy(raw)
        invalid["mechanisms"][0]["facts"][2]["kind"] = "feedback"
        with self.assertRaises(NativeOutcome):
            source.project(recheck, json.dumps(invalid))
        projected = source.project(recheck, json.dumps(raw))
        self.store.complete(recheck, projected)
        result = self.result(recheck)
        self.assertTrue(result["current_revision"])
        self.assertEqual(result["pending_spans"], [])
        self.assertEqual(result["verified_fact_count"], 4)

    def test_neighboring_row_without_border_pipes_leaves_focused_evidence_current(self):
        table = "\r\n".join(line.strip("| ") for line in _TABLE.splitlines()) + "\r\n"
        original = table + "M2 | Back is selected | Return to menu\r\n"
        task = self.extract(original, "M1")
        self.edit(original.replace("Return to menu", "Return to settings"), 1)
        result = self.result(task)
        self.assertTrue(result["current_revision"])
        self.assertEqual(result["verified_fact_count"], 3)
        self.assertEqual(result["review_lines"], [])

    def test_one_edit_keeps_both_the_changed_row_and_its_connected_limitation(self):
        original = self.extract(_TABLE, "M1")
        effect = "Execute RT-INIT and announce startup"
        scope = "RT-NAV N4 applies only to the tutorial foyer."
        changed = _TABLE.replace("Execute RT-INIT", effect) + "\r\n" + scope + "\r\n"
        revised = self.edit(changed, 1)
        saved = self.result(original)
        self.assertEqual([line for line, _ in saved["pending_spans"]], [4, 6])
        prior = {fact["id"]: fact for fact in saved["mechanisms"][0]["facts"]}
        self.assertEqual(prior["effect"]["evidence_status"], "needs_review")
        self.assertEqual(prior["effect"]["sources"], [])
        self.assertEqual(prior["effect"]["review_origins"], [6])
        task = self.start(revised, 2, "same-edit", review_task_id=original["task_id"])
        source = self.store.load_mechanics(task)
        request = json.loads(source.prompt("").split("\n", 1)[1])
        self.assertIn([6, scope], request["lines"])
        candidate = _row_result(revised, 4, effect)
        partial = source.project(task, json.dumps(candidate))
        self.assertFalse(partial["review_progress"])
        self.assertEqual([line for line, _ in partial["pending_spans"]], [4, 6])
        facts = candidate["mechanisms"][0]["facts"]
        facts.append({**facts[0], "id": "foyer", "kind": "scope", "source_refs": [reference(6, scope, revised)]})
        self.store.complete(task, source.project(task, json.dumps(candidate)))
        result = self.result(task)
        self.assertEqual(result["pending_spans"], [])
        self.assertEqual(result["verified_fact_count"], 4)

    def test_replacing_a_plain_caption_changes_table_identity(self):
        table = _TABLE.replace("## Mode rules", "Campaign rules")
        original = self.extract(table, "M1")
        revised = self.edit(table.replace("Campaign rules", "Demo rules"), 1)
        history = self.result(original)
        self.assertFalse(history["current_revision"])
        self.assertIsNone(history["focused_rule"]["line"])
        self.assertEqual(history["original"]["mechanisms"][0]["facts"][2]["sources"][0]["excerpt"], "Execute RT-INIT")
        with self.assertRaises(ProjectError):
            self.start(revised, 2, "wrong-caption", review_task_id=original["task_id"])
        task = self.start(revised, 2, "explicit-caption", focus="M1@4")
        source = self.store.load_mechanics(task)
        result = source.project(task, json.dumps(_row_result(revised, 4, "Execute RT-INIT")), "M1@4")
        self.assertEqual(result["focused_rule"], {"row_id": "M1", "line": 4})

    def test_second_edit_recognizes_connected_prose_while_the_row_is_pending(self):
        original = self.extract(_TABLE, "M1")
        effect = "Show the tutorial panel"
        changed = _TABLE.replace("Execute RT-INIT", effect)
        self.edit(changed, 1)
        self.assertEqual([line for line, _ in self.result(original)["pending_spans"]], [4])

        scope = "RT-NAV N4 applies only to the tutorial foyer."
        revised = self.edit(changed + "\r\n" + scope + "\r\n", 2)
        saved = self.result(original)
        self.assertEqual([line for line, _ in saved["pending_spans"]], [4, 6])
        self.assertNotIn("impact_excerpts", json.dumps(saved))
        self.assertTrue(all(not fact["sources"] for fact in saved["mechanisms"][0]["facts"]))

        task = self.start(revised, 3, "separate-edits", review_task_id=original["task_id"])
        source = self.store.load_mechanics(task)
        self.assertIn([6, scope], json.loads(source.prompt("").split("\n", 1)[1])["lines"])
        candidate = _row_result(revised, 4, effect)
        facts = candidate["mechanisms"][0]["facts"]
        facts.append({**facts[0], "id": "foyer", "kind": "scope", "source_refs": [reference(6, scope, revised)]})
        confirmed = source.project(task, json.dumps(candidate))
        self.assertNotIn("impact_excerpts", json.dumps(confirmed))
        self.store.complete(task, confirmed)
        self.assertEqual(self.result(task)["verified_fact_count"], 4)

    def test_deleting_a_negation_requires_evidence_from_the_surviving_cell(self):
        old_effect = "Do not execute RT-INIT"
        new_effect = "Do execute RT-INIT"
        original = self.extract(_TABLE.replace("Execute RT-INIT", old_effect), "M1", old_effect)
        revised = self.edit(_TABLE.replace("Execute RT-INIT", new_effect), 1)
        saved = self.result(original)
        [spans] = saved["pending_spans"]
        self.assertEqual(spans[0], 4)
        [start, end] = spans[1][0]
        self.assertEqual(saved["line_context"]["4"][start:end].strip(), new_effect)
        task = self.start(revised, 2, "negation-removed", review_task_id=original["task_id"])
        source = self.store.load_mechanics(task)
        stale = _row_result(revised, 4, old_effect)
        with self.assertRaises(NativeOutcome):
            source.project(task, json.dumps(stale))
        correct = _row_result(revised, 4, new_effect)
        self.store.complete(task, source.project(task, json.dumps(correct)))
        result = self.result(task)
        self.assertEqual(result["pending_spans"], [])
        self.assertEqual(result["verified_fact_count"], 3)

    def test_legacy_open_detail_remains_readable_in_saved_history(self):
        original = self.edit(_TABLE, 0)
        task = self.start(original, 1, "legacy-open", focus="M1")
        raw = _row_result(original, 4, "Execute RT-INIT")
        raw["mechanisms"][0]["facts"].append({
            "id": "legacy", "kind": "exception", "status": "open", "detail": "What should the mode do?",
            "quantity_id": None, "depends_on": [], "source_refs": [],
        })
        saved = self.store.load_mechanics(task).project(task, json.dumps(raw), "M1")
        legacy_detail = "Mode response still undecided"
        saved["mechanisms"][0]["facts"][-1]["detail"] = legacy_detail
        self.store.complete(task, saved)
        self.edit("# Revised title\r\n\r\n" + _TABLE, 1)
        history = self.store.parent_history({**self.scope, "task_id": task["task_id"],
                                            "source_id": original, "source_revision": 1})["history"][0]
        self.assertFalse(history["current_revision"])
        self.assertEqual(history["mechanisms"][0]["facts"][-1]["detail"], legacy_detail)
