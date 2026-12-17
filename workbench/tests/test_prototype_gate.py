"""ADR-0046. Isolated fixtures only. Exercise public preflight, immutable sample and offline ZIP."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from workbench import delivery_package, prototype_gate
from workbench.tests import test_handoff_combination as samples, test_delivery_export as exports
from workbench.tests.test_delivery_match import DeliveryFixture
from workbench.tests.test_playable_model import model, step


class GateTests(DeliveryFixture, unittest.TestCase):
    def test_unreachable_required_target_blocks_and_preserves_path(self):
        raw = samples.extraction(self.source["id"])
        raw["playability"] = model(step("begin","go","begin"))
        graph = raw["playability"]
        graph["initial_fact"] = "pay"
        graph["steps"][0]["facts"] = ["pay"]
        graph["targets"][0]["fact"] = graph["exits"][0]["fact"] = "reveal"
        with patch.object(samples, "extraction", return_value=raw):
            self.ready()
        view, combo = self.evaluate()
        self.assertIsNone(combo)
        self.assertEqual(view["prototype"]["state"], "blocked")
        self.assertEqual({i["detail"]["check"] for i in view["gaps"] if i["actual"]=="prototype_blocked"},
                         {"B2","B4"})

    def test_ambiguous_data_cannot_hide_a_known_failure(self):
        f = dict(status="pending",code="dbt_unit_ambiguous",sources=[dict(line=8)])
        layer = dict(status="pending",applicability="applicable",findings=[f])
        self.assertTrue(prototype_gate.caution("G2",layer))
        self.assertFalse(prototype_gate.caution("G1",layer))
        self.assertFalse(prototype_gate.caution("G2",dict(layer,status="stale")))
        self.assertFalse(prototype_gate.caution("G2",dict(layer,findings=[f,dict(f,status="issue")])))
        self.assertFalse(prototype_gate.caution("G2",dict(layer,findings=[])))
        self.assertEqual(prototype_gate.describe({"G2":layer},None,None)["state"],"waiting")


class WarningPackage(exports.OwnerFixture, unittest.TestCase):
    def test_nonblocking_questions_travel_in_synthetic_export(self):
        with patch.object(samples, "extraction", return_value=samples.extraction(self.source["id"], pending=True)):
            body = exports.ExportTests.sign(self)
        with ZipFile(BytesIO(exports.ExportTests.download(self,body))) as z:
            record = json.loads(z.read(delivery_package.PORTFOLIO))
        prototype = record["evidence"]["binding"]["prototype"]
        self.assertEqual(prototype["state"],"warning")
        self.assertEqual(prototype["analysis"]["pending"],["guess","overflow"])
        self.assertEqual(prototype["blockers"],0)
