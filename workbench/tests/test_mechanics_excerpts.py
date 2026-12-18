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
