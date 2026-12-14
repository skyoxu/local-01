"""Verify the E05.1 combination through the normal Windows review CLI (ADR-0011, ADR-0032)."""

from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
import unittest
from unittest.mock import patch

from workbench.design_projection import _result_id, gds_evidence_sources
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.gds_sources import select_design_input
from workbench.handoff_review import ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.projects import DATABASE
from workbench.tests import pillar_fixtures, pillar_receipts
from workbench.tests.gds_publication_fixture import link_brief, publish_brief
from workbench.tests.test_handoff_review import HandoffReviewFixture, NAME


RULES = (
    "[Map](assets/map.png)\r\n"
    "G2: not applicable - No shared values.\r\n"
    "G3: not applicable - No ordered branches.\r\n"
    "G4: not applicable - No compound calculations.\r\n"
)
DIRECTION = "## 视觉方向\r\n青灰浓雾中用橙色灯带标记安全航线。\r\n## 交互反馈\r\n确认时显示实际盐币扣款。\r\n"
UX = (("DESIGN.md", "# Visual Direction\nShow the route in amber.\n"),
      ("EXPERIENCE.md", "# Interaction\nConfirm the route to see the cost.\n"))


def extraction(source_id, *, pending=False):
    def fact(identity, kind, line, quote):
        return {"id": identity, "kind": kind, "status": "explicit", "detail": None,
                "quantity_id": None, "depends_on": [],
                "source_refs": [{"source_id": source_id, "line": line, "quote": quote}]}

    flip = [fact("pay", "trigger", 12, "先支付盐币并翻牌"),
            fact("reveal", "result", 12, "翻牌后才揭示本次代价")]
    if pending:
        flip.append({"id": "overflow", "kind": "exception", "status": "open", "detail": "Can payment be reversed?",
                     "quantity_id": None, "depends_on": ["pay"], "source_refs": []})
        flip.append({**fact("guess", "condition", 12, "先支付盐币"), "status": "inferred",
                     "detail": "Payment may begin at the pier."})
    return {"mechanisms": [
        {"id": "flip", "title": "Flip a card", "facts": flip},
        {"id": "clue", "title": "Collect a clue", "facts": [
            fact("route", "trigger", 14, "每次完成航线后"),
            fact("collect", "result", 14, "玩家会收到一条下次可用的线索")]},
    ], "quantities": []}


