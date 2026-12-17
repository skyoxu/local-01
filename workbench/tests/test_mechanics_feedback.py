"""AD-4, ADR-0032. Temporal feedback is not a circular proof or an overlapping operation."""
from copy import deepcopy
import json
import unittest

from workbench.gds_sources import DesignInput
from workbench.mechanics import MechanicSource
from workbench.mechanics_revisions import _propagate
from workbench.native import NativeOutcome
from workbench.tests.test_mechanics import SOURCE, TASK, reference


TEXT = "每回合抽牌，恢复能量。\n反复进行：抽完后出牌，弃牌洗回后抽完。"


def fact(key, kind, line, quote, *parents):
    return dict(id=key, kind=kind, status="explicit", detail=None, quantity_id=None, depends_on=list(parents),
                source_refs=[reference(line, quote, SOURCE)])


def fixture():
    return {"mechanisms": [
        dict(id="cards", title="抽牌", facts=[
            fact("tick", "trigger", 1, "每回合"), fact("draw", "result", 1, "抽牌", "tick"),
            fact("after", "condition", 2, "抽完后", "shuffle"),
            fact("play", "result", 2, "出牌", "after"), fact("shuffle", "result", 2, "弃牌洗回", "play")]),
        dict(id="energy", title="能量", facts=[
            fact("turn", "trigger", 1, "每回合"), fact("fill", "result", 1, "恢复能量", "turn")])
    ], "quantities":[]}


def project(raw, text=TEXT):
    source = MechanicSource(SOURCE, 2, DesignInput("game.txt", text.encode(), "utf-8", text))
    return source.project(TASK, json.dumps(raw))


class Gameplay(unittest.TestCase):
    def test_real_loop_keeps_every_citation_and_propagates_once(self):
        raw = fixture()
        groups = project(raw)["mechanisms"]
        self.assertEqual([f["depends_on"] for m in groups for f in m["facts"]],
                         [f["depends_on"] for m in raw["mechanisms"] for f in m["facts"]])
        self.assertEqual(groups[1]["facts"][0]["kind"], "trigger")
        for m in groups:
            for f in m["facts"]:
                self.assertTrue(f["sources"])
        groups[0]["facts"][2]["review_reason"] = "changed"
        _propagate(groups)
        self.assertEqual([f["id"] for m in groups for f in m["facts"] if f.get("review_reason")],
                         ["after","play","shuffle"])

    def test_shared_input_preserves_overlapping_triggers_and_distinct_results(self):
        raw = fixture()
        first, second = raw["mechanisms"]
        first["facts"][0] = fact("tick", "trigger", 1, "按按钮")
        second["facts"][0] = fact("turn", "trigger", 1, "按按钮")
        second["facts"].append(fact("hint", "trigger", 1, "按钮"))
        second["facts"][1] = fact("fill", "result", 3, "恢复能量")
        groups = project(raw, TEXT.replace("每回合", "按按钮") + "\n恢复能量")["mechanisms"]
        self.assertEqual([f["sources"][0]["excerpt"] for m in groups for f in m["facts"]
                          if f["kind"] == "trigger"], ["按按钮", "按按钮", "按钮"])

    def test_unguarded_cycles_and_duplicate_results_fail(self):
        text = TEXT.replace("反复进行", "操作顺序").replace("弃牌洗回", "弃牌放下")
        raw = json.loads(json.dumps(fixture(), ensure_ascii=False).replace("弃牌洗回", "弃牌放下"))
        with self.assertRaises(NativeOutcome):
            project(raw, text)
        for update in (dict(depends_on=["after"]), dict(depends_on=["missing"]),
                       dict(status="inferred", detail="推测"), dict(depends_on=["shuffle","play"])):
            raw = fixture()
            raw["mechanisms"][0]["facts"][2].update(update)
            with self.assertRaises(NativeOutcome):
                project(raw)
        raw = fixture()
        raw["mechanisms"][1]["facts"][1]["source_refs"] = deepcopy(raw["mechanisms"][0]["facts"][1]["source_refs"])
        with self.assertRaises(NativeOutcome):
            project(raw)
