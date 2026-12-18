"""ADR-0046. Isolated fixtures only. Exercise public preflight, immutable sample and offline ZIP."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from workbench import delivery_package, prototype_gate, delivery_selection
from workbench.paths import ProjectError
from workbench.tests import test_handoff_combination as samples, test_delivery_export as exports
from workbench.tests.test_delivery_match import DeliveryFixture
from workbench.tests.test_playable_model import model, step


def add_blocked_alternative(case):
    raw = samples.extraction(case.source["id"])
    graph = raw["playability"] = model(step("begin", "go", "begin"))
    graph["initial_fact"] = "pay"
    graph["steps"][0]["facts"] = ["pay"]
    graph["targets"][0]["fact"] = graph["exits"][0]["fact"] = "reveal"
    with patch.object(samples, "extraction", return_value=raw):
        return case.save_mechanics("alternate")["result_id"]


class GateTests(DeliveryFixture, unittest.TestCase):
    def change(self, generation, action, **fields):
        return delivery_selection.request(self.store, delivery_selection.CHANGE, dict(
            self.address, generation=generation, action=action, operation_id="pick-"+str(generation), **fields))

    def test_conflicting_outcomes_require_confirmation_before_matching(self):
        self.ready()
        blocked = add_blocked_alternative(self)
        directory = delivery_selection.request(self.store, delivery_selection.READ, self.address)
        self.assertEqual(directory["roots"][0]["prototype"]["state"], "choice")
        self.change(0, "prepare", version_id=self.root_id)
        view = self.change(1, "match")
        self.assertFalse(view["eligible"])
        self.assertNotIn("mechanics", view["pins"])
        self.assertEqual(view["prototype"]["state"], "choice")
        self.assertEqual(view["conflicts"][0]["id"], blocked)
        self.assertEqual(set(view["conflicts"][0]["codes"]), {"B2","B4"})
        with self.assertRaises(ProjectError):
            self.change(2, "select", kind="mechanics", id=blocked)
        pick = view["options"]["mechanics"][0]["id"]
        accepted = self.change(2, "select", kind="mechanics", id=pick)
        self.assertTrue(accepted["eligible"], accepted["gaps"])
        self.change(3, "directory")
        self.assertTrue(self.change(4, "prepare", version_id=self.root_id)["eligible"])
        self.change(5, "clear", kind="mechanics")
        self.assertFalse(self.change(6, "match")["eligible"])

    def stale_selection(self, linked=True):
        self.ready()
        before = self.change(0, "prepare", version_id=self.root_id)
        old = before["pins"]["mechanics"]
        alt = self.save_mechanics("later")["result_id"]
        if linked:
            self.save_pillars("alternate-pillars")
        self.store.discard_mechanics(dict(
            self.address, task_id=old["task_id"], operation_id="discard-outcome", result_id=old["id"],
            source_id=self.source["id"], fact_id="reveal", reason="No longer usable"))
        return before, alt

    def test_replace_invalid_mechanics_and_only_their_dependent_review(self):
        before, alt = self.stale_selection()
        old = before["pins"]["mechanics"]["id"]
        view = delivery_selection.request(self.store, delivery_selection.READ, self.address)
        self.assertFalse(view["eligible"])
        self.assertEqual(view["pins"], before["pins"])
        self.assertEqual([item["id"] for item in view["options"]["mechanics"]], [alt])
        with self.assertRaises(ProjectError):
            self.change(1, "select", kind="mechanics", id=old)
        fixed = self.change(1, "select", kind="mechanics", id=alt)
        self.assertTrue(fixed["eligible"], fixed["gaps"])
        self.assertEqual(fixed["pins"]["pillars"]["mechanics"], alt)
        for kind in before["pins"].keys() - {"mechanics", "pillars"}:
            self.assertEqual(fixed["pins"][kind], before["pins"][kind])
        self.assertTrue(view["can_reselect_mechanics"])
        self.assertFalse(fixed.get("can_reselect_mechanics"))

    def test_replacement_without_linked_review_cannot_reuse_an_old_review(self):
        _, alt = self.stale_selection(linked=False)
        view = self.change(1, "select", kind="mechanics", id=alt)
        self.assertFalse(view["eligible"])
        self.assertNotIn("pillars", view["pins"])
        self.assertTrue(any(g["location"] == "pillars" and g["actual"] == "unavailable" for g in view["gaps"]))

    def test_existing_auto_match_and_deliberate_choices_are_distinct(self):
        self.ready()
        ready = self.change(0, "prepare", version_id=self.root_id)
        chosen = ready["pins"]["mechanics"]["id"]
        add_blocked_alternative(self)
        after = delivery_selection.request(self.store, delivery_selection.READ, self.address)
        self.assertFalse(after["eligible"])
        self.assertEqual(after["prototype"]["state"], "choice")
        self.assertEqual(after["pins"], ready["pins"])
        confirmed = self.change(1, "select", kind="mechanics", id=chosen)
        self.assertTrue(confirmed["eligible"])
        self.assertEqual(confirmed["combination_id"], ready["combination_id"])

    def test_existing_explicit_selection_is_preserved(self):
        self.ready()
        view = self.change(0, "root", version_id=self.root_id)
        chosen = view["options"]["mechanics"][0]["id"]
        self.change(1, "select", kind="mechanics", id=chosen)
        self.change(2, "match")
        add_blocked_alternative(self)
        view = delivery_selection.request(self.store, delivery_selection.READ, self.address)
        self.assertEqual(view["pins"]["mechanics"]["id"], chosen)
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertTrue(view["conflicts"])

    def test_disabled_unknown_event_cannot_clear_a_conflicting_deterministic_event(self):
        raw = samples.extraction(self.source["id"])
        outcomes = [dict(step("begin", "flip", dest), facts=[fact], mode="deterministic")
                    for dest, fact in (("begin", "pay"), ("done", "reveal"))]
        extra = dict(step("begin", "bonus", "done", "coin<0"), facts=["collect"], mode="unknown")
        graph = raw["playability"] = model(*outcomes, extra)
        graph["initial_fact"] = "pay"
        graph["targets"][0]["fact"] = graph["exits"][0]["fact"] = "reveal"
        with patch.object(samples, "extraction", return_value=raw):
            self.ready()
        view = self.change(0, "prepare", version_id=self.root_id)
        self.assertFalse(view["eligible"])
        self.assertEqual(view["prototype"]["analysis"]["checks"]["B3"], "block")

    def test_unreachable_required_target_blocks_and_preserves_path(self):
        raw = samples.extraction(self.source["id"])
        raw["playability"] = model(step("begin","go","begin"))
        graph = raw["playability"]
        graph["initial_fact"] = "pay"
        graph["steps"][0]["facts"] = ["pay"]
        graph["targets"][0]["fact"] = graph["exits"][0]["fact"] = "reveal"
        with patch.object(samples, "extraction", return_value=raw):
            self.ready()
        view, combo = self.evaluate()
        self.assertIsNone(combo)
        self.assertEqual(view["prototype"]["state"], "blocked")
        self.assertEqual({i["detail"]["check"] for i in view["gaps"] if i["actual"]=="prototype_blocked"},
                         {"B2","B4"})

    def test_overlapping_quantity_definitions_keep_both_citations_without_blocking_selection(self):
        raw = samples.extraction(self.source["id"])
        facts = raw["mechanisms"][0]["facts"]
        for key in ("price", "cost"):
            raw["quantities"].append(dict(id=key, label=key))
            facts.append(dict(facts[0], kind="constraint", id="q_"+key, quantity_id=key))
        with patch.object(samples, "extraction", return_value=raw):
            self.ready()
        view, combo = self.evaluate()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertIsNotNone(combo)
        gate = view["prototype"]
        self.assertEqual((gate["state"], gate["blockers"]), ("warning", 0))
        warnings = [w for w in gate["analysis"]["findings"] if w["code"]=="quantity_conflict"]
        self.assertEqual(warnings, [dict(code="quantity_conflict", status="warning", facts=["q_price","q_cost"])])

    def test_ambiguous_data_cannot_hide_a_known_failure(self):
        f = dict(status="pending",code="dbt_unit_ambiguous",sources=[dict(line=8)])
        layer = dict(status="pending",applicability="applicable",findings=[f])
        self.assertTrue(prototype_gate.caution("G2",layer))
        self.assertFalse(prototype_gate.caution("G1",layer))
        self.assertFalse(prototype_gate.caution("G2",dict(layer,status="stale")))
        self.assertFalse(prototype_gate.caution("G2",dict(layer,findings=[f,dict(f,status="issue")])))
        self.assertFalse(prototype_gate.caution("G2",dict(layer,findings=[])))
        self.assertEqual(prototype_gate.describe({"G2":layer},None,None)["state"],"waiting")


class WarningPackage(exports.OwnerFixture, unittest.TestCase):
    def test_nonblocking_questions_travel_in_synthetic_export(self):
        with patch.object(samples, "extraction", return_value=samples.extraction(self.source["id"], pending=True)):
            body = exports.ExportTests.sign(self)
        with ZipFile(BytesIO(exports.ExportTests.download(self,body))) as z:
            record = json.loads(z.read(delivery_package.PORTFOLIO))
        prototype = record["evidence"]["binding"]["prototype"]
        self.assertEqual(prototype["state"],"warning")
        self.assertEqual(prototype["analysis"]["pending"],["guess","overflow"])
        self.assertEqual(prototype["blockers"],0)
