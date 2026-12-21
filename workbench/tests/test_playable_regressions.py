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


class ConflictTests(unittest.TestCase):
    @staticmethod
    def race(limit, mode="deterministic", *extra):
        return model(step("begin", "tick", "begin", f"coin<{limit}", "coin+=1"),
                     *(dict(step("begin", "next", dest, f"coin>={limit}"), mode=mode)
                       for dest in ("begin", "done")), *extra, complete=False)

    def test_collision_after_the_quick_budget_cannot_prove_recovery(self):
        view = gate(self.race(2200))["analysis"]
        self.assertEqual(view["scope"], "limit")
        self.assertEqual(view["depth"]["states"], 2202)
        self.assertEqual(view["depth"]["conflicts"], 1)
        self.assertEqual(view["depth"]["targets"], [])
        for key in ("B2", "B3", "B4", "B5"):
            self.assertEqual(view["checks"][key], "warning")
        self.assertEqual(view["checks"]["B6"], "scoped")

    def test_quick_witnesses_and_blocking_conflict_use_only_certain_prefixes(self):
        for full in (True, False):
            edges = []
            r = inspect(dict(self.race(2), complete=full), {"trigger"}, witnesses=edges)
            self.assertEqual({edge[0] for edge in edges}, {1})
            self.assertEqual(r["checks"]["B3"], "block" if full else "warning")
            self.assertEqual(r["checks"]["B4"], "warning")
            self.assertEqual(r["targets_reached"], 0)
            self.assertEqual(r["checks"]["B5"], "warning")

    def test_independent_escape_and_valid_branch_kinds_still_work(self):
        for mode in ("choice", "random", "deterministic"):
            extra = [step("begin", "escape", "done", "coin>=2200")] if mode == "deterministic" else []
            r = inspect(self.race(2200, mode, *extra), {"trigger"})
            self.assertEqual(r["checks"]["B3"], "warning" if extra else "scoped")
            for key in ("B2", "B4", "B5"):
                self.assertEqual(r["checks"][key], "scoped")
        ordered = inspect(self.race(2200, "ordered"), {"trigger"})
        self.assertEqual(ordered["checks"]["B4"], "warning")
        self.assertEqual(ordered["checks"]["B3"], "scoped")

    def test_conflict_only_taints_the_matching_state_and_event(self):
        data = model(step("begin", "flip", "done"), step("begin", "flip", "begin", "coin=0"),
                     step("begin", "gain", "begin", "coin=0", "coin+=1"), complete=False)
        edges = []
        r = inspect(data, {"trigger"}, witnesses=edges)
        self.assertEqual(r["checks"]["B4"], "observed")
        self.assertEqual(r["checks"]["B2"], "scoped")
        self.assertEqual([i for i, _, _ in edges], [3, 1])
