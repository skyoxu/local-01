"""Verify source-linked narrative choices and evidence ownership (ADR-0011, ADR-0031)."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import uuid4

from pillar_fixtures import fixture_result
from workbench.tests.gds_publication_fixture import DRAFT_BODY, link_brief, publish_brief, publish_draft
from workbench.design_flow import DESIGN_FLOW_ROLE
from workbench.execution import ExecutionIntent, ExecutionStore

from workbench.execution_runtime import ExecutionRuntime
from workbench.gds_registry import GDSRegistry
from workbench.gds_workflow import GDS_ADAPTER_ROUTE, WorkflowRequest
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.narrative_options import read_source
from workbench.pillars import PILLAR_ROLE
from workbench.paths import ProjectError
from workbench.project_options import NARRATIVE_ID, request
from workbench.projects import ProjectIndex


POSITIVE = "# Tide Game\n\n## Narrative\nThe ally betrays the player, forcing the player to choose whether to honor the promise or abandon the ally.\n"
RESKIN = "# Tide Game\n\n## Narrative\nOnly the town background and character names change. The rules and decisions remain the same.\n"
EVENT = "The ally betrays the player"
CONSEQUENCE = "the player to choose whether to honor the promise or abandon the ally"


class NarrativeOptionsTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "logs")))
        self.index = ProjectIndex(root / "projects", "narrative-options")
        self.workspace = SimpleNamespace(id=self.index.workspace_id, record=root / "private" / "instance.json")
        self.harbor = self.create("Harbor")
        self.clock = self.create("Clock")

    def create(self, name):
        return {"name": name, "project_id": self.index.create(name)["project"]["id"]}

    def ingest(self, scope, text, *, base=0, parent=None):
        submission = IntakeSubmission(f"write-{base}", base, IntakeContent.txt("revision.txt", text.encode()), parent)
        return self.index.submit_intake(scope["name"], scope["project_id"], submission)

    def review(self, scope, text=POSITIVE, *, effect="decision", event=EVENT, consequence=CONSEQUENCE,
               line_number=None, quote=None, before_completion=None):
        project = self.index.open(scope["name"])["project"]
        source_id = project["design_inputs"][-1]["id"]
        store = ExecutionStore(self.index, scope["name"], scope["project_id"], self.workspace.id,
                               self.workspace.record.parent, "controlled-fixture")
        intent = ExecutionIntent(uuid4().hex, "", project["revision"], None, role=PILLAR_ROLE, pillar_source=source_id)
        task, _ = store.register(intent)
        attempt = store.transition(task, "running", session_id="controlled-fixture")
        raw = fixture_result()
        for aspect in raw.values():
            if isinstance(aspect, dict) and "outcome" in aspect:
                aspect.update(outcome="insufficient", findings=[])
        raw.update(design_test=None)
        line_number = line_number or len(text.splitlines())
        line = text.splitlines()[line_number - 1]
        raw["narrative_fit"] = {
            "effect": effect, "line": line_number, "quote": quote or line,
            "event": event, "consequence": consequence,
        }
        result = store.load_pillars(attempt).project(attempt, json.dumps(raw))
        if before_completion is not None:
            before_completion()
        store.complete(attempt, result)
        return {**result, "review_task_id": task["task_id"]}

    def options(self, scope):
        return request(self.index, scope)

    def decide(self, scope, action, *, operation, generation=0, suggestion_id=None):
        body = {**scope, "scope": "narrative", "action": action, "operation_id": operation, "generation": generation}
        if suggestion_id is not None:
            body["suggestion_id"] = suggestion_id
        return request(self.index, body)

    def test_one_current_suggestion_has_exact_openable_evidence(self):
        self.ingest(self.harbor, POSITIVE)
        self.ingest(self.clock, RESKIN)
        self.assertIsNone(self.options(self.harbor)["narrative_suggestion"])
        self.review(self.harbor)
        self.review(self.clock, RESKIN)
        suggested = self.options(self.harbor)["narrative_suggestion"]
        self.assertEqual(suggested, self.options(self.harbor)["narrative_suggestion"])
        self.assertIsNone(self.options(self.clock)["narrative_suggestion"])
        self.assertEqual(suggested["effect"], "decision")
        source = suggested["source"]
        self.assertEqual(POSITIVE[source["start"]:source["end"]], source["excerpt"])
        reference = {"source_id": source["source_id"], "source_revision": source["revision"],
                     "source_sha256": source["sha256"], "line": source["line"]}
        original = read_source(self.index, {**self.harbor, **reference})
        self.assertEqual(original["lines"][-1], {"line": source["line"], "text": source["excerpt"]})
        with self.assertRaises(ProjectError) as caught:
            read_source(self.index, {**self.clock, **reference})
        self.assertEqual(caught.exception.code, "gds_source_mismatch")

    def test_example_noncausal_and_cosmetic_text_does_not_match(self):
        claim = POSITIVE.splitlines()[-1]
        fixtures = (
            "## Narrative\n### Example\n" + claim,
            "## Narrative\n> " + claim,
            "## Narrative\n~~~md\n" + claim + "\n~~~",
            "## Marketing\n### Sample mechanics\n" + claim,
            "## Narrative\nThe ally changes location. The player chooses whether to honor the promise or abandon the ally.",
            "## Story\nThe betrayal changes the town wallpaper and does not affect player choices.",
            "## Story\nIn the story, an ally betrays us when the outcome changes due to combat, regardless of the story.",
        )
        for i, markdown in enumerate(fixtures):
            with self.subTest(i=i):
                scope = self.create(f"Example {i}")
                text = "# Test\n\n" + markdown
                self.ingest(scope, text)
                self.review(scope, text)
                self.assertIsNone(self.options(scope)["narrative_suggestion"])

    def test_exact_phrases_unrelated_to_the_effect_stay_silent(self):
        text = ("# Tide Game\n\n## Narrative\nAfter the ally betrays us, the outcome changes due to combat, "
                "regardless of the story.\n")
        self.ingest(self.harbor, text)
        result = self.review(self.harbor, text, effect="outcome", event="the ally betrays us",
                             consequence="the outcome changes")
        self.assertNotIn("narrative_fit", result)
        self.assertIsNone(self.options(self.harbor)["narrative_suggestion"])

    def test_original_causal_decision_and_same_paragraph_outcome(self):
        clauses = (
            ("盟友背叛决定玩家能否兑现承诺。", "decision", "玩家能否兑现承诺"),
            ("盟友背叛。作为背叛的后果，盟约结局关闭。", "outcome", "盟约结局关闭"),
            ("盟友背叛。\n作为背叛的后果，盟约结局关闭。", "outcome", "盟约结局关闭"),
        )
        for lesson, (body, effect, consequence) in enumerate(clauses):
            with self.subTest(body=body):
                scope = self.create(f"Canon {lesson}")
                text = "# Game\n\n## Narrative\n" + body
                self.ingest(scope, text)
                self.review(scope, text, effect=effect, event="盟友背叛", consequence=consequence)
                suggestion = self.options(scope)["narrative_suggestion"]
                self.assertIsNotNone(suggestion)
                event = suggestion["event_source"]
                outcome = suggestion["consequence_source"]
                self.assertEqual(text[event["start"]:event["end"]], "盟友背叛")
                self.assertEqual(text[outcome["start"]:outcome["end"]], consequence)

    def test_question_alternate_cause_actor_reference_and_hypothetical_remain_silent(self):
        cases = (
            ("盟友背叛决定玩家能否兑现承诺吗？", "decision", "盟友背叛", "玩家能否兑现承诺"),
            ("The ending changes because the ally betrays us, or because the player wins combat; the cause is unresolved.",
             "outcome", "the ally betrays us", "The ending changes"),
            ("The ally betrays us.\nAs a result of the ally, the reward changes.",
             "outcome", "The ally betrays us", "the reward changes"),
            ("If the ally’s betrayal causes the player to choose whether to honor the oath or flee, this quest can be added later.",
             "decision", "the ally’s betrayal", "the player to choose whether to honor the oath or flee"),
            ("The harbor ally betrays the player. As a result of the desert ally’s betrayal, the reward changes.",
             "outcome", "The harbor ally betrays the player", "the reward changes"),
            ("港口盟友背叛。作为沙漠盟友背叛的后果，盟约结局关闭。",
             "outcome", "港口盟友背叛", "盟约结局关闭"),
            ("The desert ally betrays the guard. The harbor ally betrays the player. "
             "As a result of the betrayal, the reward changes.",
             "outcome", "The harbor ally betrays the player", "the reward changes"),
            ("We have not confirmed that the ally’s betrayal causes the player to choose whether to honor the oath or flee.",
             "decision", "the ally’s betrayal", "the player to choose whether to honor the oath or flee"),
        )
        for attempt, (body, effect, event, consequence) in enumerate(cases):
            with self.subTest(body=body):
                scope = self.create(f"Unestablished {attempt}")
                text = "# Game\n\n## Narrative\n" + body
                self.ingest(scope, text)
                review = self.review(scope, text, effect=effect, event=event, consequence=consequence)
                self.assertNotIn("narrative_fit", review)
                self.assertIsNone(self.options(scope)["narrative_suggestion"])

    def test_committed_conditional_and_causal_effect_types_remain_eligible(self):
        cases = (
            ("如果玩家选择公开密信，盟友背叛决定玩家能否兑现承诺。", "decision", "盟友背叛", "玩家能否兑现承诺"),
            ("The ending changes because the ally betrays us.", "outcome", "the ally betrays us", "The ending changes"),
            ("盟友背叛使界面提示显示玩家选择的后果。", "feedback", "盟友背叛", "界面提示显示玩家选择的后果"),
            ("盟友背叛改变核心体验中的承诺与代价取舍。", "pillar", "盟友背叛", "核心体验中的承诺与代价取舍"),
            ("The ally betrays us. As a result of the betrayal, the reward changes.",
             "outcome", "The ally betrays us", "the reward changes"),
            ("The harbor ally betrays the player. As a result of the harbor ally’s betrayal, the reward changes.",
             "outcome", "The harbor ally betrays the player", "the reward changes"),
            ("港口盟友背叛。作为港口盟友的背叛的后果，盟约结局关闭。",
             "outcome", "港口盟友背叛", "盟约结局关闭"),
            ("We have confirmed that the ally’s betrayal causes the player to choose whether to honor the oath or flee.",
             "decision", "the ally’s betrayal", "the player to choose whether to honor the oath or flee"),
        )
        for attempt, (body, effect, event, consequence) in enumerate(cases):
            with self.subTest(body=body):
                scope = self.create(f"Established {attempt}")
                text = "# Game\n\n## Narrative\n" + body
                self.ingest(scope, text)
                review = self.review(scope, text, effect=effect, event=event, consequence=consequence)
                self.assertIn("narrative_fit", review)
                self.assertIsNotNone(self.options(scope)["narrative_suggestion"])

    def test_chronology_and_independent_causes_stay_silent(self):
        cases = (
            ("After the ally betrays us, the outcome changes solely because of the weapon damage roll.",
             "the ally betrays us", "the outcome changes"),
            ("The ally betrays us after the reward changes.", "The ally betrays us", "the reward changes"),
            ("The ally betrays us.\n\nAs a result of the ally, the reward changes.", "The ally betrays us", "the reward changes"),
        )
        for lesson, (body, event, consequence) in enumerate(cases):
            with self.subTest(body=body):
                scope = self.create(f"Chronology {lesson}")
                text = "# Game\n\n## Story\n" + body
                self.ingest(scope, text)
                self.review(scope, text, effect="outcome", event=event, consequence=consequence)
                self.assertIsNone(self.options(scope)["narrative_suggestion"])

    def test_reviewed_generated_source_can_supply_suggestion_and_long_line_original(self):
        self.ingest(self.harbor, RESKIN)
        primary = "盟友背叛决定玩家能否兑现承诺。"
        text = "# Generated\n\n## Narrative\n" + "背景段落" * 340 + "。" + primary
        store = ExecutionStore(self.index, self.harbor["name"], self.harbor["project_id"], self.workspace.id,
                               self.workspace.record.parent, "controlled-fixture")
        publish_brief(store, 1)
        intent = ExecutionIntent("generated", "Draft.", 1, None, WorkflowRequest("gds-gdd", "draft", None))
        task, _ = store.register(intent)
        running = store.transition(task, "running", session_id="fixture-gdd")
        publish_draft(store, running, (("gdd.md", text), ("epics.md", "# Epics"), ("decision-log.md", "# Decisions")))
        self.review(self.harbor, text, event="盟友背叛", consequence="玩家能否兑现承诺", quote=primary)
        selected = self.options(self.harbor)["narrative_suggestion"]
        self.assertIsNotNone(selected)
        source = selected["source"]
        self.assertEqual(source["name"], "gdd.md")
        self.assertGreater(source["start"], 1000)
        reference = {"source_id": source["source_id"], "source_revision": source["revision"], "line": source["line"],
                     "source_sha256": source["sha256"], "start": source["start"], "end": source["end"]}
        original = read_source(self.index, {**self.harbor, **reference})
        self.assertEqual(original["excerpt"], primary)
        self.assertTrue(any(primary in line["text"] for line in original["lines"]))
        with self.assertRaises(ProjectError):
            read_source(self.index, {**self.harbor, **reference, "start": 1})

    def test_decline_tracks_the_seen_original_across_edits_and_reopen(self):
        self.ingest(self.harbor, POSITIVE)
        self.ingest(self.clock, POSITIVE)
        self.review(self.harbor)
        self.review(self.clock)
        seen = self.options(self.harbor)["narrative_suggestion"]
        with self.assertRaises(ProjectError) as caught:
            self.decide(self.clock, "decline", operation="wrong-project", suggestion_id=seen["id"])
        self.assertEqual(caught.exception.code, "suggestion_changed")
        declined = self.decide(self.harbor, "decline", operation="decline", suggestion_id=seen["id"])
        self.ingest(self.harbor, DRAFT_BODY + POSITIVE.replace("Tide Game", "Tide Game Revision"), base=1,
                    parent=seen["source"]["source_id"])
        self.assertNotIn("narrative_suggestion", self.options(self.harbor))
        self.assertIsNotNone(self.options(self.clock)["narrative_suggestion"])
        runtime = ExecutionRuntime(self.workspace, "test", {})
        self.addCleanup(runtime.close)
        with self.assertRaises(ProjectError) as caught:
            runtime.dispatch(GDS_ADAPTER_ROUTE, self.index, {**self.harbor, "workflow_id": NARRATIVE_ID,
                             "operation_id": "try-native", "base_revision": 2, "prompt": "Draft narrative."})
        self.assertEqual(caught.exception.code, "narrative_declined")
        reopened = self.decide(self.harbor, "reopen", operation="reopen", generation=1)
        self.assertEqual((reopened["generation"], reopened["choice"]), (2, "enabled"))
        self.assertEqual(self.options(self.harbor)["history"][1]["suggestion"], seen)
        self.assertEqual(self.decide(self.harbor, "decline", operation="decline", suggestion_id=seen["id"]), declined)
        store = ExecutionStore(self.index, "Harbor", self.harbor["project_id"], self.workspace.id,
                               self.workspace.record.parent, "test")
        link_brief(store, self.index.open("Harbor")["project"]["design_inputs"][-1])
        task = runtime.dispatch(GDS_ADAPTER_ROUTE, self.index, {**self.harbor, "workflow_id": NARRATIVE_ID,
                                "source_id": self.index.open("Harbor")["project"]["design_inputs"][-1]["id"],
                                "operation_id": "reopened-native", "base_revision": 2, "prompt": "Draft narrative."})
        self.assertEqual(task["gds"]["workflow_id"], NARRATIVE_ID)

    def test_same_source_reruns_cannot_replace_unanswered_suggestion(self):
        other_event = "the ally reveals the truth"
        other_consequence = "the player to choose whether to honor the oath or unlock the route"
        text = POSITIVE + f"{other_event}, forcing {other_consequence}.\n"
        self.ingest(self.harbor, text)
        self.review(self.harbor, text, line_number=4)
        first = self.options(self.harbor)["narrative_suggestion"]
        self.assertIsNotNone(first)

        self.review(self.harbor, text, event="unverified event")
        self.assertEqual(self.options(self.harbor)["narrative_suggestion"], first)

        changed = self.review(self.harbor, text, event=other_event, consequence=other_consequence)
        self.assertIn("narrative_fit", changed)
        self.assertEqual(self.options(self.harbor)["narrative_suggestion"], first)
        store = ExecutionStore(self.index, self.harbor["name"], self.harbor["project_id"], self.workspace.id,
                               self.workspace.record.parent, "controlled-fixture")
        retained = store.parent_history({**self.harbor, "task_id": first["review_task_id"]})["history"][0]
        superseded = store.parent_history({**self.harbor, "task_id": changed["review_task_id"]})["history"][0]
        self.assertTrue(retained["narrative_option_current"])
        self.assertFalse(superseded["narrative_option_current"])

    def test_choice_reopen_keeps_same_revision_old_narrative_work_historical(self):
        self.ingest(self.harbor, DRAFT_BODY + POSITIVE)
        pillar = self.review(self.harbor, DRAFT_BODY + POSITIVE)
        suggestion = self.options(self.harbor)["narrative_suggestion"]
        self.assertIsNone(suggestion["review_task_id"])
        store = ExecutionStore(self.index, self.harbor["name"], self.harbor["project_id"], self.workspace.id,
                               self.workspace.record.parent, "slow-narrative-fixture")
        linked = link_brief(store, self.index.open("Harbor")["project"]["design_inputs"][-1])
        main, _ = store.register(ExecutionIntent("main-before-choices", "Draft narrative.", 1, None, role=DESIGN_FLOW_ROLE))
        main = store.transition(main, "running", session_id="controlled-main")
        request_native = WorkflowRequest(NARRATIVE_ID, "create", suggestion["source"]["source_id"])
        child, _ = store.register(ExecutionIntent("narrative-before-choices", "Draft narrative.", 1, None, request_native))
        child = store.transition(child, "running", session_id="controlled-child")
        self.decide(self.harbor, "decline", operation="pause-narrative", suggestion_id=suggestion["id"])
        self.decide(self.harbor, "reopen", operation="reopen-narrative", generation=1)
        self.assertEqual(self.options(self.harbor)["revision"], 1)
        routes = store.load_design_flow(main, GDSRegistry.routes()).workflows
        self.assertNotIn(NARRATIVE_ID, dict(routes))
        with self.assertRaises(ProjectError) as caught:
            store.delegate(main, request_native, "Draft narrative.")
        self.assertEqual(caught.exception.code, "option_superseded")
        result = {"result_id": "old-narrative-after-reopen", "base_revision": 1,
                  "record_count": 0, "records": [], "source_contract": 1, "workflow_step": "story-fixture"}
        store.complete(child, result, (("narrative.md", "# Late narrative candidate"),))
        historical = store.parent_history({**self.harbor, "task_id": child["task_id"]})
        self.assertFalse(historical["option_current"])
        self.assertFalse(historical["artifacts"][0]["current_revision"])
        self.assertFalse(store.parent_history({**self.harbor, "task_id": pillar["review_task_id"]})
                         ["history"][0]["narrative_option_current"])
        fresh, _ = store.register(ExecutionIntent("main-after-reopen", "Draft narrative.", 1, None, role=DESIGN_FLOW_ROLE))
        view = store.load_design_flow(fresh, GDSRegistry.routes())
        self.assertIn(NARRATIVE_ID, dict(view.workflows))
        self.assertEqual([row["candidate_ids"] for row in view.history], [[linked["source"]["version_id"]]])

    def test_an_unrelated_chat_preserves_an_existing_suggestion_but_blocks_late_first_publish(self):
        self.ingest(self.harbor, POSITIVE)
        self.ingest(self.clock, POSITIVE)
        self.review(self.harbor)
        published = self.options(self.harbor)["narrative_suggestion"]

        def note(scope, operation):
            self.index.submit_intake(scope["name"], scope["project_id"], IntakeSubmission(
                operation, 1, IntakeContent.chat("A new chat item leaves the GDD unchanged."),
            ))

        note(self.harbor, "note-after-publication")
        self.assertEqual(self.options(self.harbor)["narrative_suggestion"], published)
        late = self.review(self.clock, before_completion=lambda: note(self.clock, "note-before-late-review"))
        self.assertIn("narrative_fit", late)
        self.assertIsNone(self.options(self.clock)["narrative_suggestion"])
        store = ExecutionStore(self.index, self.clock["name"], self.clock["project_id"], self.workspace.id,
                               self.workspace.record.parent, "controlled-fixture")
        historical = store.parent_history({**self.clock, "task_id": late["review_task_id"]})["history"][0]
        self.assertFalse(historical["narrative_publication"]["eligible"])
        self.assertFalse(historical["narrative_option_current"])
        fresh = self.review(self.clock)
        self.assertEqual(self.options(self.clock)["narrative_suggestion"]["review_result_id"], fresh["result_id"])

    def test_old_suggestion_cannot_be_decided_against_current_gdd(self):
        self.ingest(self.harbor, POSITIVE)
        self.review(self.harbor)
        seen = self.options(self.harbor)["narrative_suggestion"]
        self.ingest(self.harbor, RESKIN, base=1, parent=seen["source"]["source_id"])
        with self.assertRaises(ProjectError) as caught:
            self.decide(self.harbor, "accept", operation="stale", suggestion_id=seen["id"])
        self.assertEqual(caught.exception.code, "suggestion_changed")
        self.assertEqual(self.options(self.harbor)["choices"]["narrative"]["generation"], 0)
