"""ADR-0054. Scoped findings are independent and never substitute for a full pass."""
from copy import deepcopy
import unittest

from workbench.playable_model import inspect
from workbench.tests.test_playable_model import model, step


class Judgments(unittest.TestCase):
    def test_scoped_checks_and_balance_review(self):
        data = model(step("begin", "open", "done", "coin>=1", "coin-=1"),
                     step("begin", "ship", "done", update="packages+=1"),
                     values=["coin=1", "packages=0"], complete=False)
        old = deepcopy(data)
        report = inspect(data, {"trigger"})
        self.assertEqual(report["checks"], dict(B1="observed", B2="scoped", B3="scoped",
                                                B4="observed", B5="scoped", B6="warning"))
        self.assertEqual(report["resource_review"], ["packages"])
        self.assertEqual(data, old)
        data["steps"][1]["guards"] = ["packages=0"]
        self.assertEqual(inspect(data, {"trigger"})["checks"]["B6"], "scoped")

    def test_deep_search_does_not_relabel_witnesses(self):
        data = model(step("begin", "pay", "begin", "coin>0", "coin-=1"),
                     step("begin", "finish", "done", "coin=0"), values=["coin=3000"])
        witnesses = []
        report = inspect(data, {"trigger"}, witnesses=witnesses)
        self.assertEqual(report["states"], 2048)
        self.assertEqual(report["depth"]["status"], "exhausted")
        self.assertEqual(report["depth"]["rules"], 2)
        self.assertEqual(report["checks"]["B4"], "scoped")
        self.assertEqual(report["checks"]["B6"], "scoped")
        self.assertEqual({x[0] for x in witnesses}, {1})
        self.assertEqual(report["steps_traversed"], 1)

    def test_no_exit_and_no_progress_do_not_prevent_static_checks(self):
        data = model(step("begin", "inspect", "begin"), step("begin", "pay", "done", "coin>=1"),
                     complete=False)
        report = inspect(data, {"trigger"})
        for code in ("B2", "B4", "B5", "B6"):
            self.assertEqual(report["checks"][code], "warning")
        self.assertEqual(report["checks"]["B3"], "scoped")
        self.assertEqual(report["depth"]["shortages"], 1)
        self.assertNotIn("block", report["checks"].values())

    def test_only_budget_independent_evidence_survives_open_counter(self):
        data = model(step("begin", "wait", "begin", update="coin+=1"),
                     step("begin", "pay", "done", "coin>=4", "coin-=4"))
        report = inspect(data, {"trigger"})
        self.assertEqual(report["conflict_method"], "static")
        self.assertEqual(report["checks"]["B3"], "scoped")
        self.assertEqual(report["checks"]["B2"], "warning")
        self.assertEqual(report["checks"]["B6"], "warning")

    def test_uncertain_unsupported_or_colliding_branches_stay_pending(self):
        for bad in (dict(step("begin", "enter", "trap"), mode="unknown"),
                    dict(step("begin", "enter", "trap"), facts=["stale"]),
                    step("begin", "enter", "trap")):
            data = model(step("begin", "enter", "done"), bad, complete=False)
            result = inspect(data, {"trigger"})
            self.assertEqual(result["checks"]["B3"], "warning")
            self.assertEqual(result["checks"]["B2"], "warning")
            self.assertEqual(result["checks"]["B5"], "warning")

    def test_disjoint_integer_guards_with_infinite_unrelated_clock(self):
        data = model(step("begin", "tick", "begin", update="coin+=1"),
                     step("begin", "go", "done", "coin<3"),
                     step("begin", "go", "room", "coin>=3"))
        self.assertEqual(inspect(data, {"trigger"})["checks"]["B3"], "scoped")
        data["steps"][1]["guards"] = ["coin<=3"]
        self.assertEqual(inspect(data, {"trigger"})["checks"]["B3"], "warning")

    def test_nonprogress_is_not_a_resource_or_mobility_pass(self):
        data = model(step("begin", "look", "begin"), step("begin", "buy", "done", "coin>=2"))
        checks = inspect(data, {"trigger"})["checks"]
        self.assertEqual(checks["B1"], "block")
        self.assertEqual(checks["B2"], "block")
        self.assertEqual(checks["B5"], "warning")
        self.assertEqual(checks["B6"], "block")

    def test_repeating_route_and_stall_are_separate(self):
        data = model(step("begin", "go", "hub"), step("hub", "return", "begin"), complete=False)
        checks = inspect(data, {"trigger"})["checks"]
        self.assertEqual(checks["B2"], "warning")
        self.assertEqual(checks["B5"], "scoped")