class HandoffCombinationFixture(HandoffReviewFixture):
    gdd = (pillar_fixtures.GDD + RULES +
           "核心循环：翻牌、选择航线、探索\r\n主要机制：翻牌揭晓代价\r\n目标体验：权衡冒险\r\n" + DIRECTION)

    def setUp(self):
        super().setUp()
        self.index = self.server.project_index()
        pillar_receipts.isolate(self)

    def store_for(self, project):
        return ExecutionStore(self.index, project["name"], project["id"], self.instance.workspace_id,
                              self.server.workspace.record.parent, "fixture-worker")

    def edit(self, text, *, project=None):
        project = project or self.opened
        current = self.index.open(project["name"])["project"]
        source = current["design_inputs"][-1]
        self.index.submit_intake(project["name"], project["id"], IntakeSubmission(
            f'edit-{current["revision"]}', current["revision"], IntakeContent.txt("design.txt", text.encode("utf-8")),
            source["id"],
        ))
        return self.index.open(project["name"])["project"]["design_inputs"][-1]

    def start(self, operation, role, *, project=None, source=None, **options):
        project, source = project or self.opened, source or self.source
        store = self.store_for(project)
        base = self.index.open(project["name"])["project"]["revision"]
        if options.get("workflow_id") == "gds-gdd":
            publish_brief(store, base)
        intent = ExecutionIntent.from_payload(
            {"name": project["name"], "project_id": project["id"], "operation_id": operation,
             "base_revision": base, "source_id": source["id"], **options},
            resume=False, mechanics=role == "mechanics", pillars=role == "pillars",
        )
        task, _ = store.register(intent)
        return store, store.transition(task, "running", session_id="fixture-" + operation)

    def save_mechanics(self, operation="mechanics", *, source=None, project=None, pending=False):
        source = source or self.source
        store, task = self.start(operation, "mechanics", project=project, source=source)
        result = store.load_mechanics(task).project(task, json.dumps(extraction(source["id"], pending=pending)))
        store.complete(task, result)
        return result

    def save_pillars(self, operation="pillars", *, source=None, raw=None):
        return pillar_receipts.publish(self, source or self.source, raw)

    def dispose(self, task, result, aspect, finding, *, choice="reject", suffix="", **details):
        source = result["source"]
        return self.store_for(self.opened).dispose_pillar({
            "name": NAME, "project_id": self.opened["id"], "task_id": task["task_id"], "result_id": result["result_id"],
            "operation_id": f'{task["operation_id"]}-{aspect}{suffix}', "finding_id": finding["id"],
            "source_id": source["source_id"], "source_revision": source["revision"], "source_sha256": source["sha256"],
            "choice": choice, "reason": "Explicit creator choice in the deterministic fixture.", **details,
        })

    def resolve_pillars(self, task, result):
        for aspect, report in result["pillar_review"]["aspects"].items():
            for finding in report["findings"]:
                if aspect == "mechanic_fit":
                    self.dispose(task, result, aspect, finding, choice="retain_tension",
                                 tension_scope="Preserve discovery on the first tutorial flip.")
                else:
                    self.dispose(task, result, aspect, finding)

    def save_ux(self, operation="ux", *, source=None, late=False):
        source = source or self.source
        link_brief(self.store_for(self.opened), source)
        self.index.set_executor(NAME, self.opened["id"], "codex")
        store, task = self.start(operation, "ux", source=source, workflow_id="gds-ux", prompt="Synthetic UX counterpart.")
        with self.index.project_observation(NAME, self.opened["id"]) as (db, _, _, identity):
            originals = select_design_input(db, identity, source["revision"], source["id"], self.instance.workspace_id)
        refs = gds_evidence_sources(task, originals, None)
        result = {
            "result_id": _result_id(task), "base_revision": source["revision"], "source_contract": 1,
            "workflow_step": "SKILL.md", "records": [], "record_count": 0,
            "selected_source": {"id": source["id"], "files": [
                {key: ref[key] for key in ("source_id", "name", "sha256")} for ref in refs]},
            "invocation": {"entry_point": "local01-gds-adapter", "executor": "codex", "workflow": "gds-ux",
                           "proof": "codex_native_rollout", "skill_sha256": "a" * 64},
        }
        if late:
            self.cli("chat", NAME, "A new project note while this UX pair is pending.")
        store.complete(task, result, UX)
        return result["result_id"]

    def selection(self, mechanics, pillars, *mechanic_ids, ux=None):
        options = ("--mechanics-result-id", mechanics["result_id"], "--pillar-result-id", pillars["result_id"])
        options += tuple(value for identity in mechanic_ids for value in ("--mechanic-id", identity))
        return options + (("--ux-result-id", ux) if ux is not None else ())

    @staticmethod
    def blockers(report):
        return report["combination"]["blockers"]


