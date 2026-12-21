"""ADR-0054. State projection must preserve the expression safety boundary."""
import unittest
from workbench.playable_model import _parse
from workbench.playable_projection import project
from workbench.tests.test_playable_model import model, step


def reduce(data):
    start, _, _, initial, resources, steps, *_ = _parse(data, {"trigger"})
    return project(start[0], initial, steps, resources)


class Projection(unittest.TestCase):
    def test_ledger_resets_and_milestones(self):
        data = model(step("begin", "start", "station", update="miles=0"),
                     step("station", "ride", "junction", update="miles+=1"),
                     step("junction", "again", "station", "leg=1", "leg=2"),
                     step("junction", "finish", "done", "leg=2"), values=["leg=1"], resources=[])
        _, keys, hidden = reduce(data)
        self.assertEqual(hidden, ["miles"])
        self.assertIn("leg", keys["station"])
        data["steps"][0]["updates"] = []
        self.assertFalse(reduce(data)[2])

    def test_live_dependencies_and_assignment_types(self):
        data = model(step("begin", "forge", "room", update="weight=mass+2"),
                     step("room", "pay", "done", "weight>fee", "ore-=fee"),
                     values=["mass=1", "weight=0", "ore=1", "fee=2", "label=red"], resources=["ore"])
        _, live, hidden = reduce(data)
        self.assertFalse(hidden)
        self.assertEqual(set(live["begin"]), {"mass", "fee", "ore", "label"})
        self.assertIn("weight", live["room"])
        data["steps"][0]["updates"] = ["label=1"]
        self.assertIn("label", reduce(data)[1]["begin"])

    def test_budget_and_resources_never_disappear(self):
        unbounded = model(step("begin", "wait", "begin", update="ticks+=1"),
                          values=["ticks=0"], resources=[])
        self.assertEqual(reduce(unbounded)[2], [])
        resource = model(step("begin", "collect", "done", update="coin+=1"))
        self.assertFalse(reduce(resource)[2])
        many = model(*(step("begin", str(i), "done", update="k%d=1" % i) for i in range(65)))
        self.assertIsNone(reduce(many))
