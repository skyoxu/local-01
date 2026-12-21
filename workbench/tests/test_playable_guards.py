"""Proofs are scoped to the extracted rules and never override the gate."""
import unittest
from workbench.playable_model import inspect
from workbench.tests.test_playable_model import model, step


def scenario():
    # Routing an exhausted drone to the hangar cannot send it onward to takeoff.
    return model(step("begin", "drain", "route", update="power-=3"),
                 dict(step("route", "dispatch", "hangar", "power<=0"), mode="ordered"),
                 dict(step("route", "dispatch", "takeoff"), mode="ordered"),
                 step("takeoff", "abort", "hangar", "power<=0"),
                 step("takeoff", "fly", "begin"),
                 step("begin", "wait", "begin", update="clock+=1"),
                 values=["power=10", "clock=0"], resources=["power"], complete=False)


class GuardProofs(unittest.TestCase):
    def run_analysis(self, data):
        result = inspect(data, {"trigger"}, explain=True)
        self.assertNotIn("pass", result["checks"].values())
        self.assertFalse(any(f["status"] == "block" for f in result["findings"]))
        return {item["step"]: item for item in result.get("unwitnessed", [])}

    def test_ordered_fallback_retains_only_surviving_interval(self):
        data = scenario()
        missing = self.run_analysis(data)
        self.assertEqual(missing[4], dict(step=4, origin="takeoff", event="abort",
                                         reason="guard_excluded", guard="power<=0"))
        plain = inspect(data, {"trigger"})
        self.assertEqual(plain["scope"], "limit")
        self.assertNotIn("unwitnessed", plain)

    def test_another_route_or_write_can_reach_the_guard(self):
        data = scenario()
        data["steps"][2]["updates"] = ["power=0"]
        self.assertNotIn(4, self.run_analysis(data))
        data["steps"][2]["updates"] = ["power-=2"]
        self.assertNotIn(4, self.run_analysis(data))
        data = scenario()
        data["steps"][1]["guards"].append("clock>0")
        self.assertNotIn(4, self.run_analysis(data))

    def test_unknown_rejected_and_unexplored_are_not_proofs(self):
        data = scenario()
        data["steps"].append(step("begin", "late", "done", "clock>=99999"))
        self.assertEqual(self.run_analysis(data)[7]["reason"], "budget")
        data["steps"][6]["facts"] = ["old"]
        self.assertNotEqual(self.run_analysis(data)[4]["reason"], "guard_excluded")
        data["steps"][6] = dict(step("begin", "jump", "done"), mode="unknown")
        self.assertEqual(self.run_analysis(data)[4]["reason"], "uncertain")

    def test_cycle_with_changing_input_is_widened(self):
        data = scenario()
        data["steps"][3]["guards"] = ["power=2"]
        self.assertEqual(self.run_analysis(data)[4]["reason"], "budget")
