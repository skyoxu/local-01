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
        self.assertNotIn("untested_counters", inspect(data, {"trigger"}, explain=True))
        data["steps"][-1]["facts"] = ["unverified"]
        self.assertNotIn("untested_counters", inspect(data, {"trigger"}, explain=True))

    def test_resource_review_separates_open_balances_from_telemetry(self):
        from workbench.playable_model import _parse
        from workbench.playable_audit import resource_review
        data = model(step("begin", "mine", "begin", update="ore+=1"),
                     step("begin", "report", "done", update="visits+=1"),
                     step("begin", "use", "done", "ore>=1", "ore-=1"),
                     values=["ore=0", "visits=0"], resources=["ore"])
        steps = _parse(data, {"trigger"})[5]
        self.assertEqual(resource_review(steps, {"ore"}, False), ["visits"])
        self.assertEqual(resource_review(steps, {"ore"}, True), [])
        self.assertEqual(resource_review(steps, {"ore", "visits"}, True), ["visits"])
        self.assertIn("eligibility and affordability", PROMPT)
        self.assertIn("spent or reserved", PROMPT)
