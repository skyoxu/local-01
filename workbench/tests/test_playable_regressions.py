"""ADR-0046/0054. Exercise the actual checks and delivery gate with isolated evidence."""
import unittest
from unittest.mock import patch

from workbench import prototype_gate
from workbench.tests.test_playable_model import inspect, model, step


def gate(data):
    projection = dict(mechanisms=[dict(id="m", facts=[dict(id="trigger", kind="trigger"),
                                                       dict(id="effect", kind="result")], pending_facts=[])])
    result = dict(projection, origin_source={"sha256": "fixed"}, playability=data)
    with patch("workbench.handoff_evidence._selected_mechanics", return_value=(projection, [])):
        analysis = prototype_gate.classify(result, {"sha256": "fixed"}, None)[1]
    return prototype_gate.describe({f"G{i}": {"status": "pass"} for i in range(1, 5)}, True, analysis)


class ProgressTests(unittest.TestCase):
    def test_inspection_cannot_turn_a_proven_resource_trap_into_a_pass(self):
        enter = step("begin", "enter", "shop")
        leave = step("shop", "pay", "begin", "coin>=1", "coin-=1")
        look = step("shop", "look", "shop")
        for extra in ([], [look], [look, step("shop", "wait", "shop", update="coin=0")]):
            with self.subTest(extra=extra):
                data = model(enter, *extra, leave, exits=[], targets=[])
                view = gate(data)
                self.assertEqual(view["state"], "blocked")
                self.assertEqual(view["blockers"], 2)
                self.assertEqual(view["analysis"]["checks"]["B2"], "not_applicable")
                self.assertEqual({f["reason"] for f in view["analysis"]["findings"]}, {"stuck", "starved"})
                self.assertEqual(gate(dict(data, complete=False))["state"], "warning")

    def test_endless_play_allows_progress_at_the_same_location(self):
        data = model(step("begin", "fill", "begin", "coin=0", "coin+=1"),
                     step("begin", "spend", "begin", "coin>=1", "coin-=1"), exits=[], targets=[])
        self.assertEqual(gate(data)["state"], "ready")
        idle = model(step("begin", "wait", "begin"), exits=[], targets=[])
        self.assertEqual(gate(idle)["analysis"]["checks"]["B5"], "warning")
