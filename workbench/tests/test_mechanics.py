"""Exercise E03.1 provenance and project-scoped execution (ADR-0011, AD-1, AD-3, AD-4)."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import uuid4

from workbench.tests.gds_publication_fixture import publish_brief, publish_draft
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.execution_runtime import ExecutionRuntime, NativeTask
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.mechanics import MECHANICS_ROLE, MECHANICS_SCHEMA
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


FIXTURES = Path(__file__).resolve().parents[2] / "logs" / "local01" / "verification"
SOURCE = "a" * 64
GDD = "# 港口\r\n\r\n𠮷按 E 拾取战利品。\r\n\r\n背包最多放 10 件。\r\n\r\n储物格满时显示提示。\r\n\r\n按 M 打开地图。\r\n"
TASK = {"workspace_id": "workspace", "project_id": "project", "task_id": "task",
        "operation_id": "attempt", "base_revision": 2}


def reference(line, quote, source_id):
    return {"source_id": source_id, "line": line, "quote": quote}


def native_result(source_id):
    def fact(identity, kind, n, quote, *, quantity=None, dependencies=()):
        return {"id": identity, "kind": kind, "status": "explicit", "detail": None, "quantity_id": quantity,
                "depends_on": list(dependencies), "source_refs": [reference(n, quote, source_id)]}

    return {
        "mechanisms": [
            {"id": "loot", "title": "拾取", "facts": [
                fact("trigger", "trigger", 3, "按 E"),
                fact("result", "result", 3, "拾取战利品"),
                fact("cap", "constraint", 5, "背包最多放 10 件", quantity="capacity"),
                fact("feedback", "feedback", 7, "储物格满时显示提示", quantity="capacity", dependencies=("cap",)),
                {"id": "overflow", "kind": "exception", "status": "open", "detail": "溢出的战利品怎么处理？",
                 "quantity_id": None, "depends_on": ["feedback"], "source_refs": []},
                {"id": "early", "kind": "condition", "status": "inferred", "detail": "可能需要先到岸边",
                 "quantity_id": None, "depends_on": ["trigger"], "source_refs": [reference(3, "按 E", source_id)]},
            ]},
            {"id": "map", "title": "地图", "facts": [fact("map", "trigger", 9, "按 M 打开地图")]},
        ],
        "quantities": [{"id": "capacity", "label": "背包容量"}],
    }


class MechanicsExecutionTests(unittest.TestCase):
    def setUp(self):
        FIXTURES.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=FIXTURES, prefix="mechanics-unit-")))
        self.workspace = SimpleNamespace(id=uuid4().hex, record=self.root / "private" / "service.json")
        self.workspace.record.parent.mkdir()
        self.index = ProjectIndex(self.root / "projects", self.workspace.id)
        self.harbor = self.index.create("Harbor")["project"]
        self.clock = self.index.create("Clock")["project"]
        self.import_txt(self.harbor, "harbor-source", GDD)
        self.import_txt(self.clock, "clock-source", GDD)
        self.harbor = self.index.open("Harbor")["project"]
        self.clock = self.index.open("Clock")["project"]
        self.source_id = self.harbor["design_inputs"][0]["id"]
        self.store = self.store_for(self.harbor)

    def import_txt(self, project, operation, text, revision=0, name="loot.txt", edit_source_id=None):
        submission = IntakeSubmission(operation, revision, IntakeContent.txt(name, text.encode("utf-8")), edit_source_id)
        return self.index.submit_intake(project["name"], project["id"], submission)

    def store_for(self, project, worker="worker"):
        return ExecutionStore(self.index, project["name"], project["id"], self.workspace.id,
                              self.workspace.record.parent, worker)

    def intent(self, **fields):
        request = {**self.body(), "operation_id": "extract", "source_id": self.source_id, "base_revision": 1, **fields}
        return ExecutionIntent.from_payload(request, resume=False, mechanics=True)

    def body(self, **fields):
        return {"name": self.harbor["name"], "project_id": self.harbor["id"], **fields}

    def complete(self, task):
        task = self.store.transition(task, "running", session_id="native")
        source = self.store.load_mechanics(task)
        result = source.project(task, json.dumps(native_result(self.source_id)))
        return self.store.complete(task, result)

    def test_manual_retry_after_note_preserves_pinned_source(self):
        from workbench import execution_runs as runs
        task, _ = self.store.register(self.intent())
        control = self.body(task_id=task["task_id"], operation_id="extract", action="stop", generation=0)
        self.assertTrue(runs.can_retry_unsent(runs.control(self.store, control)[0]))
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("memo", 1, IntakeContent.chat("Note.")))
        retry, _ = runs.control(self.store, dict(control, action="retry_unsent"))
        self.assertEqual(retry["run"]["generation"], 1)
        self.assertEqual(retry["mechanics"]["source_id"], self.source_id)
        runs.control(self.store, dict(control, generation=1))
        self.import_txt(self.harbor, "replace", GDD+"Updated.", 2)
        with self.assertRaises(ProjectError) as rejected:
            runs.control(self.store, dict(control, generation=1, action="retry_unsent"))
        self.assertEqual(rejected.exception.code, "invalid_revision")

    def test_only_selected_executor_is_called_with_primary_source(self):
        observed = []

        def adapter(work, directory):
            observed.append((work.task["executor"], work.task["role"], work.model_prompt, work.output_schema))
            work.transition("session_ready", session_id="native")
            work.transition("running")
            return {"text": json.dumps(native_result(self.source_id))}

        def other(*_):
            self.fail("The other executor was invoked.")

        self.index.set_executor(self.harbor["name"], self.harbor["id"], "codex")
        self.index.submit_intake(self.harbor["name"], self.harbor["id"],
                                 IntakeSubmission("other-input", 1, IntakeContent.chat("unrelated transcript")))
        runtime = ExecutionRuntime(self.workspace, "worker", {"codex": adapter, "opencode": other})
        try:
            task, created = self.store.register(self.intent(base_revision=2))
            self.assertTrue(created)
            runtime._execute(NativeTask(self.store, task, "", runtime.stop))
        finally:
            runtime.close()
        executor, role, prompt, schema = observed[0]
        self.assertEqual((executor, role, schema), ("codex", MECHANICS_ROLE, MECHANICS_SCHEMA))
        self.assertIn("背包最多放 10 件", prompt)
        self.assertNotIn("unrelated transcript", prompt)
        history = self.store.parent_history(self.body(task_id=task["task_id"]))
        self.assertEqual(history["status"], "completed")
        self.assertEqual(history["history"][0]["source"]["revision"], 1)
        self.assertTrue(history["history"][0]["current_revision"])

    def test_duplicate_and_foreign_source_do_not_dispatch(self):
        with ThreadPoolExecutor(4) as workers:
            receipts = list(workers.map(lambda _: self.store.register(self.intent()), range(6)))
        task = receipts[0][0]
        self.assertEqual(sum(registered for _, registered in receipts), 1)
        self.assertTrue(all(registered_task == task for registered_task, _ in receipts))
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            self.store.register(self.intent(focus="Changed"))
        with self.assertRaisesRegex(ProjectError, "current GDD source"):
            self.store.register(self.intent(operation_id="foreign", source_id=self.clock["design_inputs"][0]["id"]))
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            self.store_for(self.clock).parent_history(
                {"name": "Clock", "project_id": self.clock["id"], "task_id": task["task_id"]})
        with self.assertRaises(ProjectError):
            self.intent(prompt="hidden upstream session", workflow_id="gds-gdd")
        shaped = {field: task[field] for field in ("workspace_id", "task_id", "role", "executor", "directory")}
        task = self.store.transition(task, "running", session_id="native")
        resume = ExecutionIntent.from_payload(self.body(**shaped, session_id="native", operation_id="resume",
                                                        prompt="new input"), resume=True)
        with self.assertRaisesRegex(ProjectError, "separate extraction"):
            self.store.register(resume)

    def test_new_source_keeps_delayed_result_historical_and_discard_has_origin(self):
        earlier, _ = self.store.register(self.intent())
        task, _ = self.store.register(self.intent(operation_id="current-result"))
        self.complete(task)
        result = self.store.parent_history(self.body(task_id=task["task_id"]))["history"][0]
        discard = self.body(task_id=task["task_id"], result_id=result["result_id"], fact_id="early",
                            source_id=self.source_id, operation_id="discard", reason="No shore condition")
        receipt = self.store.discard_mechanics(discard)
        self.assertEqual(receipt["origin"], "creator")
        self.assertEqual(self.store.discard_mechanics(discard), receipt)
        self.import_txt(self.harbor, "accepted-edit", GDD.replace("10", "12"), 1, edit_source_id=self.source_id)
        self.complete(earlier)
        delayed = self.store.parent_history(self.body(task_id=earlier["task_id"]))["history"][0]
        self.assertEqual(delayed["evidence_status"], "historical")
        self.assertEqual(delayed["source"]["source_id"], self.source_id)
        latest = self.store.parent_history(self.body(task_id=task["task_id"]))["history"][0]
        self.assertEqual(latest["dispositions"][0]["fact_id"], "early")
        self.assertEqual(latest["dispositions"][0]["source_id"], self.source_id)
        with self.assertRaisesRegex(ProjectError, "current GDD source"):
            self.store.register(self.intent(base_revision=2, operation_id="outdated-source"))
        with self.assertRaisesRegex(ProjectError, "current mechanics result"):
            self.store.discard_mechanics({**discard, "fact_id": "trigger", "operation_id": "late-discard"})

    def test_invalid_or_unconfirmed_native_result_yields_no_history(self):
        def malformed(work, _directory):
            if work.prompt == "malformed":
                work.transition("running", session_id="known")
                return {"text": "invented output"}
            return {"text": json.dumps(native_result(self.source_id))}

        runtime = ExecutionRuntime(self.workspace, "worker", {"opencode": malformed})
        try:
            for focus, expected in (("malformed", "invalid_result"), ("unconfirmed", "paused")):
                task, _ = self.store.register(self.intent(focus=focus, operation_id=focus))
                runtime._execute(NativeTask(self.store, task, focus, runtime.stop))
                outcome = self.store.parent_history(self.body(task_id=task["task_id"]))
                self.assertEqual(outcome["status"], expected)
                self.assertEqual(outcome["history"], [])
        finally:
            runtime.close()

    def test_accepted_edits_remap_verified_locations_and_invalidate_dependents(self):
        accepted, _ = self.store.register(self.intent())
        self.complete(accepted)
        history = lambda: self.store.parent_history(self.body(task_id=accepted["task_id"]))["history"][0]
        original = history()
        title = GDD.replace("港口", "𠮷港口的新标题")
        self.import_txt(self.harbor, "title-edit", title, 1, edit_source_id=self.source_id)
        rebased = history()
        self.assertEqual(rebased["verified_fact_count"], original["verified_fact_count"])
        self.assertEqual(rebased["source"]["revision"], 2)
        self.assertEqual(rebased["original"]["source"], original["source"])
        facts = {fact["id"]: fact for mechanism in rebased["mechanisms"] for fact in mechanism["facts"]}
        source = facts["trigger"]["sources"][0]
        self.assertEqual((source["start"], source["line"], source["revision"]), (title.index("按 E"), 3, 2))
        self.assertEqual(title[source["start"]:source["end"]], source["excerpt"])

        cap = title.replace("10 件", "12 件")
        parent = rebased["source"]["source_id"]
        self.import_txt(self.harbor, "cap-edit", cap, 2, edit_source_id=parent)
        changed = history()
        again = self.import_txt(self.harbor, "cap-edit", cap, 2, edit_source_id=parent)
        self.assertEqual(again["revision"], 3)
        self.assertEqual(history(), changed)
        self.assertEqual([item["revision"] for item in changed["revision_history"]], [2, 3])
        self.assertEqual([item["changes"] for item in changed["revision_history"]],
                         [{"added_lines": 0, "edited_lines": 1, "withdrawn_lines": 0}] * 2)
        facts = {fact["id"]: fact for mechanism in changed["mechanisms"] for fact in mechanism["facts"]}
        self.assertEqual({facts[key]["evidence_status"] for key in ("trigger", "result", "map")}, {"verified"})
        self.assertEqual(facts["cap"]["review_reason"], "anchor_changed")
        self.assertEqual(facts["feedback"]["review_dependency"], "cap")
        self.assertEqual(facts["overflow"]["review_dependency"], "feedback")
        self.assertEqual([facts[key]["sources"] for key in ("cap", "feedback", "overflow")], [[], [], []])
        self.assertEqual(changed["original"]["mechanisms"][0]["facts"][2]["sources"][0]["excerpt"], "背包最多放 10 件")

    def test_capacity_operator_only_edits_require_coverage_of_the_current_operator(self):
        for number, (before, after) in enumerate((("<", "≤"), ("<=", "<"), ("!=", "="), ("10.5", "105"))):
            with self.subTest(before=before, after=after):
                project = self.index.create(f"Operator {number}")["project"]
                name = project["name"]
                owner = {"name": name, "project_id": project["id"]}
                store = self.store_for(project)

                def register(operation, revision, **options):
                    source_id = self.index.open(name)["project"]["design_inputs"][-1]["id"]
                    task, _ = store.register(ExecutionIntent.from_payload(
                        {**owner, "operation_id": operation, "base_revision": revision, "source_id": source_id, **options},
                        resume=False, mechanics=True,
                    ))
                    return store.transition(task, "running", session_id=operation), source_id

                suffix = " 件" if before[0].isdigit() else " 10 件"
                original = "背包容量 " + before + suffix
                current = "背包容量 " + after + suffix
                text = GDD.replace("背包最多放 10 件", original)
                self.import_txt(project, "source", text)
                original_task, source_id = register("original", 1)
                raw = native_result(source_id)
                raw["mechanisms"][0]["facts"][2]["source_refs"] = [reference(5, original, source_id)]
                store.complete(original_task, store.load_mechanics(original_task).project(original_task, json.dumps(raw)))
                self.import_txt(project, "edited", text.replace(original, current), 1, edit_source_id=source_id)
                task, source_id = register("recheck", 2, review_task_id=original_task["task_id"])
                source = store.load_mechanics(task)
                self.assertIn(5, dict(source.review.basis["pending_spans"]))
                item = native_result(source_id)["mechanisms"][0]
                cap = item["facts"][2]
                candidate = {"mechanisms": [{**item, "facts": [cap]}], "quantities": []}
                cap["source_refs"] = [reference(5, "背包容量", source_id)]
                incomplete = source.project(task, json.dumps(candidate))
                self.assertIn(5, dict(incomplete["pending_spans"]))
                self.assertFalse(incomplete["review_progress"])
                cap["source_refs"] = [reference(5, current, source_id)]
                complete = source.project(task, json.dumps(candidate))
                self.assertEqual(complete["pending_spans"], [])
                self.assertTrue(complete["review_progress"])

    def test_repeated_citations_share_full_lines_in_current_and_legacy_snapshots(self):
        project = self.index.create("Long GDD")["project"]
        quotes = [[f"𠮷潮汐 rule {chapter:02d}-{rule:02d}" for rule in range(60)] for chapter in range(4)]
        lines = ["；".join(chapter) + "。" + (" Context before the next game segment." * 166) for chapter in quotes]
        original = "# 港口\r\n\r\n" + "\r\n\r\n".join(lines) + "\r\n"
        self.import_txt(project, "long-source", original)
        project = self.index.open("Long GDD")["project"]
        source_id = project["design_inputs"][0]["id"]
        store = self.store_for(project)
        body = {"name": project["name"], "project_id": project["id"]}
        task, _ = store.register(ExecutionIntent.from_payload(
            {**body, "operation_id": "extract-long", "source_id": source_id, "base_revision": 1},
            resume=False, mechanics=True,
        ))
        task = store.transition(task, "running", session_id="native")
        raw = {"quantities": [], "mechanisms": [
            {"id": f"segment-{chapter}", "title": f"Segment {chapter}", "facts": [
                {"id": f"rule-{chapter}-{rule}", "kind": "condition", "status": "explicit", "detail": None,
                 "quantity_id": None, "depends_on": [], "source_refs": [reference(3 + chapter * 2, quote, source_id)]}
                for rule, quote in enumerate(group)
            ]} for chapter, group in enumerate(quotes)
        ]}
        projected = store.load_mechanics(task).project(task, json.dumps(raw))
        self.assertEqual(list(projected["line_context"].values()), lines)
        self.assertLess(len(json.dumps(projected, ensure_ascii=False).encode()), 190 * 1024)

        # Exercise the older persisted shape as well as the compact current snapshot.
        context = projected.pop("line_context")
        for mechanism in projected["mechanisms"]:
            for fact in mechanism["facts"]:
                for ref in fact["sources"]:
                    ref["line_text"] = context[str(ref["line"])]
        legacy_bytes = len(json.dumps(projected, ensure_ascii=False).encode())
        self.assertGreater(legacy_bytes, 1750 * 1024)
        store.complete(task, projected)
        request = {**body, "task_id": task["task_id"]}
        current = store.parent_history(request)["history"][0]
        self.assertEqual(current["line_context"], context)
        self.assertNotIn("line_text", current["mechanisms"][0]["facts"][0]["sources"][0])

        edited = original.replace("# 港口", "# 𠮷港口的新标题")
        self.import_txt(project, "long-title-edit", edited, revision=1, edit_source_id=source_id)
        response = store.parent_history(request)
        self.assertLess(len(json.dumps(response, ensure_ascii=False).encode()), legacy_bytes // 5)
        rebased = response["history"][0]
        self.assertEqual(rebased["line_context"], context)
        self.assertEqual(rebased["original"]["line_context"], context)
        self.assertEqual(rebased["verified_fact_count"], 240)
        self.assertNotEqual(rebased["source"]["source_id"], source_id)
        for result, text in ((rebased, edited), (rebased["original"], original)):
            for mechanism in result["mechanisms"]:
                for fact in mechanism["facts"]:
                    for ref in fact["sources"]:
                        self.assertEqual(text[ref["start"]:ref["end"]], ref["excerpt"])
                        self.assertEqual(ref["source_id"], result["source"]["source_id"])
                        self.assertEqual(ref["revision"], result["source"]["revision"])
                        self.assertIn(ref["excerpt"], result["line_context"][str(ref["line"])])

    def test_ambiguous_withdrawn_and_restored_lines_require_review(self):
        task, _ = self.store.register(self.intent())
        self.complete(task)
        text = GDD + "\r\n背包最多放 10 件。\r\n"
        self.import_txt(self.harbor, "ambiguous", text, 1, edit_source_id=self.source_id)
        parent = self.index.open("Harbor")["project"]["design_inputs"][-1]["id"]
        self.import_txt(self.harbor, "withdrawn", text.replace("按 M 打开地图。\r\n", ""), 2, edit_source_id=parent)
        current = self.store.parent_history(self.body(task_id=task["task_id"]))["history"][0]
        facts = {fact["id"]: fact for mechanism in current["mechanisms"] for fact in mechanism["facts"]}
        self.assertEqual([item["changes"] for item in current["revision_history"]],
                         [{"added_lines": 1, "edited_lines": 0, "withdrawn_lines": 0},
                          {"added_lines": 0, "edited_lines": 0, "withdrawn_lines": 1}])
        self.assertEqual(facts["cap"]["review_reason"], "anchor_ambiguous")
        self.assertEqual(facts["map"]["evidence_status"], "withdrawn")
        self.import_txt(self.harbor, "restore-text", GDD, 3, edit_source_id=current["source"]["source_id"])
        current = self.store.parent_history(self.body(task_id=task["task_id"]))["history"][0]
        facts = {fact["id"]: fact for mechanism in current["mechanisms"] for fact in mechanism["facts"]}
        self.assertEqual(facts["cap"]["evidence_status"], "needs_review")
        self.assertEqual(facts["map"]["evidence_status"], "needs_review")
        self.assertEqual(facts["trigger"]["evidence_status"], "verified")

    def test_competing_intake_never_changes_effective_receipt(self):
        task, _ = self.store.register(self.intent())
        self.complete(task)
        edits = [("title", GDD.replace("港口", "标题")), ("cap", GDD.replace("10", "12"))]
        with ThreadPoolExecutor(2) as workers:
            replies = list(workers.map(lambda edit: self.import_txt(self.harbor, *edit, 1, edit_source_id=self.source_id), edits))
        accepted = next(reply for reply in replies if reply["status"] == "current")
        competing = next(reply for reply in replies if reply["status"] == "competing")
        self.assertEqual(accepted["revision"], competing["revision"])
        report = self.store.parent_history(self.body(task_id=task["task_id"]))["history"][0]
        self.assertEqual(len(report["revision_history"]), 1)
        self.assertEqual(report["source"]["sha256"], sha256(accepted["source"]["text"].encode()).hexdigest())
        self.assertNotEqual(report["source"]["sha256"], sha256(competing["source"]["text"].encode()).hexdigest())

    def test_reconciled_worker_cannot_repromote_a_confirmed_native_attempt(self):
        task, _ = self.store.register(self.intent())
        task = self.store.transition(task, "running", session_id="old-native")
        source = self.store.load_mechanics(task)
        competing_store = self.store_for(self.harbor, worker="replacement")
        read = competing_store.read(self.body(cursor=0, task_id=task["task_id"]))
        self.assertEqual((read["task"]["status"], read["task"]["diagnostic"]), ("paused", "outcome_unknown"))
        with self.assertRaisesRegex(ProjectError, "different attempt"):
            self.store.transition(task, "running")
        with self.assertRaisesRegex(ProjectError, "different attempt"):
            self.store.complete(task, source.project(task, json.dumps(native_result(self.source_id))))
        self.assertEqual(competing_store.parent_history(self.body(task_id=task["task_id"]))["history"], [])

    def test_generated_lineage_requires_explicit_selection_and_binds_the_receipt(self):
        for explicit in (False, True):
            with self.subTest(explicit=explicit):
                project = self.index.create("Draft " + str(explicit))["project"]
                owner = {"name": project["name"], "project_id": project["id"]}
                store = self.store_for(project)
                publish_brief(store, 0)
                request = {**owner, "operation_id": "draft", "base_revision": 0,
                           "prompt": "Prepare a fictional design.", "workflow_id": "gds-gdd"}
                draft, _ = store.register(ExecutionIntent.from_payload(request, resume=False))
                draft = store.transition(draft, "running", session_id="gds-native")
                materials = (("gdd.md", GDD), ("epics.md", "Unrelated companion."), ("decision-log.md", "Companion."))
                publish_draft(store, draft, materials)
                source_id = self.index.open(project["name"])["project"]["design_inputs"][0]["id"]
                request = {**owner, "operation_id": "extract", "base_revision": 0, "source_id": source_id}
                task, _ = store.register(ExecutionIntent.from_payload(request, resume=False, mechanics=True))
                task = store.transition(task, "running", session_id="mechanics-native")
                source = store.load_mechanics(task)
                self.assertNotIn("Companion", source.prompt(""))
                store.complete(task, source.project(task, json.dumps(native_result(source_id))))

                selected = source_id if explicit else None
                title = GDD.replace("港口", "修订标题")
                with self.assertRaisesRegex(ProjectError, "current GDD"):
                    self.import_txt(project, "foreign", title, edit_source_id=self.source_id)
                receipt = self.import_txt(project, "edit", title, edit_source_id=selected)
                self.assertEqual(receipt["source"].get("edit_source_id"), selected)
                self.assertEqual(self.import_txt(project, "edit", title, edit_source_id=selected), receipt)
                with self.assertRaisesRegex(ProjectError, "already belongs"):
                    self.import_txt(project, "edit", title, edit_source_id=None if explicit else source_id)
                result = store.parent_history({**owner, "task_id": task["task_id"]})["history"][0]
                self.assertEqual(result["current_revision"], explicit)
                self.assertEqual(result["source"]["revision"], int(explicit))
