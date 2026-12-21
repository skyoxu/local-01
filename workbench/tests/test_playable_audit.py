"""Generic extraction diagnostics, independent of event and variable names."""
import unittest
from workbench.playable_model import inspect, PROMPT
from workbench.tests.test_playable_model import model, step


class ExtractionAudit(unittest.TestCase):
    def test_counter_only_recorded_without_any_gate(self):
        data = model(step("begin", "collect", "begin", update="parts+=1"),
                     step("begin", "assemble", "done"), values=["parts=0"], resources=[])
        report = inspect(data, {"trigger"}, explain=True)
        self.assertEqual(report["untested_counters"], ["parts"])
        self.assertEqual(report["checks"]["B4"], "observed")
        self.assertNotIn("untested_counters", inspect(data, {"trigger"}))
        self.assertIn("ownership", PROMPT)

    def test_transitive_read_and_missing_source(self):
        data = model(step("begin", "move", "mid", update="coin+=1"),
                     step("mid", "total", "end", update="price=coin+1"),
                     step("end", "open", "done", guard="price=2"))
        self.assertEqual(inspect(data, {"trigger"}, explain=True)["untested_counters"], [])
        data["steps"][-1]["facts"] = ["unverified"]
        self.assertNotIn("untested_counters", inspect(data, {"trigger"}, explain=True))
