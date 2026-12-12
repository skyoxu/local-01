"""Cover E03.2 evidence identity, review outcomes, and isolation (ADR-0011, AD-1, AD-4)."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import uuid4

from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.execution_runtime import ExecutionRuntime, NativeTask
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.pillars import PILLAR_ROLE, PILLAR_SCHEMA
from workbench.projects import ProjectIndex
from workbench.tests.pillar_fixtures import CURIOSITY, GDD, MECHANIC, MECHANIC_SUPPORT, PILLAR, fixture_result


FIXTURES = Path(__file__).resolve().parents[2] / "logs" / "local01" / "verification"


class PillarReviewTests(unittest.TestCase):
    def setUp(self):
        FIXTURES.mkdir(parents=True, exist_ok=True)
        root = Path(self.enterContext(TemporaryDirectory(dir=FIXTURES, prefix="pillars-test-")))
        private = root / "private"
        private.mkdir()
        self.workspace = SimpleNamespace(id=uuid4().hex, record=private / "service.json")
        self.index = ProjectIndex(root / "projects", self.workspace.id)
        self.owner = self.make_project("Harbor")
        self.other = self.make_project("Clock")
        self.source = self.opened(self.owner)["design_inputs"][0]["id"]
        self.store = self.store_for(self.owner)

    def make_project(self, name):
        project = self.index.create(name)["project"]
        owner = {"name": name, "project_id": project["id"]}
        self.import_gdd(owner, GDD, 0)
        return owner

    def import_gdd(self, owner, text, base):
        record = IntakeSubmission("gdd-" + str(base), base, IntakeContent.txt("design.txt", text.encode("utf-8")))
        return self.index.submit_intake(owner["name"], owner["project_id"], record)

    def store_for(self, owner):
        return ExecutionStore(self.index, owner["name"], owner["project_id"], self.workspace.id,
                              self.workspace.record.parent, "worker")

    def opened(self, owner):
        return self.index.open(owner["name"])["project"]

    def intent(self, **changes):
        body = {**self.owner, "base_revision": 1, "source_id": self.source, "operation_id": "review", **changes}
        return ExecutionIntent.from_payload(body, resume=False, pillars=True)

    def complete(self, queued, raw=None):
        task = self.store.transition(queued, "running", session_id="native")
        source = self.store.load_pillars(task)
        result = source.project(task, json.dumps(fixture_result() if raw is None else raw))
        self.store.complete(task, result)
        return self.history(task)["history"][0]

    def history(self, task):
        return self.store.parent_history({**self.owner, "task_id": task["task_id"]})

    def test_native_role_uses_only_the_selected_original_and_validates_six_outcomes(self):
        owner = self.owner
        self.index.set_executor(owner["name"], owner["project_id"], "codex")
        self.index.submit_intake(owner["name"], owner["project_id"],
                                 IntakeSubmission("chat", 1, IntakeContent.chat("UNRELATED CHAT")))
        observed = []

        def adapter(work, directory):
            observed.append((work.task["role"], work.model_prompt, work.output_schema, work.workflow))
            work.transition("running", session_id="fixture-native")
            return {"text": json.dumps(fixture_result())}

        runtime = ExecutionRuntime(self.workspace, "worker", {"codex": adapter})
        self.addCleanup(runtime.close)
        task, _ = self.store.register(self.intent(base_revision=2))
        runtime._execute(NativeTask(self.store, task, "", runtime.stop))
        role, prompt, schema, workflow = observed[0]
        self.assertEqual((role, schema, workflow), (PILLAR_ROLE, PILLAR_SCHEMA, None))
        self.assertIn("7 [pillar:6]: " + PILLAR, prompt)
        self.assertIn("12 [mechanic:11]: " + MECHANIC, prompt)
        self.assertNotIn("UNRELATED CHAT", prompt)
        response = self.history(task)
        self.assertEqual(response["status"], "completed")
        result = response["history"][0]
        self.assertEqual(result["record_count"], 6)
        self.assertTrue(result["current_revision"])
        fit = result["pillar_review"]["aspects"]["mechanic_fit"]["findings"][0]
        self.assertEqual([ref["excerpt"] for ref in fit["sources"]], [PILLAR, MECHANIC])
        for ref in fit["sources"]:
            self.assertEqual(GDD[ref["start"]:ref["end"]], ref["excerpt"])
            self.assertEqual(ref["sha256"], result["source"]["sha256"])
        self.assertEqual(result["pillar_review"]["design_test"]["finding_id"], fit["id"])

    def test_insufficient_fit_keeps_empty_exact_evidence(self):
        raw = fixture_result()
        raw["mechanic_fit"] = {"outcome": "insufficient", "reason": "No eligible mechanism.", "findings": []}
        raw["design_test"] = None
        task, _ = self.store.register(self.intent())
        view = self.complete(task, raw)
        self.assertEqual(view["pillar_review"]["aspects"]["mechanic_fit"]["findings"], [])
        self.assertIsNone(view["pillar_review"]["design_test"])

    def test_historical_late_result_and_foreign_id_stay_scoped(self):
        task, _ = self.store.register(self.intent())
        replay, registered = self.store.register(self.intent())
        self.assertFalse(registered)
        self.assertEqual(replay, task)
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            self.store.register(self.intent(source_id=self.opened(self.other)["design_inputs"][0]["id"]))
        with self.assertRaisesRegex(ProjectError, "current GDD"):
            self.store.register(self.intent(operation_id="foreign", source_id=self.opened(self.other)["design_inputs"][0]["id"]))
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            self.store_for(self.other).parent_history({**self.other, "task_id": task["task_id"]})
        self.import_gdd(self.owner, GDD.replace("先支付", "可撤回支付"), 1)
        old = self.complete(task)
        self.assertEqual((old["source"]["source_id"], old["evidence_status"]), (self.source, "historical"))
        with self.assertRaisesRegex(ProjectError, "current GDD"):
            self.store.register(self.intent(operation_id="stale", base_revision=2))

    def test_requires_running_status_and_verified_native_session(self):
        task, _ = self.store.register(self.intent())
        source = self.store.load_pillars(task)
        result = source.project(task, json.dumps(fixture_result()))
        with self.assertRaisesRegex(ProjectError, "confirmed native session"):
            self.store.complete(task, result)
        session_ready = self.store.transition(task, "session_ready", session_id="native")
        with self.assertRaisesRegex(ProjectError, "scope has changed"):
            self.store.complete(session_ready, result)
        self.assertEqual(self.history(task)["history"], [])

    def disposition_request(self, task, result, **changes):
        source = result["source"]
        finding = result["pillar_review"]["aspects"]["mechanic_fit"]["findings"][0]
        return {**self.owner, "task_id": task["task_id"], "result_id": result["result_id"],
                "source_id": source["source_id"], "source_revision": source["revision"], "source_sha256": source["sha256"],
                "operation_id": "decision-one", "finding_id": finding["id"], "choice": "retain_tension",
                "reason": "  初次航行保留好奇。\n每次试航后说明代价。  ", "tension_scope": "只限教学的第一次翻牌", **changes}

    def test_creator_dispositions_preserve_original_history_and_verbatim_fields(self):
        task, _ = self.store.register(self.intent())
        result = self.complete(task)
        receipts = []
        initial = self.disposition_request(task, result)
        with ThreadPoolExecutor(3) as workers:
            repeats = list(workers.map(lambda _: self.store.dispose_pillar(initial), range(4)))
        self.assertTrue(all(item == repeats[0] for item in repeats))
        receipts.append(repeats[0])
        self.assertEqual((repeats[0]["origin"], repeats[0]["reason"]), ("creator", initial["reason"]))
        self.assertEqual(repeats[0]["before"], [PILLAR, MECHANIC])
        self.assertEqual(repeats[0]["after"]["tension_scope"], initial["tension_scope"])

        proposal = result["pillar_review"]["aspects"]["proposed_rewrite"]["findings"][0]
        for choice, wording in (("adopt", None), ("modify", "  结算之前显示盐币费用。  "), ("reject", None)):
            request = self.disposition_request(task, result, operation_id=choice, choice=choice, tension_scope=None,
                                               finding_id=proposal["id"], wording=wording,
                                               option_id="proposed_wording" if choice == "adopt" else None)
            receipt = self.store.dispose_pillar(request)
            receipts.append(receipt)
            after = proposal["candidate_wording"] if choice == "adopt" else wording
            self.assertEqual(receipt["after"]["wording"], after)
            self.assertEqual(receipt["after"].get("option_id"), request["option_id"])
            self.assertEqual(receipt["original_finding"], {**proposal, "aspect": "proposed_rewrite"})
            self.assertEqual(receipt["source"], result["source"])

        reloaded = self.store_for(self.owner)
        history = reloaded.parent_history({**self.owner, "task_id": task["task_id"]})["history"][0]
        self.assertEqual(history["dispositions"], receipts)
        events = reloaded.read({**self.owner, "task_id": task["task_id"], "cursor": 0})["events"]
        counts = [event["task"]["pillars"]["disposition_count"] for event in events]
        self.assertEqual([count for count in counts if count], [1, 2, 3, 4])
        self.import_gdd(self.owner, GDD.replace("预知代价", "预知总价"), 1)
        old = reloaded.parent_history({**self.owner, "task_id": task["task_id"]})["history"][0]
        self.assertFalse(old["current_revision"])
        self.assertEqual(old["dispositions"], receipts)
        self.assertEqual(reloaded.dispose_pillar(initial), receipts[0])
        with self.assertRaisesRegex(ProjectError, "current pillar review"):
            reloaded.dispose_pillar({**initial, "operation_id": "late"})

    def test_creator_disposition_rejects_unknown_identity_and_invalid_choice_fields(self):
        task, _ = self.store.register(self.intent())
        result = self.complete(task)
        request = self.disposition_request(task, result)
        for wrong in ({"source_sha256": "a" * 64}, {"source_revision": 2},
                      {"finding_id": "invented"}, {"result_id": "f" * 64}, {"source_id": "b" * 64}):
            with self.subTest(wrong=wrong), self.assertRaises(ProjectError):
                self.store.dispose_pillar({**request, **wrong})
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            self.store_for(self.other).dispose_pillar({**request, **self.other})
        for changed in ({"choice": "decide"}, {"reason": "  "}, {"tension_scope": None},
                        {"choice": "modify", "tension_scope": None, "wording": None}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ProjectError, "choice and reason"):
                self.store.dispose_pillar({**request, **changed})
        with self.assertRaisesRegex(ProjectError, "execution fields"):
            self.store.dispose_pillar({**request, "origin": "model"})
        self.store.dispose_pillar(request)
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            self.store.dispose_pillar({**request, "reason": "Different reason."})

    def test_mixed_findings_allow_tension_only_for_the_verified_direction(self):
        queued, _ = self.store.register(self.intent())
        raw = fixture_result()
        fit = raw["mechanic_fit"]
        support = {"reason": "The reward carries clues forward.", "candidate_wording": None, "direction": "supports",
                   "references": [{"kind": "pillar", "line": 10, "quote": CURIOSITY},
                                  {"kind": "mechanic", "line": 14, "quote": MECHANIC_SUPPORT}]}
        fit["findings"].append(support)
        source = self.store.load_pillars(queued)
        with self.assertRaises(NativeOutcome):
            source.project(queued, json.dumps(raw))
        fit["outcome"] = "mixed"
        raw["design_test"].update(finding_index=1, mechanic_reference={"line": 14, "quote": MECHANIC_SUPPORT},
                                  observable_term="线索", first_option="固定提供航线线索",
                                  second_option="在玩家请求后提供帮助",
                                  observable_question="玩家能否在下一航程使用获得的线索？")
        result = self.complete(queued, raw)
        tension, supports = result["pillar_review"]["aspects"]["mechanic_fit"]["findings"]
        self.assertEqual((tension["direction"], supports["direction"]), ("tension", "supports"))
        self.assertEqual(result["pillar_review"]["design_test"]["finding_id"], supports["id"])
        hold = self.disposition_request(queued, result)
        with self.assertRaisesRegex(ProjectError, "documented tension"):
            self.store.dispose_pillar({**hold, "finding_id": supports["id"]})
        self.assertEqual(self.store.dispose_pillar(hold)["finding_id"], tension["id"])

        with self.index.project_transaction(self.owner["name"], self.owner["project_id"]) as (db, _):
            db.execute("UPDATE executor_parent_result SET payload=json_remove(payload, ?)",
                       ('$.pillar_review.aspects.mechanic_fit.findings[0].direction',))
            db.execute("UPDATE pillar_disposition SET request=json_remove(request, '$.option_id')")
        with self.assertRaisesRegex(ProjectError, "documented tension"):
            self.store.dispose_pillar({**hold, "operation_id": "legacy-new"})
        self.assertEqual(self.store.dispose_pillar(hold)["finding_id"], tension["id"])

    def test_adopt_copies_only_the_explicit_option_of_the_selected_finding(self):
        task, _ = self.store.register(self.intent())
        result = self.complete(task)
        body = self.disposition_request(task, result, choice="adopt", tension_scope=None)
        for option in (None, "proposed_wording"):
            with self.subTest(option=option), self.assertRaisesRegex(ProjectError, "saved proposal or design option"):
                self.store.dispose_pillar({**body, "option_id": option})
        request = {**body, "option_id": "second_option"}
        receipt = self.store.dispose_pillar(request)
        design_test = result["pillar_review"]["design_test"]
        self.assertEqual(receipt["after"], {"wording": design_test["second_option"], "option_id": "second_option",
                                            "tension_scope": None})
        self.assertEqual(receipt["before"], [PILLAR, MECHANIC])
        self.assertEqual(self.store.dispose_pillar(request), receipt)
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            self.store.dispose_pillar({**request, "option_id": "first_option"})

    def test_legacy_current_review_allows_replay_and_blocks_all_new_decisions(self):
        task, _ = self.store.register(self.intent())
        result = self.complete(task)
        self.assertTrue(result["can_dispose"])
        initial = self.disposition_request(task, result)
        receipt = self.store.dispose_pillar(initial)
        with self.index.project_transaction(self.owner["name"], self.owner["project_id"]) as (db, _):
            db.execute("UPDATE executor_parent_result SET payload=json_remove(payload, '$.pillar_review.evidence_contract')")
        report = self.history(task)["history"][0]
        self.assertTrue(report["current_revision"])
        self.assertFalse(report["can_dispose"])
        self.assertEqual(report["dispositions"], [receipt])
        self.assertEqual(self.store.dispose_pillar(initial), receipt)
        for choice, fields in (("retain_tension", {"tension_scope": "Only tutorial"}),
                               ("adopt", {"option_id": "first_option"}),
                               ("modify", {"wording": "Choose a different card."}),
                               ("reject", {})):
            with self.subTest(choice=choice), self.assertRaisesRegex(ProjectError, "Run a new pillar review"):
                self.store.dispose_pillar({**initial, "operation_id": choice, "choice": choice,
                                           "tension_scope": None, **fields})
