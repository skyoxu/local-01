"""AD-10, ADR-0031/34/35. Explicit new extraction is never an automatic retry."""
import json
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from workbench import execution_runs, evidence_runtime, opencode_readback, opencode_receipts
from workbench.mechanism_repeat import incomplete
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.tests.evidence_service import EvidenceService
from workbench.tests.pillar_fixtures import insufficient
from workbench.tests.test_mechanics import GDD, native_result


def timeout(work):
    opencode_receipts.prepare(work, "GDD", set(), None)
    work.before_send(running=True)
    opencode_receipts.record(work, "original", set(), None)
    raise NativeOutcome("paused", "outcome_unknown")


class Repeat(EvidenceService, TestCase):
    def respond(self, work, _):
        work.transition("session_ready", session_id="ses_" + work.task["task_id"])
        if work.mechanics:
            self.sent.append(work.mechanics.source_id)
            if len(self.sent) == 1:
                timeout(work)
            result = native_result(self.sent[-1])
        else:
            result = insufficient()
        work.before_send(running=True)
        return {"text":json.dumps(result)}

    def setup_pause(self):
        self.save(GDD)
        self.original = self.wait_for(lambda j: j[1]["state"] == "unknown")[1]
        self.request = dict(self.scope, task_id=self.original["task_id"], operation_id=self.original["operation_id"],
                            generation=0, action="reconcile")
        self.fields = {k:self.original[k] for k in ("event_id","version_id","source_id","attempt")}
        self.body = {**self.request, **self.fields, "confirm_new_extraction":True}
        del self.body["action"]

    def test_verified_timeout_fresh_attempt_and_old_receipt(self):
        self.setup_pause()
        with patch.object(opencode_readback, "_read", return_value=opencode_readback._INCOMPLETE):
            check = self.api.request("POST", execution_runs.CONTROL_ROUTE, self.request)
            self.assertEqual(check["new_extraction"], self.fields)
            self.assertEqual(len(self.sent), 1)
            for mismatch in ({"attempt":2}, {"version_id":"x"}, {"task_id":"a"*32}, {"generation":1},
                             {"confirm_new_extraction":False}):
                with self.assertRaises(ProjectError):
                    self.api.request("POST", evidence_runtime.RETRY, {**self.body, **mismatch})
            self.assertEqual(len(self.sent),1)
            result = self.api.request("POST", evidence_runtime.RETRY, self.body)
            new = result["task"]["task_id"]
            self.assertNotEqual(new,self.original["task_id"])
            with self.assertRaises(ProjectError):
                self.api.request("POST", evidence_runtime.RETRY, self.body)
            with self.assertRaises(ProjectError):
                self.api.request("POST", execution_runs.CONTROL_ROUTE, self.request)
        jobs = self.wait_for(lambda j: len(j)==3 and all(i["state"]=="completed" for i in j))
        self.assertEqual(self.sent,[self.original["source_id"]]*2)
        self.assertEqual((jobs[1]["task_id"],jobs[1]["attempt"],jobs[1]["dispatches"]),(new,2,2))
        self.assertTrue(self.report(jobs[1])["save_evidence"]["mechanics"])
        old = self.api.request("POST","/api/projects/execution/events",dict(self.scope,task_id=self.original["task_id"],cursor=0))
        self.assertEqual(old["task"]["diagnostic"],"outcome_unknown")

    def test_no_offer_if_readback_not_verified(self):
        self.setup_pause()
        with patch.object(opencode_readback, "_read", return_value=None):
            with self.assertRaises(ProjectError):
                self.api.request("POST", evidence_runtime.RETRY, self.body)
        self.assertEqual(len(self.sent),1)

    def test_late_result_wins(self):
        self.setup_pause()
        answer = {"text":json.dumps(native_result(self.sent[-1]))}
        with patch.object(opencode_readback, "_read", return_value=answer):
            response=self.api.request("POST",evidence_runtime.RETRY,self.body)
        self.assertTrue(response["recovered"])
        self.assertEqual(response["task"]["task_id"],self.original["task_id"])
        self.assertEqual(len(self.sent),1)

    def test_verified_single_turn_only(self):
        ack = opencode_receipts.Acknowledged("original",sha256(b"GDD").hexdigest())
        user = dict(id="original", type="user", text="GDD")
        assistant = dict(id="a", type="assistant", parentID="original", finish=None)
        self.assertTrue(incomplete([assistant,user],set(),ack,"one"))
        for change in (dict(finish="stop"),dict(parentID="other"),dict(sessionID="two"),dict(type="idle")):
            self.assertFalse(incomplete([{**assistant,**change},user],set(),ack,"one"))
        self.assertFalse(incomplete([assistant,user],{"missing"},ack,"one"))
        self.assertFalse(incomplete([assistant,user,user],set(),ack,"one"))
        self.assertFalse(incomplete([assistant,user],set(),None,"one"))
