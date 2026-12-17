"""ADR-0046. Exercise bounded, scoped correction with real preview receipts and a synthetic executor."""
from unittest import TestCase

from workbench import artifact_catalog, delivery_preflight, delivery_repair, delivery_selection
from workbench.paths import ProjectError
from workbench.tests import test_delivery_repair as fixture


class Refinement(TestCase):
    def setUp(self):
        fixture.RepairTests.setUp(self)
        self.response["trial"] = []
        self.post(delivery_selection.CHANGE, action="directory", generation=1, operation_id="directory")
        self.body = dict(operation_id="sequence", version_id=self.root["version_id"], sha256=self.root["sha256"],
                         action="suggest", line=0, issue="G4", budget=True)

    def send(self, attempt, **changes):
        return self.post(delivery_preflight.ROUTE, **dict(self.body, attempt=attempt, **changes))

    def complete(self, attempt):
        self.assertEqual(self.send(attempt)["phase"], "writing")
        fixture.until(lambda: not self.server.execution.running)
        result = self.send(attempt, action="suggest_status")
        self.assertEqual(result["phase"], "ready", result)
        self.assertEqual(result, self.send(attempt))
        return result

    def test_prior_errors_and_candidate_are_used_once_then_stop_on_pass(self):
        originals = self.post(artifact_catalog.LIST_ROUTE)["artifacts"]
        first = self.complete(1)
        self.assertEqual(first["check"]["issues"][0]["code"], "unresolved_led_input_or_operation")
        for changes in (dict(issue="G3"),dict(line=1),dict(sha256="0"*64),dict(operation_id="other")):
            with self.assertRaises(ProjectError):
                self.send(2, **changes)
        second = self.complete(2)
        self.assertEqual(second["check"]["issues"], [])
        retry = self.response["trial"][1]
        self.assertEqual(retry["previous_candidate"], first["append"])
        self.assertEqual(retry["errors"][0]["lines"], first["check"]["issues"][0]["lines"])
        self.assertIn("输入", retry["errors"][0]["guidance"])
        with self.assertRaises(ProjectError):
            self.send(3)
        self.assertEqual(self.calls[delivery_repair.ROLE],2)
        self.assertEqual(originals, self.post(artifact_catalog.LIST_ROUTE)["artifacts"])

    def test_five_total_attempts_no_skips_and_no_sixth(self):
        self.response["fail"] = 5
        for number in (0, True, 2, 5, 6, -1, "2"):
            with self.assertRaises(ProjectError):
                self.send(number)
        for number in range(1,6):
            receipt = self.complete(number)
            self.assertTrue(receipt["check"]["issues"])
            if number > 1:
                retry = self.response["trial"][-1]
                self.assertEqual(retry["attempt"], number)
                self.assertIn(f"missing-{number-1}", retry["previous_candidate"])
                self.assertEqual(len(retry["earlier_errors"]), number-2)
        with self.assertRaises(ProjectError):
            self.send(6)
        self.assertEqual(self.calls[delivery_repair.ROLE],5)

    def test_question_is_not_a_failed_precheck(self):
        self.response["ask"] = True
        self.assertEqual(self.complete(1)["append"], "")
        with self.assertRaises(ProjectError):
            self.send(2)
        self.assertEqual(self.calls[delivery_repair.ROLE],1)
