"""ADR-0047: an explicit fact is grounded by source excerpts alone."""
import json
from unittest import TestCase

from workbench import mechanics_patch, mechanics_revalidation, save_evidence
from workbench.native import NativeOutcome
from workbench.tests.test_mechanics_feedback import fixture, project
from workbench.tests.test_mechanics_patch import source


class VerifiedExcerpts(TestCase):
    def test_detail_never_becomes_evidence_or_triggers_a_patch(self):
        raw = fixture()
        expected = project(raw)
        row = raw["mechanisms"][0]["facts"][0]
        row["detail"] = "untrusted additional rule"
        self.assertEqual(expected, project(raw))
        self.assertIsNone(mechanics_patch.diagnose(source(), json.dumps(raw)))
        self.assertIn("untrusted", row["detail"])
        for change in (dict(detail=7), dict(detail=False), dict(detail=[]), dict(source_refs=[]),
                       dict(source_refs=[dict(row["source_refs"][0], source_id="other")]),
                       dict(source_refs=[dict(row["source_refs"][0], line=2)]), dict(id="draw")):
            with self.subTest(change=change), self.assertRaises(NativeOutcome):
                invalid = fixture()
                invalid["mechanisms"][0]["facts"][0].update({**row, **change})
                project(invalid)

    def test_advisory_receipts_remain_readable_and_failures_recheckable(self):
        old = save_evidence.digest(save_evidence.ADVISORY_RULES)
        self.assertNotEqual(old, save_evidence.rules("mechanics"))
        self.assertTrue(save_evidence.compatible_mechanics(old))
        self.assertTrue(mechanics_revalidation.eligible(dict(kind="mechanics", executor="opencode",
            state="failed", diagnostic="invalid_mechanics_result", result_id=None, last_sent=1, rule_hash=old)))


class ScopedFragments(TestCase):
    def test_whole_and_patch_routes_match_old_citations(self):
        raw = fixture()
        prompt = json.loads(source().prompt("").split("\n", 1)[1])
        number, token, parts = prompt["fragments"][0]
        start, end = parts[1]
        text = prompt["lines"][0][1][start:end]
        self.assertEqual(text, "恢复能量")
        row = raw["mechanisms"][1]["facts"][1]
        old = project(raw)
        row["source_refs"] = [dict(line=number, ref=token, part=2)]
        self.assertEqual(old, project(raw))
        wrong = dict(row["source_refs"][0], line=2)
        for refs in ([wrong], [dict(wrong, line=True)], [dict(wrong, line=1,part=True)], [dict(wrong, ref="x")],
                     row["source_refs"] * 2, [*row["source_refs"], dict(line=number,
                        source_id=source().source_id, quote=text)]):
            with self.subTest(refs=refs), self.assertRaises(NativeOutcome):
                row["source_refs"] = refs
                project(raw)
        plan = mechanics_patch.diagnose(source(), json.dumps(raw))
        data = json.loads(mechanics_patch.prompt(source(), dict(patch=plan, errors=["x"])).split("\n",1)[1])
        self.assertIn([number,token,parts], data["fragments"])
        row["source_refs"] = [dict(line=number, ref=token, part=2)]
        fixed = mechanics_patch.merge(source(),plan,json.dumps(dict(facts=[row],quantities=[])))
        self.assertEqual(project(json.loads(fixed)), old)

    def test_not_portable_or_ambiguous(self):
        from dataclasses import replace
        from workbench.mechanics_fragments import Citations
        doc = source()
        n, token, _ = json.loads(doc.prompt("").split("\n",1)[1])["fragments"][0]
        ref = dict(line=n, ref=token)
        for other in (replace(doc, revision=7),replace(doc, source_id="a"*63+"5"),source(doc.document.text+"!")):
            with self.assertRaises(KeyError):
                Citations(other,list(other.lines()),{n}).resolve(ref)
        with self.assertRaises(KeyError):
            Citations(doc,list(doc.lines()),set()).resolve(ref)
        self.assertEqual(json.loads(source("abc;abc").prompt("").split("\n",1)[1])["fragments"][0][2], [])
        full = Citations(doc,list(doc.lines()),{n}).resolve(ref)
        self.assertEqual(full["excerpt"], doc.document.text.splitlines()[0])
