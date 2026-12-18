"""Aggregate failures, submit only defective IDs and validate the entire reconstructed result."""
from copy import deepcopy
import json
from unittest import TestCase

from workbench import mechanics_patch as patch
from workbench.gds_sources import DesignInput
from workbench.mechanics import MechanicSource
from workbench.native import NativeOutcome
from workbench.tests.test_mechanics import SOURCE, TASK
from workbench.tests.test_mechanics_feedback import TEXT, fact, fixture


def source(text=TEXT):
    return MechanicSource(SOURCE, 2, DesignInput("game.txt", text.encode(), "utf-8", text))


class LocalRepair(TestCase):
    def test_hard_errors_only_and_large_base(self):
        original = fixture()
        cards, energy = [group["facts"] for group in original["mechanisms"]]
        cards[1]["depends_on"] = ["draw"]
        energy[0]["quantity_id"] = "missing"
        energy[1]["source_refs"] *= 6
        for i in range(2):
            q = "value" + str(i)
            original["quantities"].append(dict(id=q,label=q))
            cards.append(dict(fact("cap"+str(i),"constraint",1,"恢复能量"), quantity_id=q))
        for i in range(95):
            cards.append(fact("independent"+str(i),"scope",2,"抽完后"))
        raw = json.dumps(original)
        self.assertGreater(len(raw.encode()),24576)
        plan = patch.diagnose(source(), raw)
        self.assertEqual(set(plan["issues"]), {"draw","turn","fill"})
        context = dict(patch=plan, errors=["cycle"])
        data = json.loads(patch.prompt(source(), context).split("\n",1)[1])
        self.assertEqual({r["id"] for r in data["facts"]}, set(plan["issues"]))
        self.assertNotIn("base",data)
        self.assertEqual(data["missing"],["missing"])
        good = fixture()["mechanisms"]
        corrections = [good[0]["facts"][1], *good[1]["facts"]]
        result = patch.merge(source(),plan,json.dumps(dict(facts=corrections,quantities=[])))
        projected = source().project(TASK,result)
        self.assertEqual(projected["record_count"],104)
        self.assertEqual(json.loads(result)["mechanisms"][0]["facts"][7:], cards[7:])
        self.assertEqual(len(projected["quantities"]),2)
        self.assertEqual(projected["quantity_warnings"],["cap0","cap1"])
        self.assertIsNone(patch.diagnose(source(),result))
        self.assertEqual(json.loads(raw),original)

    def test_unrelated_changes_rejected_and_merged_result_revalidated(self):
        raw = fixture()
        rows = raw["mechanisms"][0]["facts"]
        rows[1]["depends_on"] = ["missing"]
        plan = patch.diagnose(source(), json.dumps(raw))
        self.assertEqual(set(plan["issues"]),{"draw"})
        good = fixture()["mechanisms"][0]["facts"][1]
        for payload in (raw, dict(facts=[rows[0]],quantities=[]),dict(facts=[good,good],quantities=[]),
                        dict(facts=[good],quantities=[dict(id="extra",label="new")]), dict(facts=[],quantities=[])):
            with self.assertRaises(NativeOutcome):
                patch.merge(source(),plan,json.dumps(payload))
        with self.assertRaises(NativeOutcome):
            patch.merge(source(TEXT+"changed"),plan,json.dumps(dict(facts=[good],quantities=[])))
        wrong = deepcopy(good)
        wrong["source_refs"][0]["quote"] = "not present"
        result = patch.merge(source(),plan,json.dumps(dict(facts=[wrong],quantities=[])))
        with self.assertRaises(NativeOutcome):
            source().project(TASK,result)
        self.assertEqual(set(patch.diagnose(source(), result)["issues"]), {"draw"})

    def test_unusable_shape_and_duplicate_identity_have_no_safe_patch(self):
        raw = fixture()
        raw["mechanisms"][0]["facts"][1]["id"] = "tick"
        for text in ("{", "{}", json.dumps(raw), json.dumps(fixture())):
            self.assertIsNone(patch.diagnose(source(),text))
