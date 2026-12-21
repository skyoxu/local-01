"""Coverage under the original state and evaluation budgets."""
import unittest
from workbench.playable_model import inspect
from workbench.tests.test_playable_model import model, step


class Exploration(unittest.TestCase):
    def test_multiple_routes_do_not_starve_a_long_milestone(self):
        # A breadth-only queue spends its budget on combinations of unrelated counters.
        for track in ("altitude", "progress"):
            moves = [step("begin", key, "begin", update=key+"+=1") for key in ("a", "b", "c", track)]
            moves.append(step("begin", "finish", "done", guard=track+">=80"))
            data = model(*moves, values=["a=0", "b=0", "c=0", track+"=0"], resources=[])
            edges = []
            report = inspect(data, {"trigger"}, witnesses=edges)
            self.assertEqual(report["scope"], "limit")
            self.assertEqual(report["states"], 2048)
            self.assertEqual(report["checks"]["B4"], "observed")
            self.assertEqual({edge[0] for edge in edges}, {1, 2, 3, 4, 5})
            self.assertNotIn("pass", report["checks"].values())
            replay = []
            inspect(data, {"trigger"}, witnesses=replay)
            self.assertEqual(replay, edges)

    def test_ambiguous_shortcut_does_not_count_as_witnessed_progress(self):
        moves = [dict(step("begin", "open", "tunnel"), mode="unknown"),
                 step("tunnel", "walk", "done"), step("begin", "look", "begin")]
        edges = []
        result = inspect(model(*moves), {"trigger"}, witnesses=edges)
        self.assertEqual(edges, [(3, 0, 0)])
        self.assertEqual(result["steps_traversed"], 1)
        self.assertEqual(result["checks"]["B4"], "warning")

    def test_distinct_inventory_values_still_explored(self):
        data = model(step("begin", "wait", "begin", "coin<125", "coin+=1"),
                     step("begin", "leave", "done", "coin=125"))
        edges = []
        report = inspect(data, {"trigger"}, witnesses=edges)
        self.assertEqual(report["scope"], "complete")
        self.assertEqual(len(edges), 126)
        self.assertEqual(report["checks"]["B4"], "pass")