class HandoffCombinationTests(HandoffCombinationFixture, unittest.TestCase):
    def test_reopen_exact_selected_combination_with_creator_receipt_history(self):
        checked = self.selected("local01-check-gdd", "--operation-id", "rules")
        self.assertEqual([item["status"] for item in checked["layers"].values()],
                         ["pass", "not_applicable", "not_applicable", "not_applicable"])
        mechanics = self.save_mechanics()
        alternative = self.save_mechanics("alternate", pending=True)
        task, pillars = self.save_pillars()
        _, alternative_pillars = self.save_pillars("alternate-pillars")
        aspect = "proposed_rewrite"
        finding, = pillars["pillar_review"]["aspects"][aspect]["findings"]
        earlier = self.dispose(task, pillars, aspect, finding, choice="modify", wording="Reveal an estimated cost first.",
                               suffix="-earlier")
        self.resolve_pillars(task, pillars)
        database = self.project / DATABASE
        before = database.read_bytes()
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            choices = self.selected("review")["combination"]
            selected = self.selected("review", *self.selection(mechanics, pillars, "clue", "flip"))
            self.assertEqual(selected, self.selected("review", *self.selection(mechanics, pillars, "clue", "flip")))
        self.assertEqual(before, database.read_bytes())
        self.assertFalse(choices["ready_for_review"])
        self.assertIsNone(choices["mechanics"])
        self.assertIsNone(choices["pillars"])
        self.assertEqual([item["result_id"] for item in choices["choices"]["mechanics"]],
                         [mechanics["result_id"], alternative["result_id"]])
        self.assertEqual([item["result_id"] for item in choices["choices"]["pillars"]],
                         [pillars["result_id"], alternative_pillars["result_id"]])
        combined = selected["combination"]
        self.assertTrue(combined["ready_for_review"], combined["blockers"])
        self.assertEqual([item["id"] for item in combined["mechanics"]["mechanisms"]], ["clue", "flip"])
        for item in combined["mechanics"]["mechanisms"]:
            self.assertEqual(item["scope"], {"kind": "selected_gdd", "source": selected["source"], "citations": []})
            for fact in item["facts"]:
                for ref in fact["sources"]:
                    self.assertEqual(ref["excerpt"], self.gdd[ref["start"]:ref["end"]])
                    self.assertEqual(ref["sha256"], selected["source"]["sha256"])
        dispositions = combined["pillars"]
        self.assertEqual(dispositions["dispositions"][0], earlier)
        self.assertEqual(dispositions["latest_dispositions"][finding["id"]]["choice"], "reject")
        tension = next(item for item in dispositions["dispositions"] if item["choice"] == "retain_tension")
        self.assertEqual(tension["after"]["tension_scope"], "Preserve discovery on the first tutorial flip.")
        for refs in combined["direction"]["gdd"].values():
            self.assertTrue(refs)
            for ref in refs:
                self.assertEqual((ref["excerpt"], ref["sha256"]),
                                 (self.gdd[ref["start"]:ref["end"]], selected["source"]["sha256"]))

    def test_rules_and_unresolved_facts_block_but_unhandled_pillars_do_not(self):
        database = self.project / DATABASE
        before = database.read_bytes()
        initial = self.selected("review")
        self.assertEqual({b["layer"] for b in self.blockers(initial) if b["code"] == "rule_evidence_required"},
                         {"G1", "G2", "G3", "G4"})
        self.assertEqual(before, database.read_bytes())
        with self.index.project_observation(NAME) as (db, *_):
            self.assertIsNone(db.execute("SELECT name FROM sqlite_schema WHERE name='executor_task'").fetchone())
        self.selected("local01-check-gdd", "--operation-id", "rules")
        self.assertEqual({b["code"] for b in self.blockers(self.selected("review"))},
                         {"mechanics_result_required", "pillar_review_required"})

        mechanics = self.save_mechanics(pending=True)
        raw = pillar_fixtures.fixture_result(mechanic_quote="先支付盐币并翻牌")
        raw["whole_set_coverage"] = {"outcome": "insufficient", "reason": "Premise coverage is unresolved.", "findings": []}
        _, pillars = self.save_pillars(raw=raw)
        no_mechanic = self.selected("review", *self.selection(mechanics, pillars))
        self.assertIn("mechanics_required", {b["code"] for b in self.blockers(no_mechanic)})
        selected = self.selected("review", *self.selection(mechanics, pillars, "flip"))
        blockers = self.blockers(selected)
        self.assertEqual({b["status"] for b in blockers if b["code"] == "mechanic_fact_pending"}, {"open", "inferred"})
        self.assertEqual({b["code"] for b in blockers}, {"mechanic_fact_pending"})
        optional = self.selected("review", *self.selection(mechanics, pillars, "clue"))
        self.assertTrue(optional["combination"]["ready_for_review"], self.blockers(optional))
        self.assertEqual(self.blockers(optional), [])
        self.assertFalse(optional["combination"]["pillars"]["dispositions"])
        mechanism, = selected["combination"]["mechanics"]["mechanisms"]
        self.assertEqual([item["id"] for item in mechanism["facts"]], ["pay", "reveal"])
        self.assertTrue(all("sources" not in item for item in mechanism["pending_facts"]))

    def test_rules_reject_stale_required_evidence_and_exclusions_without_a_reason(self):
        self.selected("local01-check-gdd", "--operation-id", "rules")
        mechanics = self.save_mechanics()
        task, pillars = self.save_pillars()
        self.resolve_pillars(task, pillars)
        (self.project / "assets" / "map.png").write_bytes(b"Changed")
        report = self.selected("review", *self.selection(mechanics, pillars, "flip"))
        self.assertEqual([(b["layer"], b["status"]) for b in self.blockers(report)], [("G1", "stale")])
        self.source = self.edit(self.gdd.replace("G3: not applicable - No ordered branches.", "G3: not applicable."))
        self.selected("local01-check-gdd", "--operation-id", "changed-rules")
        report = self.selected("review")
        self.assertEqual([(b["layer"], b["status"]) for b in self.blockers(report) if b["code"] == "rule_evidence_required"],
                         [("G3", "pending")])

    def test_optional_native_pair_supplements_exact_direction_only_when_selected(self):
        self.source = self.edit(self.gdd.removesuffix(DIRECTION))
        self.selected("local01-check-gdd", "--operation-id", "rules")
        mechanics = self.save_mechanics()
        task, pillars = self.save_pillars()
        self.resolve_pillars(task, pillars)
        exact = self.save_ux(source=self.source)
        late = self.save_ux("late-ux", source=self.source, late=True)
        read = self.selected("review", *self.selection(mechanics, pillars, "flip"))
        self.assertEqual([b["code"] for b in self.blockers(read)], ["visual_evidence_required", "interaction_evidence_required"])
        self.assertEqual([item["result_id"] for item in read["combination"]["choices"]["ux"]], [exact])
        report = self.selected("review", *self.selection(mechanics, pillars, "flip", ux=exact))
        self.assertTrue(report["combination"]["ready_for_review"], self.blockers(report))
        pair = report["combination"]["direction"]["ux"]
        self.assertEqual(pair["result_id"], exact)
        for artifact, (name, text) in zip(pair["artifacts"], UX):
            ref, = artifact["excerpts"]
            self.assertEqual((artifact["name"], artifact["sha256"]), (name, sha256(text.encode()).hexdigest()))
            self.assertEqual((ref["source_id"], ref["excerpt"]), (artifact["id"], text[ref["start"]:ref["end"]]))
        self.assertEqual(self.selected("review", "--ux-result-id", late, expected_exit=1)["error"]["code"],
                         "review_evidence_mismatch")

    def test_foreign_missing_and_duplicate_selections_are_rejected(self):
        mechanics = self.save_mechanics()
        other = self.cli("create", "Tower")["project"]
        submission = IntakeSubmission("gdd", 0, IntakeContent.txt("tower.txt", self.gdd.encode("utf-8")))
        self.index.submit_intake(other["name"], other["id"], submission)
        other_source, = self.index.open(other["name"])["project"]["design_inputs"]
        foreign = self.save_mechanics(project=other, source=other_source)
        for options, code in (
            (("--mechanics-result-id", foreign["result_id"]), "review_evidence_mismatch"),
            (("--mechanics-result-id", mechanics["result_id"], "--mechanic-id", "wrong"), "review_evidence_mismatch"),
            (("--mechanics-result-id", mechanics["result_id"], "--mechanic-id", "flip", "--mechanic-id", "flip"),
             "invalid_review_selection"),
            (("--mechanics-result-id", mechanics["result_id"], "--mechanics-result-id", foreign["result_id"]),
             "invalid_review_selection"),
            (("--mechanic-id", "flip"), "invalid_review_selection"),
        ):
            with self.subTest(options=options):
                report = self.selected("review", *options, expected_exit=1)
                self.assertEqual(set(report), {"error"})
                self.assertEqual(report["error"]["code"], code)
        with closing(HTTPConnection("127.0.0.1", self.instance.port, timeout=3)) as connection:
            body = json.dumps({"name": NAME, "source_id": self.source["id"], "source_revision": self.source["revision"]})
            body = body[:-1] + ', "mechanics_result_id": null, "mechanics_result_id": null}'
            connection.request("POST", ROUTE, body, {"Content-Type": "application/json",
                                                       "Authorization": f"Bearer {self.instance.token}"})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 400)
                self.assertEqual(json.load(response)["error"]["code"], "invalid_request")
        with self.index.project_transaction(NAME, self.opened["id"]) as (db, _):
            db.execute("DELETE FROM executor_mechanics")
        self.assertEqual(self.selected("review")["combination"]["choices"]["mechanics"], [])
        self.assertEqual(self.selected("review", "--mechanics-result-id", mechanics["result_id"],
                                       expected_exit=1)["error"]["code"], "review_evidence_mismatch")

    def test_carried_mechanics_revalidates_on_exact_edit_and_obsolete_pillar_is_rejected(self):
        self.selected("local01-check-gdd", "--operation-id", "rules")
        mechanics = self.save_mechanics()
        _, previous = self.save_pillars()
        origin = self.source
        edited = self.gdd.replace("# 𠮷雾港", "# 𠮷雾港 revision")
        self.source = self.edit(edited)
        chosen = self.selected("review", "--mechanics-result-id", mechanics["result_id"], "--mechanic-id", "clue")
        self.assertEqual([b["code"] for b in self.blockers(chosen)], ["pillar_review_required"])
        revised = self.save_mechanics("current-mechanics")
        _, pillars = self.save_pillars("current-pillars", source=self.source)
        exact = self.selected("review", *self.selection(revised, pillars, "clue"))
        self.assertTrue(exact["combination"]["ready_for_review"], self.blockers(exact))
        wrong = self.selected("review", *self.selection(mechanics, pillars, "clue"))
        self.assertEqual([b["code"] for b in self.blockers(wrong)], ["pillar_revision_mismatch"])
        self.assertEqual(chosen["rule_evidence"]["receipt"]["kind"], "carried")
        current = chosen["combination"]["mechanics"]
        self.assertEqual((current["origin_source"]["source_id"], current["source"]["source_id"]),
                         (origin["id"], self.source["id"]))
        self.assertNotEqual(current["source"]["sha256"], current["origin_source"]["sha256"])
        for fact in current["mechanisms"][0]["facts"]:
            for ref in fact["sources"]:
                self.assertEqual((ref["excerpt"], ref["sha256"]),
                                 (edited[ref["start"]:ref["end"]], chosen["source"]["sha256"]))
        error = self.selected("review", "--pillar-result-id", previous["result_id"], expected_exit=1)
        self.assertEqual(error["error"]["code"], "review_evidence_mismatch")

    def test_applicable_layer_counts_with_its_current_rule_table(self):
        table = ("## DBT\r\n| ID | Scope | Role | Value | Unit |\r\n| --- | --- | --- | --- | --- |\r\n"
                 "| fare | harbor | authority | 2 | coins |\r\n| fare | harbor | consumer | 2 | coins |\r\n")
        self.source = self.edit(self.gdd.replace("G2: not applicable - No shared values.", "G2: applicable") + table)
        self.selected("local01-check-gdd", "--operation-id", "applicable-rules")
        mechanics = self.save_mechanics()
        task, pillars = self.save_pillars()
        self.resolve_pillars(task, pillars)
        chosen = self.selected("review", *self.selection(mechanics, pillars, "flip"))
        self.assertTrue(chosen["combination"]["ready_for_review"], self.blockers(chosen))
        layer = chosen["rule_evidence"]["layers"]["G2"]
        self.assertEqual((layer["applicability"], layer["status"]), ("applicable", "pass"))
        self.assertTrue(any(finding["sources"] for finding in layer["findings"]))

    def test_focused_mechanics_supersedes_old_result_and_keeps_exact_scope(self):
        table = ("\r\n## Mode rules\r\n| Row | Condition | Single Result |\r\n| --- | --- | --- |\r\n"
                 "| M1 | TITLE, Start is selected, and RT-NAV N4 | Execute RT-INIT |\r\n")
        text = self.gdd + table
        self.source = self.edit(text)
        line = len(text.splitlines())

        def row_result(effect):
            facts = []
            for identity, kind, quotes in (("input", "trigger", ("RT-NAV N4",)),
                                           ("state", "condition", ("TITLE", "Start is selected")),
                                           ("effect", "result", (effect,))):
                facts.append({"id": identity, "kind": kind, "status": "explicit", "detail": None,
                              "depends_on": [], "quantity_id": None, "source_refs": [
                                  {"source_id": self.source["id"], "line": line, "quote": quote} for quote in quotes]})
            return {"mechanisms": [{"id": "M1", "title": "Start", "facts": facts}], "quantities": []}

        store, original = self.start("focused", "mechanics", focus="M1")
        first = store.load_mechanics(original).project(original, json.dumps(row_result("Execute RT-INIT")), "M1")
        store.complete(original, first)
        chosen = self.selected("review", "--mechanics-result-id", first["result_id"], "--mechanic-id", "M1")
        scope = chosen["combination"]["mechanics"]["mechanisms"][0]["scope"]
        self.assertEqual((scope["kind"], scope["row_id"], scope["line"]), ("table_row", "M1", line))

        effect = "Execute RT-INIT and announce startup"
        self.source = self.edit(text.replace("Execute RT-INIT", effect))
        store, successor = self.start("focused-recheck", "mechanics", review_task_id=original["task_id"])
        reviewed = store.load_mechanics(successor).project(successor, json.dumps(row_result(effect)))
        store.complete(successor, reviewed)
        choices = self.selected("review")["combination"]["choices"]["mechanics"]
        self.assertEqual([result["result_id"] for result in choices], [reviewed["result_id"]])
        error = self.selected("review", "--mechanics-result-id", first["result_id"], expected_exit=1)
        self.assertEqual(error["error"]["code"], "review_evidence_mismatch")
