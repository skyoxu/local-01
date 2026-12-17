"""Review finding and design-test projection against exact GDD evidence."""

from dataclasses import replace
import json
import unittest

from workbench.gds_sources import DesignInput
from workbench.native import NativeOutcome
from workbench.pillars import PillarSource
from workbench.tests.pillar_fixtures import CURIOSITY, GDD, MECHANIC, MECHANIC_SUPPORT, PILLAR, fixture_result


class PillarProjectionTests(unittest.TestCase):
    def setUp(self):
        document = DesignInput("design.txt", GDD.encode("utf-8"), "utf-8", GDD)
        self.source = PillarSource("a" * 64, 1, document)
        self.task = {"workspace_id": "workspace", "project_id": "project", "task_id": "review",
                     "operation_id": "review", "base_revision": 1}

    def test_rejects_invalid_quotes_duplicate_findings_and_missing_evidence_roles(self):
        for failure in ("fabrication", "duplicate", "overlap", "missing roles", "unresolved test", "missing aspect"):
            with self.subTest(failure=failure):
                raw = fixture_result()
                fit = raw["mechanic_fit"]["findings"]
                if failure == "fabrication":
                    fit[0]["references"][1]["quote"] = "不存在的原文"
                elif failure == "duplicate":
                    fit.append(fit[0])
                elif failure == "overlap":
                    fit[0]["references"][1] = {"kind": "mechanic", "line": 7, "quote": "预知代价"}
                elif failure == "missing roles":
                    fit[0]["references"][1]["kind"] = "premise"
                elif failure == "unresolved test":
                    raw["design_test"] = None
                else:
                    del raw["additional_pillar"]
                with self.assertRaises(NativeOutcome) as caught:
                    self.source.project(self.task, json.dumps(raw))
                self.assertEqual(caught.exception.diagnostic, "invalid_pillar_result")

    def test_pillar_conflict_requires_two_documented_entries(self):
        raw = fixture_result()
        other_pillar = {"kind": "pillar", "line": 10, "quote": CURIOSITY}
        finding = {"reason": "Evaluate the design priorities.", "candidate_wording": None, "direction": None,
                   "references": [raw["individual_validation"]["findings"][0]["references"][0], other_pillar]}
        raw["cross_pillar_conflicts"] = {"outcome": "tension", "reason": "Evaluate two pillars.", "findings": [finding]}

        result = self.source.project(self.task, json.dumps(raw))
        refs = result["pillar_review"]["aspects"]["cross_pillar_conflicts"]["findings"][0]["sources"]
        self.assertEqual([ref["entry_id"] for ref in refs], ["pillar:6", "pillar:9"])
        for right in ({"kind": "pillar", "line": 8, "quote": "盐币上限"},
                      {"kind": "pillar", "line": 12, "quote": MECHANIC},
                      {"kind": "pillar", "line": 2, "quote": "团队也考虑了内容安排。"}):
            with self.subTest(reference=right), self.assertRaises(NativeOutcome):
                finding["references"][1] = right
                self.source.project(self.task, json.dumps(raw))

    def test_design_test_cannot_retarget_a_different_mechanic(self):
        raw = fixture_result()
        fit = raw["mechanic_fit"]
        fit["outcome"] = "mixed"
        fit["findings"].append({
            "reason": "The reward carries clues forward.", "candidate_wording": None, "direction": "supports",
            "references": [{"kind": "pillar", "line": 10, "quote": CURIOSITY},
                           {"kind": "mechanic", "line": 14, "quote": MECHANIC_SUPPORT}],
        })
        test = raw["design_test"]
        projected = self.source.project(self.task, json.dumps(raw))["pillar_review"]["design_test"]
        self.assertEqual(projected["mechanic_anchor"]["excerpt"], MECHANIC)
        self.assertEqual(projected["observable_term"], "翻牌")
        for change in ({"finding_index": 1},
                       {"finding_index": 1, "mechanic_reference": {"line": 14, "quote": MECHANIC_SUPPORT}},
                       {"observable_question": "玩家会记得上一航程的线索吗？"},
                       {"mechanic_reference": {"line": 7, "quote": PILLAR}},
                       {"first_option": "先公开上限", "second_option": "先公开精确值"}):
            with self.subTest(change=change), self.assertRaises(NativeOutcome):
                self.source.project(self.task, json.dumps({**raw, "design_test": {**test, **change}}))

    def test_mechanic_citations_cover_body_and_term_cannot_come_from_the_label_only(self):
        raw = fixture_result()
        fit = raw["mechanic_fit"]["findings"][0]
        design = raw["design_test"]

        def choose_ref(line, quote):
            fit["references"][1].update(line=line, quote=quote)
            design["mechanic_reference"].update(line=line, quote=quote)

        choose_ref(11, "翻牌机制")
        with self.assertRaises(NativeOutcome):
            self.source.project(self.task, json.dumps(raw))

        label = "绕航通行机制："
        text = GDD.replace(MECHANIC, label + MECHANIC)
        source = replace(self.source, document=DesignInput("design.txt", text.encode("utf-8"), "utf-8", text))
        choose_ref(12, label)
        with self.assertRaises(NativeOutcome):
            source.project(self.task, json.dumps(raw))
        choose_ref(12, label + MECHANIC)
        projected = source.project(self.task, json.dumps(raw))["pillar_review"]["design_test"]
        anchor = projected["mechanic_anchor"]
        self.assertEqual(text[anchor["body_start"]:anchor["end"]], MECHANIC)

        design.update(observable_term="绕航通行", first_option="绕航通行后公布代价",
                      observable_question="绕航通行之后玩家能否预知代价？")
        with self.assertRaises(NativeOutcome):
            source.project(self.task, json.dumps(raw))

    def test_bound_fit_requires_current_fact_coverage_including_the_observable_term(self):
        raw = fixture_result(mechanic_quote="先支付盐币并翻牌")
        def source(quote, status="verified"):
            start = GDD.index(quote)
            ref = dict(source_id=self.source.id, revision=1, sha256=self.source.document.sha256, line=12,
                       start=start, end=start+len(quote), excerpt=quote)
            fact = dict(evidence_status=status, status="explicit", sources=[ref])
            snapshot = dict(task_id="extract", result_id="extracted", input_scope={"kind":"revision_sections"},
                            mechanisms=[dict(id="pay", facts=[dict(fact, id="spend")])])
            return replace(self.source, event="pinned", mechanics=snapshot)

        good = source("玩家先支付盐币并翻牌")
        review = good.project(self.task, json.dumps(raw))["pillar_review"]
        principle, behavior = review["aspects"]["mechanic_fit"]["findings"][0]["sources"]
        self.assertEqual(principle["pillar_id"], review["catalog"]["pillar:6"]["pillar_id"])
        self.assertEqual((behavior["mechanic_id"], behavior["fact_ids"]), ("pay", ["spend"]))
        self.assertEqual(good.project(self.task, json.dumps(raw))["pillar_review"]["design_test"]["observable_term"], "翻牌")
        for bound in (source("玩家先"), source("先支付盐币并翻"), source("揭示本次代价"),
                      source("先支付盐币并翻牌", "needs_review"), source("先支付盐币并翻牌", "discarded")):
            with self.assertRaises(NativeOutcome):
                bound.project(self.task, json.dumps(raw))
        raw["mechanic_fit"].update(outcome="insufficient", findings=[])
        raw["design_test"] = None
        result = source("揭示本次代价").project(self.task, json.dumps(raw))["pillar_review"]
        self.assertIsNone(result["design_test"])
        self.assertEqual(result["aspects"]["mechanic_fit"]["outcome"], "insufficient")
