"""Formal design entry and source receipts (AD-6/8/9, ADR-0031, ADR-0035)."""

import json
import unittest

from workbench import artifact_revisions, design_drafts, project_chat, project_options, narrative_options, ux_progress
from workbench.execution import EVENTS_ROUTE, ExecutionIntent, ExecutionStore
from workbench.design_projection import gds_evidence_result, gds_evidence_sources
from workbench.paths import ProjectError
from workbench.tests import test_artifact_catalog as fixture


DRAFT = "# Game\n### Core Gameplay Loop\nRotate, test and retry.\n### Primary Mechanics\nTurn a dial.\nTarget Experience: Tension"


class GuidedDesignTests(fixture.CatalogFixture):
    def revise(self, item, text, operation):
        fields = {k: item[k] for k in ("version_id", "filename", "sha256")}
        return self.request(artifact_revisions.ROUTE, **fields, operation_id=operation, markdown=text)["artifact"]

    def test_legacy_prd_stays_out_of_delegation_even_without_a_guide_target(self):
        from workbench.design_flow import DesignFlowTurn
        from workbench.gds_registry import GDSRegistry
        from workbench.native import NativeOutcome

        task = {"project_id":"harbor", "base_revision":0}
        source = "a" * 64
        proposal = json.dumps(dict(task, workflow_id="gds-prd", mode="create", source_id=source))
        for context in (None, {"guide":{"target":None}}):
            turn = DesignFlowTurn.build(task, [{"id":source, "revision":0}], [], GDSRegistry.routes(), context)
            self.assertNotIn("gds-prd", dict(turn.workflows))
            with self.assertRaises(NativeOutcome):
                turn.proposal(proposal, GDSRegistry())

    def test_requested_object_wins_over_descriptive_branch_terms(self):
        from workbench.guide_inputs import creates_gdd
        for text in ("基于已采纳的《单键信标》简报创建精简完整的 GDD 草稿。无需叙事或额外功能。", "生成一份包含视觉反馈的 GDD", "创建带有叙事选择的设计稿", "Create a GDD with UX"):
            self.assertTrue(creates_gdd(text))
        for text in ("请参考刚创建的 GDD。核对视觉与交互。", "基于 GDD 创建叙事", "核对 GDD 的视觉与交互", "Create UX for the GDD"):
            self.assertFalse(creates_gdd(text))

    def test_explicit_game_brief_does_not_opt_into_a_descriptive_branch(self):
        from workbench import brief_progress, guide_inputs
        from workbench.tests.test_guide_brief import DATA, envelope

        self.start(ready=True)
        self.index.workspace_id = self.workspace.id
        self.release("seed")
        self.release("draft", "gds-gdd")

        def respond(work, _):
            work.transition("running", session_id="ses_" + work.task["task_id"])
            if work.design_flow:
                self.assertEqual(work.design_flow.creator_context["guide"], {"target":brief_progress.ID})
                return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0, mode="create",
                                                workflow_id=brief_progress.ID, source_id=""))}
            return {"text": envelope("players", dict(DATA, players=""), "Who plays?")}

        self.api.adapters["opencode"] = respond
        for project in (self.clock, self.harbor):
            for n, text in enumerate(("创建一份叙事解谜游戏简报", "创建简报，核心玩法是叙事解谜",
                                      "创建视觉交互游戏简报", "Create a game brief with UX and narrative")):
                self.assertEqual(guide_inputs._target(text, True), brief_progress.ID)
                op = "brief-" + str(n)
                turn = self.request(project_chat.SEND_ROUTE, project, operation_id=op, kind="design", text=text,
                                    base_revision=0, thread_id=None)["turn"]
                self.wait(self.api, turn["task"], "completed", project)
                activity = self.request(project_chat.HISTORY_ROUTE, project, operation_id=op)["turn"]["activity"]
                saved = self.wait(self.api, activity, "awaiting_answer", project)
                self.assertEqual(saved["gds"]["workflow_id"], brief_progress.ID)
            option = project_options.request(self.index, self.scope(project))["choices"]["narrative"]
            self.assertEqual(option, {"choice":"undecided", "generation":0})
        for text, target in (("根据简报生成 GDD", "gds-gdd"), ("基于简报创建叙事", "gds-create-narrative"),
                             ("Create UX from the brief", "gds-ux"), ("根据简报核对视觉", "gds-ux")):
            self.assertEqual(guide_inputs._target(text, True), target)

    def test_main_preflight_pins_markup_and_rejects_replay(self):
        self.start()
        payload = dict(kind="design", operation_id="turn", text="Create GDD", base_revision=0, thread_id=None)
        with self.assertRaisesRegex(ProjectError, "Prepare a brief"):
            self.request(project_chat.SEND_ROUTE, **payload)
        self.assertEqual(self.calls, [])
        self.release("seed")
        seed, = self.items()
        revised = self.revise(seed, "New selected text", "edited")
        choices = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["briefs"]
        self.assertEqual({i["version_id"] for i in choices}, {seed["version_id"], revised["version_id"]})
        with self.assertRaisesRegex(ProjectError, "Select one"):
            self.request(project_chat.SEND_ROUTE, **payload)
        self.assertEqual(len(self.calls), 1)
        self.api.close()
        results = []

        def respond(work, _):
            work.transition("running", session_id="ses_" + work.task["task_id"])
            if work.design_flow:
                results.append(work.design_flow.creator_context["guide"]["gdd_brief"]["version_id"])
                return {"text": json.dumps(dict(project_id=self.harbor["id"], base_revision=0,
                                                workflow_id="gds-gdd", mode="draft", source_id=""))}
            results.append(work.workflow.selected_brief)
            return fixture.gds.native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)

        self.api = self.runtime(respond)
        send = lambda item: self.request(project_chat.SEND_ROUTE, **payload, design_selection={
            "brief": item["version_id"]})["turn"]
        self.wait(self.api, send(revised)["task"], "completed")
        self.wait(self.api, send(revised)["activity"], "completed")
        self.assertEqual(results, [revised["version_id"], "New selected text"])
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            send(seed)
        self.assertEqual(len(results), 2)

    def test_only_body_with_all_three_decisions_unlocks_branches(self):
        self.start()
        self.release("brief")
        self.release("incomplete", "gds-gdd")
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        for action in design_drafts.BRANCHES:
            for fields, code in [({}, "design_draft_required"), ({"source_id": source["id"]}, "design_draft_incomplete")]:
                with self.assertRaises(ProjectError) as error:
                    self.launch(self.api, action, "early", **fields)
                self.assertEqual(error.exception.code, code)
        self.assertEqual(len(self.calls), 2)
        for value in ("", "TBD", "???", "待定", "{{placeholder}}", "not yet decided"):
            self.assertNotIn("experience", design_drafts.evidence(DRAFT.replace("Tension", value)))
        self.assertFalse(design_drafts.evidence("~~~\n" + DRAFT + "\n~~~"))
        self.assertFalse(design_drafts.evidence("<!--\n" + DRAFT + "\n-->"))
        self.assertEqual(design_drafts.evidence("核心循环：推箱、解谜、重试\n主要机制：碰撞\n目标体验：探索"),
                         {"loop":1, "mechanics":2, "experience":3})

    def test_bilingual_draft_keeps_decisions_before_a_separate_tuning_caveat(self):
        draft = ("### 目标体验（Target Experience）\n玩家能预判危险并决定何时撤退。具体数值尚未确认。\n"
                 "### 核心玩法循环（Core Gameplay Loop）\n观察、行动、再尝试。\n"
                 "### 主要机制(Primary Mechanics)\n拉动开关改变门的位置。")
        self.assertEqual(design_drafts.evidence(draft), {"experience": 2, "loop": 4, "mechanics": 6})
        for text in ["", "尚未确认。后续补充。", "何时撤退？具体数值待定。", "示例：每局五分钟。"]:
            self.assertFalse(design_drafts.evidence("### 目标体验（Target Experience）\n" + text))
        self.assertFalse(design_drafts.evidence("### 目标体验（Primary Mechanics）\n操作开关。"))

    def test_rule_table_under_mechanics_requires_a_real_decision(self):
        # ADR-0031. Preserve the line of the actual rule in a generated GDD.
        heading = "### 主要机制（Primary Mechanics）\n"
        grid = "| 环节 | 已知规则 | 草案补足 |\n|---|:---|---:|\n"
        row = "| 计分 | 每次命中计一分。 | 待定 |"
        self.assertEqual(design_drafts.evidence(heading + grid + row), {"mechanics": 4})
        english = "## Game Mechanics\nAction | Rule\n--- | ---\nJump | Clear the obstacle."
        self.assertEqual(design_drafts.evidence(english), {"mechanics": 4})
        for text in (grid + row, heading + grid, heading + grid + row.replace("每次命中计一分。", "待定"),
                     heading + grid.replace("已知规则", "备注") + row, heading + grid + "## Notes\n" + row,
                     heading + grid + "\n" + row, heading + grid + row.replace("每次命中计一分。", "是否计分？"),
                     heading + grid + row.replace("每次命中计一分。", "[ASSUMPTION: 命中加分]"),
                     heading + "<!--\n" + grid + row + "\n-->", heading + "~~~\n" + grid + row + "\n~~~"):
            self.assertNotIn("mechanics", design_drafts.evidence(text), text)

    def test_headings_only_are_not_decisions_but_labelled_table_rows_are(self):
        headings = "## Core Loop Overview\n## Main Mechanics Overview\n## Target Experience Overview"
        self.assertEqual(design_drafts.evidence(headings), {})
        table = ("| Decision | Answer |\n| --- | --- |\n| **Core Loop** | Turn and retry |\n"
                 "| 主要机制 | 转动表盘 |\n| Target Experience | Mastery |")
        self.assertEqual(design_drafts.evidence(table), {"loop": 3, "mechanics": 4, "experience": 5})
        self.assertNotIn("loop", design_drafts.evidence(table.replace("Turn and retry", "TBD")))
        self.assertFalse(design_drafts.evidence("~~~\n" + table + "\n~~~"))

    def test_direct_effects_and_decline_without_pillar_review(self):
        self.start()
        self.index.workspace_id = self.workspace.id
        self.release("brief")
        self.release("seed", "gds-gdd")
        root, = [i for i in self.items() if i["native_name"] == "gdd.md"]
        options = lambda **fields: project_options.request(self.index, dict(self.scope(self.harbor), **fields))
        for effect, text in [("pillar", "盟友背叛改变核心体验中的承诺与代价取舍。"),
                             ("feedback", "盟友背叛使界面提示显示玩家选择的后果。"),
                             ("decision", "盟友背叛决定玩家能否兑现承诺。"),
                             ("outcome", "The ending changes because the ally betrays us.")]:
            self.revise(root, DRAFT + "\n## Narrative\n" + text, effect)
            candidate, = [s for s in options()["draft_narratives"] if s["effect"] == effect]
            self.assertIsNone(candidate["review_task_id"])
            ref = candidate["source"]
            source = narrative_options.read_source(self.index, dict(self.scope(self.harbor), source_id=ref["source_id"],
                source_revision=ref["revision"], source_sha256=ref["sha256"], line=ref["line"]))
            self.assertEqual(source["lines"][-1]["text"], text)
        self.revise(root, DRAFT + "\n## Story\n盟友背叛不会改变玩家能否兑现承诺。", "cosmetic")
        self.assertEqual(len(options()["draft_narratives"]), 4)
        decline = options(scope="narrative", action="decline", generation=0, suggestion_id=candidate["id"],
                          operation_id="reject")
        self.assertEqual(decline["choice"], "declined")
        self.revise(root, DRAFT + "\n## Story\n" + text, "late")
        self.assertNotIn("narrative_suggestion", options())
        self.assertNotIn("draft_narratives", options())
        with self.assertRaises(ProjectError) as error:
            options(scope="narrative", action="accept", generation=0, suggestion_id=candidate["id"], operation_id="late")
        self.assertEqual(error.exception.code, "option_changed")
        with self.assertRaises(ProjectError) as error:
            self.launch(self.api, "gds-create-narrative", "ignored", source_id=ref["source_id"])
        self.assertEqual(error.exception.code, "narrative_declined")
        with self.assertRaises(ProjectError) as denied:
            self.request(project_chat.SEND_ROUTE, operation_id="late-request", kind="design",
                         text="请为这个游戏创建叙事", base_revision=0, thread_id=None,
                         design_selection={"draft":root["version_id"]})
        self.assertEqual(denied.exception.code, "narrative_declined")
        self.assertEqual(options()["choices"]["narrative"], {"choice":"declined", "generation":1})
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(options(scope="narrative", action="reopen", generation=1, operation_id="open")["choice"],
                         "enabled")

    def test_legacy_txt_requires_an_exact_verified_brief_link_before_formal_creation(self):
        from workbench.intake import IntakeContent, IntakeSubmission
        from workbench.tests.gds_publication_fixture import fixture_store, link_brief
        self.start()
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "legacy", 0, IntakeContent.txt("Game.txt", DRAFT.encode())))
        source, = self.request(EVENTS_ROUTE)["design_inputs"]
        current = lambda: self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["drafts"][0]
        self.assertFalse(current()["ready"])
        self.release("unrelated-brief")
        self.assertFalse(current()["ready"])
        for workflow in design_drafts.BRANCHES:
            with self.assertRaises(ProjectError) as error:
                self.launch(self.api, workflow, "early", source_id=source["id"])
            self.assertEqual(error.exception.code, "gdd_brief_required")
        with self.assertRaises(ProjectError) as error:
            self.request(project_chat.SEND_ROUTE, kind="design", text="Create UX", base_revision=1,
                         thread_id=None, operation_id="no-proof", design_selection={"draft":current()["version_id"]})
        self.assertEqual(error.exception.code, "gdd_brief_required")
        link = link_brief(fixture_store(self), source)
        self.assertTrue(current()["ready"])
        task = self.release("linked", "gds-ux", source_id=source["id"])
        self.assertEqual(task["gds"]["checkpoint"]["branch_input"]["brief"]["relation_id"], link["relation_id"])
        linked = [i for i in self.items() if i["task_id"] == task["task_id"]]
        self.assertEqual(len(linked), 2)
        self.change("UPDATE artifact_reuse SET receipt='{}'")
        self.assertFalse(current()["ready"])
        self.assertFalse([i for i in self.items() if i["task_id"] == task["task_id"]])
        with self.assertRaises(ProjectError):
            self.original(linked[0])
        original, = [i for i in self.items() if i["publication"] == "original"]
        self.assertEqual(self.original(original)["markdown"], DRAFT)

    def test_manual_revision_of_an_unlinked_archive_does_not_invent_a_brief(self):
        self.start(ready=True)
        self.release("seed-brief")
        self.release("seed-design", "gds-gdd")
        root, = [i for i in self.items() if i["native_name"] == "gdd.md"]
        # Reconstruct an old, readable group before any selected-brief association existed.
        self.change("UPDATE executor_gds SET checkpoint=json_remove(checkpoint,'$.gdd_brief')")
        self.change("UPDATE executor_event SET task=json_remove(task,'$.gds.checkpoint.gdd_brief')")
        self.change("UPDATE artifact_group SET manifest=json_set(manifest,'$.sources',json('[]')) WHERE result_id=?",
                    (root["result_id"],))
        self.assertEqual(self.original(root)["lineage"]["sources"], [])
        manual = self.revise(root, DRAFT, "edit")
        drafts = self.request(project_chat.HISTORY_ROUTE)["guide_inputs"]["drafts"]
        self.assertEqual(len(drafts), 2)
        self.assertFalse(any(d["ready"] for d in drafts))
        child, = [d for d in drafts if d["version_id"] == manual["version_id"]]
        with self.assertRaises(ProjectError) as denied:
            self.launch(self.api, "gds-ux", "unlinked", source_id=child["source_id"])
        self.assertEqual(denied.exception.code, "gdd_brief_required")

    def test_routed_narrative_activates_but_cannot_undo_decline(self):
        self.start(ready=True)
        self.index.workspace_id = self.workspace.id
        self.release("brief")
        self.release("draft", "gds-gdd")
        draft, = [row for row in self.items() if row["native_name"] == "gdd.md"]
        options = lambda **fields: project_options.request(self.index, dict(self.scope(self.harbor), **fields))

        def respond(work, _):
            work.transition("running", session_id="ses_" + work.task["task_id"])
            if work.design_flow:
                guide = work.design_flow.creator_context["guide"]
                return {"text": json.dumps(dict(project_id=self.harbor["id"], base_revision=0, mode="create",
                    workflow_id=guide["target"], source_id=guide["draft"]["source_id"]))}
            data = fixture.gds.native_text("awaiting_answer", work.workflow.steps[0], question="Plot?")
            return {"text": json.dumps({**json.loads(data["text"]), "stage_output": ""})}

        self.api.adapters["opencode"] = respond
        payload = dict(kind="design", text="请为这个游戏创建叙事", base_revision=0, thread_id=None,
                       design_selection={"draft":draft["version_id"]})
        task = self.request(project_chat.SEND_ROUTE, operation_id="story", **payload)["turn"]["task"]
        self.wait(self.api, task, "completed")
        turn = self.request(project_chat.HISTORY_ROUTE, operation_id="story")["turn"]
        self.wait(self.api, turn["activity"], "awaiting_answer")
        self.assertEqual(options()["choices"]["narrative"], {"choice":"enabled", "generation":1})

    def test_early_ux_draft_keeps_open_questions_distinct_from_answers(self):
        from workbench.question_groups import command, NEXT
        self.start()
        self.release("brief")
        self.release("seed", "gds-gdd")
        root, = [i for i in self.items() if i["native_name"] == "gdd.md"]
        draft = self.revise(root, DRAFT, "manual-a")

        def respond(work, _):
            work.transition("running", session_id="ses_" + work.task["task_id"])
            if work.design_flow:
                source, = work.design_flow.sources
                return {"text": json.dumps(dict(project_id=self.harbor["id"], base_revision=0,
                                                workflow_id="gds-ux", mode="create", source_id=source))}
            step = work.workflow.steps[0]
            if work.workflow.completion_step(work.prompt):
                return fixture.gds.native_text("completed", step, artifacts=work.workflow.filenames)
            return fixture.gds.native_text("awaiting_answer", step, question="Same question?")

        self.api.adapters["opencode"] = respond
        turn = self.request(project_chat.SEND_ROUTE, kind="design", operation_id="create", text="Create UX",
                            base_revision=0, thread_id=None, design_selection={"draft":draft["version_id"]})["turn"]
        self.wait(self.api, turn["task"], "completed")
        child = self.request(project_chat.HISTORY_ROUTE, operation_id="create")["turn"]["activity"]
        task = self.wait(self.api, child, "awaiting_answer")
        resume = fixture.gds.GDSExecutionTests.resume
        for i in range(2):
            task = self.wait(self.api, resume(self, self.api, task, "move" + str(i), NEXT), "awaiting_answer")
            self.assertEqual(task["gds"]["question_plan"]["remaining"], 3-i)
        draft = self.wait(self.api, resume(self, self.api, task, "draft", command(ux_progress.MODE)), "completed")
        self.assertEqual(draft["gds"]["checkpoint"]["ux_decisions"], dict.fromkeys(ux_progress.STEPS))
        self.assertEqual(len([i for i in self.items() if i["workflow_id"] == "gds-ux"]), 2)

    def test_branch_router_constrains_exact_version_before_delegation(self):
        self.start()
        self.release("brief")
        self.release("seed", "gds-gdd")
        root, = [i for i in self.items() if i["native_name"] == "gdd.md"]
        draft = self.revise(root, DRAFT, "manual-a")
        self.revise(root, DRAFT + "!", "manual-b")
        payload = dict(kind="design", operation_id="create", text="Create UX", base_revision=0, thread_id=None)
        with self.assertRaisesRegex(ProjectError, "exact GDD"):
            self.request(project_chat.SEND_ROUTE, **payload)
        with self.assertRaisesRegex(ProjectError, "core loop"):
            self.request(project_chat.SEND_ROUTE, **payload, design_selection={"draft":root["version_id"]})
        self.assertEqual(len(self.calls), 2)
        seen = []

        def respond(work, _):
            work.transition("running", session_id="ses_" + work.task["task_id"])
            if work.design_flow:
                source, = work.design_flow.sources
                seen.append(work.design_flow.creator_context["guide"]["draft"]["version_id"])
                return {"text": json.dumps(dict(project_id=self.harbor["id"], base_revision=0,
                                                workflow_id="gds-ux", mode="create", source_id=source))}
            seen.append(work.workflow.documents[0].text)
            self.assertEqual(work.workflow.mode, "guided-ux")
            step = work.workflow.steps[-1]
            if work.workflow.completion_step(work.prompt):
                return fixture.gds.native_text("completed", step, artifacts=work.workflow.filenames)
            return fixture.gds.native_text("awaiting_answer", step, question="How should the dial behave?")

        self.api.adapters["opencode"] = respond
        turn = self.request(project_chat.SEND_ROUTE, **payload, design_selection={"draft":draft["version_id"]})["turn"]
        self.wait(self.api, turn["task"], "completed")
        result = self.request(project_chat.HISTORY_ROUTE, operation_id="create")["turn"]
        saved = self.wait(self.api, result["activity"], "awaiting_answer")
        self.assertEqual(seen, [draft["version_id"], DRAFT])
        resume = fixture.gds.GDSExecutionTests.resume
        with self.assertRaises(ProjectError):
            resume(self, self.api, saved, "wrong", "Spin", checkpoint_id="0" * 64)
        for i, step in enumerate(ux_progress.STEPS):
            self.assertEqual(saved["gds"]["checkpoint"]["step"], step)
            self.assertIn(ux_progress.LABELS[step], saved["gds"]["checkpoint"]["question"])
            if i == 0:
                retry = resume(self, self.api, saved, "clarify", "continue")
                saved = self.wait(self.api, retry, "awaiting_answer")
                self.assertEqual(saved["gds"]["checkpoint"]["step"], "actions")
            answer = resume(self, self.api, saved, "answer-" + step, "Dial " + step)
            saved = self.wait(self.api, answer, "completed" if i == 3 else "awaiting_answer")
        self.assertEqual(set(saved["gds"]["checkpoint"]["ux_decisions"]), set(ux_progress.STEPS))
        self.assertEqual(seen[1:], [DRAFT] * 6)
        paired = [i for i in self.items() if i["workflow_id"] == "gds-ux"]
        self.assertEqual({i["native_name"] for i in paired}, {"DESIGN.md", "EXPERIENCE.md"})
        self.assertEqual(len({i["result_id"] for i in paired}), 1)
        self.assertEqual(saved["gds"]["checkpoint"]["branch_input"]["members"][0]["version_id"], draft["version_id"])

    def test_parallel_branches_retain_exact_manual_root_and_groups(self):
        self.start()
        self.release("brief")
        self.release("seed", "gds-gdd")
        root, = [i for i in self.items() if i["native_name"]=="gdd.md"]
        draft = self.revise(root, DRAFT, "manual-a")
        source, = [i for i in self.request(EVENTS_ROUTE)["design_inputs"] if i["id"] != root["design_id"]]
        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "fixture-worker")
        pending = []
        for workflow in design_drafts.BRANCHES:
            intent = ExecutionIntent.from_payload(dict(self.scope(self.harbor), workflow_id=workflow,
                prompt="Design this branch", base_revision=0, source_id=source["id"], operation_id=workflow), resume=False)
            task, _ = store.register(intent)
            task = store.transition(task, "running", session_id="ses_" + task["task_id"])
            pending.append((task, workflow))
        second = self.revise(draft, DRAFT.replace("Tension", "Joy"), "manual-b")
        for task, workflow in pending:
            docs = store.load_workflow(task, fixture.gds.SyntheticRegistry()).documents
            self.assertEqual([d.text for d in docs], [DRAFT])
            evidence = gds_evidence_sources(task, docs, None)
            files = [{k: item[k] for k in ("source_id", "name", "sha256")} for item in evidence]
            result = {**gds_evidence_result(task, evidence, []), "workflow_step": "fixture",
                      "selected_source": {"id": source["id"], "files": files}}
            materials = tuple((name, "Synthetic " + name) for name in design_drafts.BRANCHES[workflow])
            store.complete(task, result, materials)
            items = [i for i in self.items() if i["task_id"] == task["task_id"]]
            self.assertEqual(len(items), len(materials))
            for item in items:
                lineage = self.original(item)["lineage"]
                self.assertEqual(lineage["gdd_version_id"], draft["version_id"])
                self.assertEqual({m["group_id"] for m in lineage["members"]}, {item["result_id"]})
                self.assertEqual([m["version_id"] for m in lineage["sources"]], [draft["version_id"]])
                self.assertNotIn(second["version_id"], json.dumps(lineage))
        self.change("UPDATE executor_gds SET checkpoint=json_remove(checkpoint,'$.branch_input') "
                    "WHERE workflow_id='gds-create-narrative'")
        self.assertFalse([i for i in self.items() if i["workflow_id"] == "gds-create-narrative"])
        self.assertTrue([i for i in self.items() if i["workflow_id"] == "gds-ux"])
        self.change("UPDATE executor_gds SET checkpoint=json_set(checkpoint,'$.branch_input.outputs[0]','wrong.md') "
                    "WHERE workflow_id='gds-ux'")
        self.assertFalse([i for i in self.items() if i["workflow_id"] == "gds-ux"])
        self.assertIn(draft["version_id"], {i["version_id"] for i in self.items()})

    def test_explicit_project_brief_and_revisions(self):
        self.start()
        with self.assertRaises(ProjectError) as missing:
            self.launch(self.api, "gds-gdd", "missing")
        self.assertEqual(missing.exception.code, "gdd_brief_required")
        self.assertEqual(self.calls, [])
        self.release("brief")
        brief, = self.items()
        self.release("first", "gds-gdd")
        revised = self.revise(brief, "Updated loop", "edit-brief")
        with self.assertRaises(ProjectError) as ambiguous:
            self.launch(self.api, "gds-gdd", "ambiguous")
        self.assertEqual(ambiguous.exception.code, "gdd_brief_ambiguous")
        with self.assertRaises(ProjectError) as stale:
            self.launch(self.api, "gds-gdd", "stale", brief_version="0"*64)
        self.assertEqual(stale.exception.code, "gdd_brief_changed")
        self.assertEqual(len(self.calls), 2)
        self.release("second", "gds-gdd", brief_version=brief["version_id"])
        self.release("third", "gds-gdd", brief_version=revised["version_id"])
        roots = {i["operation_id"]:i for i in self.items() if i["native_name"] == "gdd.md"}
        self.assertEqual(set(roots), {"first", "second", "third"})
        for name, item in roots.items():
            lineage = self.original(item)["lineage"]
            self.assertEqual(lineage["gdd_version_id"], item["version_id"])
            self.assertEqual({m["native_name"] for m in lineage["members"]},
                             {"gdd.md", "epics.md", "decision-log.md"})
            source, = lineage["sources"]
            original = revised if name == "third" else brief
            for key in ("version_id", "filename", "sha256", "artifact_id"):
                self.assertEqual(source[key], original[key])
        edit = self.revise(roots["second"], "New design", "edit-second")
        self.assertEqual(self.original(edit)["lineage"]["sources"][0]["version_id"], roots["second"]["version_id"])
        self.assertEqual(self.original(roots["first"])["lineage"]["sources"][0]["version_id"], brief["version_id"])
        with self.assertRaises(ProjectError) as replay:
            self.launch(self.api, "gds-gdd", "second", brief_version=revised["version_id"])
        self.assertEqual(replay.exception.code, "operation_conflict")
        self.change("UPDATE artifact_revision SET markdown='Changed' WHERE operation_id='edit-brief'")
        self.assertNotIn(roots["third"]["version_id"], {i["version_id"] for i in self.items()})
        self.assertEqual(self.original(roots["second"])["lineage"]["sources"][0]["version_id"], brief["version_id"])


if __name__ == "__main__":
    unittest.main()
