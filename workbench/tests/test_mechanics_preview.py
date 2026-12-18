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


    def test_bad_edge_shape_does_not_drop_independent_evidence(self):
        for links in (None,"tick",["tick"]*25):
            with self.subTest(links=links):
                raw = fixture()
                raw["mechanisms"][0]["facts"][2]["depends_on"] = links
                report = preview(source(),json.dumps(raw))
                self.assertEqual(report["isolated"],3)
                excerpts = [ref["excerpt"] for row in report["verified"] for ref in row["sources"]]
                self.assertEqual(excerpts,["每回合","抽牌","每回合","恢复能量"])
                self.assertEqual(raw["mechanisms"][0]["facts"][2]["depends_on"],links)
