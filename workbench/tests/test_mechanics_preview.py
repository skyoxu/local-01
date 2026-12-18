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
        self.assertEqual(set(report),{"isolated","verified","excluded"})
        self.assertEqual(set(report["verified"][0]),{"sources","number"})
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

    def test_missing_or_invalid_field_quarantines_only_affected_rows(self):
        from workbench import mechanics_patch as patch
        for value in ({"quantity_id":[]},{"depends_on":[{}]},{"unexpected":"private"},None):
            raw = fixture()
            target = raw["mechanisms"][0]["facts"][2]
            if value is not None:
                target.update(value)
            else:
                target.pop("detail")
            text = json.dumps(raw)
            view = preview(source(),text)
            self.assertEqual([r["number"] for r in view["verified"]],[1,2,6,7])
            self.assertEqual([r["number"] for r in view["excluded"]],[3,4,5])
            self.assertEqual(view["excluded"][0]["reason"],"shape")
            self.assertNotIn("private",json.dumps(view))
            plan = patch.diagnose(source(),text)
            delta = dict(facts=[fixture()["mechanisms"][0]["facts"][2]],quantities=[])
            merged = patch.merge(source(),plan,json.dumps(delta))
            self.assertIsNone(patch.diagnose(source(),merged))
