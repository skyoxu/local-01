"""ADR-0047: isolate bad claims, their transitive consumers and ungrounded statements."""
import json
from unittest import TestCase
from workbench.mechanics_preview import preview
from workbench.tests.test_mechanics_feedback import fixture
from workbench.tests.test_mechanics_patch import source


class Preview(TestCase):
    def test_transitive_and_quantity_dependencies(self):
        raw = fixture()
        cards, energy = (g["facts"] for g in raw["mechanisms"])
        cards[2]["source_refs"] = []
        self.assertEqual(preview(source(),json.dumps(raw))["isolated"], 3)
        cards[2].update(kind="constraint",quantity_id="cap")
        energy[0]["kind"] = "condition"
        energy[1].update(quantity_id="cap")
        raw["quantities"] = [dict(id="cap",label="cap")]
        report = preview(source(),json.dumps(raw))
        self.assertEqual(report["isolated"],4)
        self.assertEqual(set(report),{"isolated","verified"})
        self.assertEqual(set(report["verified"][0]),{"sources"})
        cards[2]["source_refs"] = [dict(source_id="foreign",line=1,quote="text")]
        self.assertIsNone(preview(source(),json.dumps(raw)))
        cards[2]["id"] = cards[1]["id"]
        self.assertIsNone(preview(source(),json.dumps(raw)))
        self.assertIsNone(preview(source(),"{"))
        self.assertIsNone(preview(source(),json.dumps(fixture())))
