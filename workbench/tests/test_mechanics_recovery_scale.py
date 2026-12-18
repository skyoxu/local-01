"""ADR-0047. Reproduce the 227-row correction failure without any author's data."""
import json
from unittest import TestCase

from workbench.tests.evidence_service import EvidenceService
from workbench.tests.pillar_fixtures import insufficient
from workbench.tests.test_mechanics_feedback import TEXT, fixture


class CorrectionAtScale(EvidenceService, TestCase):
    def respond(self, work, _):
        work.transition("session_ready", session_id="ses_"+work.task["task_id"])
        work.before_send(running=True)
        if work.pillars:
            self.sent.append("review")
            return {"text": json.dumps(insufficient())}
        source = work.mechanics.source_id
        raw = fixture()
        for group in raw["mechanisms"]:
            for fact in group["facts"]:
                fact["source_refs"][0]["source_id"] = source
        draw = raw["mechanisms"][0]["facts"][1]
        if "facts" in work.output_schema["properties"]:
            self.sent.append("patch")
            instructions = json.loads(work.model_prompt.split("\n", 1)[1])
            self.assertEqual(set(instructions["issues"]), {"draw"})
            draw["detail"] = "EXTRA_TEXT_MUST_NOT_BE_PUBLISHED"
            return {"text": json.dumps(dict(facts=[draw], quantities=[]))}
        self.sent.append("initial")
        draw["depends_on"] = ["draw"]
        for n in range(220):
            group = raw["mechanisms"][n % 2]
            group["facts"].append(dict(id="scope"+str(n), kind="scope", status="explicit",
                detail=None, quantity_id=None, depends_on=[],
                source_refs=[dict(source_id=source, line=n+3, quote="Rule scope "+str(n))]))
        return {"text": json.dumps(raw)}

    def test_only_one_repair_preserves_226_other_facts(self):
        self.save(TEXT+"\n"+"\n".join("Rule scope "+str(n) for n in range(220)))
        jobs = self.wait_for(lambda j: len(j)==3 and all(i["state"]=="completed" for i in j))
        self.assertEqual(jobs[1]["dispatches"], 2)
        report = self.report(jobs[1])["save_evidence"]
        result = report["mechanics"]
        self.assertEqual(result["verified_fact_count"], 227)
        facts = {f["id"]: f for m in result["mechanisms"] for f in m["facts"]}
        self.assertEqual(facts["draw"]["depends_on"], ["tick"])
        for n in range(220):
            ref, = facts["scope"+str(n)]["sources"]
            self.assertEqual((ref["line"], ref["excerpt"]), (n+3, "Rule scope "+str(n)))
        self.assertNotIn("EXTRA_TEXT_MUST_NOT_BE_PUBLISHED", json.dumps(report))
        self.assertEqual(self.sent, ["initial","patch","review"])


class OversizedExtraction(EvidenceService, TestCase):
    """ADR-0047. Serialized lines can exceed the request limit even for a small file."""

    def respond(self, work, _):
        self.sent.append("unexpected")
        raise AssertionError("An oversized extraction reached the adapter.")

    def oversized_job(self):
        text = "# Test\n" + "- wait\n"*8800
        self.assertLess(len(text.encode()), 64*1024)
        from unittest.mock import patch
        from workbench.mechanics_segments import too_large
        # Force the registration failure independently of the new segment planner.
        with patch("workbench.mechanics_segments.validate", side_effect=too_large()):
            self.save(text)
            jobs = self.wait_for(lambda rows: len(rows) >= 2 and rows[1]["state"] == "failed")
        job = self.report(jobs[1])["save_evidence"]["jobs"][1]
        self.assertEqual((job["diagnostic"],job["dispatches"],job["task_id"]),
                         ("mechanics_input_too_large",0,None))
        return job

    def test_reject_unchanged_retry_without_another_attempt(self):
        from workbench.paths import ProjectError
        job = self.oversized_job()
        self.assertFalse(job["retry"])
        with self.assertRaises(ProjectError) as stopped:
            self.retry(job)
        self.assertEqual(stopped.exception.code, "operation_conflict")
        again = self.report(job)["save_evidence"]["jobs"][1]
        self.assertEqual(again["attempt"],job["attempt"])
        self.assertEqual(again["dispatches"],0)
        self.assertEqual(self.sent,[])
