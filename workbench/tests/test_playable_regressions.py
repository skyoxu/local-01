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

    def test_initial_resource_trap_has_the_same_verdict_with_idle_actions(self):
        leave = step("begin", "unlock", "hall", "keys>=1", "keys-=1")
        for idle in ([], [step("begin", "look", "begin")],
                     [step("begin", "refresh", "begin", update="keys=0")]):
            with self.subTest(idle=idle):
                data = model(*idle, leave, values=["keys=0"], resources=["keys"], exits=[], targets=[])
                view = gate(data)
                self.assertEqual(view["state"], "blocked")
                self.assertEqual({i["check"] for i in view["analysis"]["issues"]}, {"B1", "B6"})
                self.assertEqual(gate(dict(data, complete=False))["state"], "warning")

    def test_trap_depends_on_the_path_to_it_not_an_unrelated_unknown(self):
        enter = step("begin", "enter", "shop")
        extra = dict(step("begin", "other", "begin"), mode="unknown")
        idle = step("shop", "inspect", "shop")
        pay = step("shop", "pay", "begin", "coin>=1", "coin-=1")
        for moves in ([enter, extra], [extra, enter]):
            data = model(*moves, idle, pay, exits=[], targets=[])
            view = gate(data)
            self.assertEqual(view["state"], "blocked")
            self.assertEqual({i["check"] for i in view["analysis"]["issues"]}, {"B5", "B6"})
            for item in view["analysis"]["issues"]:
                self.assertEqual(item["path"], ["begin", "enter", "shop"])
        possible = model(dict(enter, mode="unknown"), idle, pay, exits=[], targets=[])
        self.assertEqual(gate(possible)["state"], "warning")
        for escape in (step("shop", "back", "begin"), step("shop", "earn", "shop", "coin=0", "coin+=1")):
            self.assertEqual(gate(model(enter, idle, pay, escape, exits=[], targets=[]))["state"], "ready")
            self.assertEqual(gate(model(enter, idle, pay, dict(escape, mode="unknown"),
                                        exits=[], targets=[]))["state"], "warning")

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


class ResourceTests(unittest.TestCase):
    def test_shortage_is_independent_of_comparison_direction_and_strictness(self):
        enter = step("begin", "enter", "shop")
        idle = step("shop", "look", "shop")
        earn = step("shop", "earn", "shop", "coin=0", "coin+=1")
        for guard in ("coin>=1", "coin>0", "coin>=cost", "cost<=coin", "zero<coin",
                      "coin>cost-1", "cost<=coin+0", "cost<=coin-zero", "coin=cost", "cost==coin"):
            pay = step("shop", "pay", "begin", guard, "coin-=1")
            for start in ("begin", "shop"):
                with self.subTest(guard=guard, start=start):
                    data = model(enter, idle, pay, initial=start, exits=[], targets=[],
                                 values=["coin=0", "cost=1", "zero=0"])
                    closed = gate(data)
                    self.assertEqual(closed["state"], "blocked")
                    self.assertEqual({i["check"] for i in closed["analysis"]["issues"]},
                                     {"B1" if start == "shop" else "B5", "B6"})
                    partial = gate(dict(data, complete=False))["analysis"]
                    self.assertEqual(partial["depth"]["shortages"], 1)
                    self.assertEqual(partial["checks"]["B6"], "warning")
                    self.assertEqual(gate(dict(data, steps=[enter, idle, pay, earn]))["state"], "ready")

    def test_other_failures_do_not_establish_a_shortage(self):
        for guards in (["coin<0"], ["coin!=0"], ["coin>coin"], ["coin>=coin+1"],
                       ["cost<coin-coin"], ["coin>0", "flag=on"], ["flag=coin"], ["cost<0"]):
            with self.subTest(guards=guards):
                action = dict(step("begin", "open", "done"), guards=guards)
                data = model(step("begin", "wait", "begin"), action, values=["coin=0", "cost=1", "flag=off"],
                             targets=[], exits=[])
                self.assertEqual(gate(data)["state"], "warning")
                self.assertEqual(gate(dict(data, complete=False))["analysis"]["depth"]["shortages"], 0)


    def test_equivalent_balance_writes_share_the_same_verdict(self):
        for full in (True, False):
            for action in ("coin-=1", "coin=coin-1", "coin+=1", "coin=coin+1", "coin=1+coin",
                           "coin-=cost", "coin=coin-cost", "coin=cost+coin", "coin+=cost"):
                with self.subTest(action=action, full=full):
                    data = model(step("begin", "pay", "done", update=action),
                                 values=["coin=0", "cost=1"], complete=full)
                    view = gate(data)
                    self.assertEqual(view["state"], "warning")
                    self.assertEqual(view["analysis"]["checks"]["B6"], "warning")
                    self.assertEqual(view["analysis"]["resource_review"], ["coin"])
                    self.assertEqual(data["steps"][0]["updates"], [action])

    def test_guarded_spending_and_non_delta_formulas_remain_distinct(self):
        for action in ("charge-=fee", "charge=charge-fee"):
            spend = step("begin", "pay", "after", "charge>=fee", action)
            result = gate(model(spend, step("after", "end", "done", "charge=2"),
                                values=["charge=5", "fee=3"], resources=["charge"]))
            self.assertEqual(result["state"], "ready")
        for action in ("coin=limit-cost", "coin=limit-coin", "coin=2"):
            reset = step("begin", "reset", "done", update=action)
            result = gate(model(reset, values=["coin=1", "limit=5", "cost=1"]))
            self.assertEqual(result["state"], "ready")

    def test_counter_diagnostics_and_projection_agree_across_spellings(self):
        for action in ("visits+=1", "visits=visits+1", "visits=1+visits"):
            data = model(step("begin", "end", "done", update=action),
                         values=["visits=0"], resources=[], complete=False)
            r = inspect(data, {"trigger"}, explain=True)
            self.assertEqual(r["untested_counters"], ["visits"])
            self.assertEqual(r["depth"]["hidden"], ["visits"])
