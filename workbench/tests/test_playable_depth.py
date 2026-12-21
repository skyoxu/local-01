"""ADR-0054. Compare the reduced transition relation with exhaustive enumeration."""
import random
import unittest
from workbench.playable_model import _parse
from workbench.playable_depth import cached_explore, explore, static_conflicts
from workbench.tests.test_playable_model import model, step


def inputs(data):
    start, targets, exits, initial, resources, steps, modes, omitted, _, _ = _parse(data, {"trigger"})
    assert not omitted
    return (start[0], initial, resources, steps, exits, targets), modes


class Depth(unittest.TestCase):
    def test_equivalence_on_seeded_finite_machines(self):
        rng = random.Random(54)
        for _ in range(100):
            rows = []
            for origin in ("begin", "hub", "box"):
                for event in ("take", "leave"):
                    mode = rng.choice(["choice", "random", "ordered"])
                    for _ in range(2):
                        row = step(origin, event, rng.choice(["begin", "hub", "box", "done"]))
                        row["mode"] = mode
                        row["guards"] = rng.choice([[], ["x>=y"], ["y=1"], ["x=0"]])
                        row["updates"] = rng.choice([["x=1"], ["x=0"], ["y=0"], ["y=1"], ["z=1"], []])
                        rows.append(row)
            args, _ = inputs(model(*rows, values=["x=0", "y=1", "z=0"], resources=[]))
            small = explore(*args)
            full = explore(*args, compress=False)
            for key in ("status", "targets", "rules", "conflicts", "unassigned"):
                self.assertEqual(full[key], small[key])
            self.assertEqual(bool(full["without_exit"]), bool(small["without_exit"]))
            if full["stalls"]:
                self.assertTrue(small["stalls"])

    def test_deterministic_collision_survives_dead_writes(self):
        args, modes = inputs(model(step("begin", "enter", "done", update="log=0"),
                                   step("begin", "enter", "done", update="log=1")))
        self.assertFalse(static_conflicts(args[3], modes))
        self.assertEqual(explore(*args)["conflicts"], 1)

    def test_budget_stop_never_claims_exhaustion(self):
        args, _ = inputs(model(step("begin", "pump", "begin", update="coin+=1"),
                               step("begin", "escape", "done", "coin>50")))
        self.assertEqual(explore(*args, limit=4)["status"], "state_limit")
        self.assertEqual(explore(*args, budget=8)["status"], "rule_limit")
        invalid, _ = inputs(model(step("begin", "go", "done", "unset>0")))
        self.assertEqual(explore(*invalid)["status"], "invalid")

    def test_no_progress_and_resource_exhaustion(self):
        args, _ = inputs(model(step("begin", "look", "begin"),
                               step("begin", "depart", "done", "coin>=1")))
        out = cached_explore(*args)
        self.assertEqual([out[k] for k in ("stalls", "shortages", "without_exit")], [1, 1, 1])
        out["targets"].append("done")
        self.assertEqual(cached_explore(*args)["targets"], [])
        args[1]["coin"] = 1
        self.assertEqual(cached_explore(*args)["targets"], ["done"])
