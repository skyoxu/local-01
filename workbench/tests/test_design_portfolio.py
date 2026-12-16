"""Verify E03.2 portfolio provenance on deterministic records (ADR-0011, AD-1, AD-4)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from workbench.design_projection import _result_id, gds_evidence_sources
from workbench.execution import ExecutionIntent, ExecutionStore
from workbench.gds_sources import _source_id, select_design_input
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex
from workbench.tests.gds_publication_fixture import link_brief


VISUAL = "青灰浓雾中用橙色灯带标记安全航线。"
INTERACTION = "确认时闪动一次，界面显示实际盐币扣款。"
GDD = (f"# 𠮷雾港\r\n\r\n## 视觉方向\r\n{VISUAL}\r\n\r\n## 交互反馈\r\n{INTERACTION}\r\n"
       "## 航线\r\n核心循环：规划与航行\r\n主要机制：雾中转向\r\n目标体验：探索\r\n")
UX = (("DESIGN.md", "---\ntitle: Metadata title\nstatus: fixture\n---\n# Visual Direction\nShow the route in amber.\n"),
      ("EXPERIENCE.md", "---\ntitle: Metadata title\nstatus: fixture\n---\n# Interaction\nConfirm the route to see the cost.\n"))
FIXTURES = Path(__file__).resolve().parents[2] / "logs" / "local01" / "verification"


class DesignPortfolioTests(unittest.TestCase):
    def setUp(self):
        FIXTURES.mkdir(parents=True, exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=FIXTURES, prefix="portfolio-test-")))
        self.workspace = uuid4().hex
        self.index = ProjectIndex(self.root / "projects", self.workspace)

    def project(self, name):
        project = self.index.create(name)["project"]
        owner = {"name": name, "project_id": project["id"]}
        self.intake(owner, "base", GDD, 0)
        return owner, self.current(name)

    def current(self, name):
        return self.index.open(name)["project"]["design_inputs"][-1]

    def intake(self, owner, operation, text, base):
        submission = IntakeSubmission(operation, base, IntakeContent.txt("design.txt", text.encode("utf-8")))
        return self.index.submit_intake(owner["name"], owner["project_id"], submission)

    def query(self, owner, source, store=None):
        store = self.store(owner) if store is None else store
        return store.portfolio({**owner, "source_id": source["id"], "source_revision": source["revision"]})

    def store(self, owner, workspace=None):
        return ExecutionStore(self.index, owner["name"], owner["project_id"],
                              workspace or self.workspace, self.root, "worker")

    def save_pair(self, owner, source, *, materials=UX, operation="ux", before_publish=None):
        store = self.store(owner)
        link_brief(store, source)
        self.index.set_executor(owner["name"], owner["project_id"], "codex")
        intent = ExecutionIntent.from_payload(
            {**owner, "operation_id": operation, "base_revision": source["revision"], "prompt": "Synthetic counterpart",
             "workflow_id": "gds-ux", "source_id": source["id"]}, resume=False,
        )
        task, _ = store.register(intent)
        task = store.transition(task, "running", session_id="deterministic-fixture")
        with self.index.project_transaction(owner["name"], owner["project_id"]) as (db, _):
            documents = select_design_input(db, owner["project_id"], source["revision"], source["id"], self.workspace)
        source_refs = gds_evidence_sources(task, documents, None)
        result = {
            "result_id": _result_id(task), "base_revision": source["revision"], "source_contract": 1,
            "workflow_step": "SKILL.md", "records": [], "record_count": 0,
            "selected_source": {"id": source["id"], "files": [
                {key: ref[key] for key in ("source_id", "name", "sha256")} for ref in source_refs]},
            "invocation": {"entry_point": "local01-gds-adapter", "executor": "codex", "workflow": "gds-ux",
                           "proof": "codex_native_rollout", "skill_sha256": "a" * 64},
        }
        if before_publish is not None:
            before_publish()
        store.complete(task, result, materials)
        return task

    def test_matches_exact_originals_and_keeps_old_native_pair_in_its_history(self):
        owner, source = self.project("Harbor")
        absent = self.query(owner, source)
        self.assertEqual(absent["evidence_status"], "current")
        self.assertEqual(absent["ux_options"], [])
        refs = [absent["gdd"][key][0] for key in ("visual", "interaction")]
        self.assertEqual([ref["excerpt"] for ref in refs], [VISUAL, INTERACTION])
        for ref in refs:
            self.assertEqual(ref["sha256"], absent["source"]["sha256"])
            self.assertEqual(GDD[ref["start"]:ref["end"]], ref["excerpt"])

        task = self.save_pair(owner, source)
        pair, = self.query(owner, source)["ux_options"]
        self.assertEqual(pair["source"]["id"], source["id"])
        self.assertEqual((pair["task_id"], pair["operation_id"]), (task["task_id"], task["operation_id"]))
        for artifact, (filename, text) in zip(pair["artifacts"], UX):
            self.assertEqual(artifact["name"], filename)
            for ref in artifact["excerpts"]:
                self.assertEqual((ref["sha256"], ref["source_id"]), (artifact["sha256"], artifact["id"]))
                self.assertEqual(text[ref["start"]:ref["end"]], ref["excerpt"])

        self.intake(owner, "revision", GDD.replace("橙色", "白色"), 1)
        latest = self.query(owner, self.current(owner["name"]))
        self.assertEqual((latest["evidence_status"], latest["ux_options"]), ("current", []))
        self.assertIn("白色", latest["gdd"]["visual"][0]["excerpt"])
        older = self.query(owner, source)
        self.assertEqual((older["evidence_status"], older["ux_options"]), ("historical", [pair]))

    def test_late_ux_remains_in_original_task_history_and_out_of_selectable_pairs(self):
        owner, source = self.project("Harbor")
        on_time = self.save_pair(owner, source, operation="on-time-ux")
        pair, = self.query(owner, source)["ux_options"]

        def advance():
            self.index.submit_intake(owner["name"], owner["project_id"], IntakeSubmission(
                "chat-advanced", 1, IntakeContent.chat("A newer design discussion."),
            ))

        late = self.save_pair(owner, source, operation="late-ux", before_publish=advance)
        current = self.query(owner, source)
        self.assertEqual((current["evidence_status"], current["ux_options"]), ("current", [pair]))
        stored = self.store(owner).parent_history({**owner, "task_id": late["task_id"]})
        self.assertEqual({artifact["name"] for artifact in stored["artifacts"]}, {"DESIGN.md", "EXPERIENCE.md"})
        for artifact in stored["artifacts"]:
            self.assertEqual((artifact["publication"], artifact["current_revision"]), ("late", False))
            self.assertEqual((artifact["task_id"], artifact["operation_id"], artifact["source_id"]),
                             (late["task_id"], "late-ux", source["id"]))
        self.intake(owner, "new-draft", GDD + "\n# New design", 2)
        historical = self.query(owner, source)
        self.assertEqual((historical["evidence_status"], historical["ux_options"]), ("historical", [pair]))
        self.assertEqual(pair["task_id"], on_time["task_id"])
        self.assertEqual(self.query(owner, self.current("Harbor"))["ux_options"], [])

    def test_rejects_mixed_operations_incomplete_artifacts_and_forged_provenance(self):
        mutations = {
            "wrong-manifest": ("UPDATE artifact_group SET manifest='{}'", ()),
            "missing-manifest": ("DELETE FROM artifact_group", ()),
            "missing-record-fields": ("UPDATE executor_parent_result SET payload=json_remove(payload, '$.records')", ()),
            "mixed-operation": ("UPDATE executor_gds_candidate SET operation_id='other' WHERE artifact_name='EXPERIENCE.md'", ()),
            "missing-companion": ("DELETE FROM executor_gds_candidate WHERE artifact_name='EXPERIENCE.md'", ()),
            "companion-from-another-revision": ("UPDATE executor_gds_candidate SET base_revision=4 WHERE artifact_name='EXPERIENCE.md'", ()),
            "companion-bytes-changed": ("UPDATE executor_gds_candidate SET markdown='different' WHERE artifact_name='EXPERIENCE.md'", ()),
            "unconfirmed-attempt": ("DELETE FROM executor_attempt WHERE task_id=?", ("task",)),
            "unconfirmed-session": ("UPDATE executor_task SET session_id=NULL WHERE task_id=?", ("task",)),
            "unverified-native": ("UPDATE executor_parent_result SET payload=json_set(payload, '$.invocation.proof', 'fixture')", ()),
            "unverified-source": ("UPDATE executor_parent_result SET payload=json_set(payload, '$.selected_source.id', 'different')", ()),
            "unverified-source-file": ("UPDATE executor_parent_result SET payload=json_set(payload, '$.selected_source.files[0].sha256', 'other')", ()),
            "unverified-artifact-ref": ("UPDATE executor_parent_result SET payload=json_set(payload, '$.candidate_refs[0].id', 'other')", ()),
        }
        for name, (sql, params) in mutations.items():
            with self.subTest(name=name):
                owner, source = self.project(name)
                task = self.save_pair(owner, source)
                with self.index.project_transaction(owner["name"], owner["project_id"]) as (db, _):
                    db.execute(sql, (task["task_id"],) if params else ())
                report = self.query(owner, source)
                self.assertEqual(report["ux_options"], [])
                self.assertEqual(report["gdd"]["visual"][0]["excerpt"], VISUAL)

    def test_does_not_join_foreign_projects_competing_intake_or_foreign_workspaces(self):
        owner, source = self.project("Harbor")
        other, other_source = self.project("Other")
        self.save_pair(owner, source)
        competing = self.intake(owner, "competing", GDD.replace("橙色", "红色"), 0)
        self.assertEqual(competing["status"], "competing")
        other_id = _source_id(owner["project_id"], "intake", competing["source"]["id"])
        with self.assertRaisesRegex(ProjectError, "this project and revision"):
            self.query(owner, {**source, "id": other_id})
        with self.assertRaisesRegex(ProjectError, "this project and revision"):
            self.query(other, source)
        self.assertEqual(self.query(other, other_source)["ux_options"], [])
        self.assertEqual(self.query(owner, source, self.store(owner, workspace="different-workspace"))["ux_options"], [])

    def test_plain_labels_narrative_and_other_sections_preserve_exact_boundaries(self):
        owner, _ = self.project("Plain")
        lines = [
            "# 雾港",
            "画面采用青灰底色。",
            "玩家按确认键后，界面显示盐币费用。",
            "",
            "视觉方向：",
            "远处的灯使用暖色。",
            "",
            "经济系统",
            "此段只描述货币产出。",
            "交互反馈",
            "确认后响起一声提示音。",
            "剧情设定：",
            "这段描述角色童年。",
            "Visual direction: Use amber outlines.",
            "## Art direction",
            "Signal icons use three levels of contrast.",
            "### Project Scope",
            "This section defines schedule constraints.",
            "## Interaction",
            "The player sees a charge before confirming.",
        ]
        source_text = "\r\n".join(lines) + "\r\n"
        self.intake(owner, "plain-source", source_text, 1)
        view = self.query(owner, self.current(owner["name"]))
        expected = {"visual": [2, 6, 14, 16], "interaction": [3, 11, 20]}
        for kind, refs in view["gdd"].items():
            self.assertEqual([ref["line"] for ref in refs], expected[kind])
            for ref in refs:
                self.assertEqual(ref["excerpt"], source_text[ref["start"]:ref["end"]])

    def test_inline_sections_and_combined_gds_heading_do_not_mix_their_bodies(self):
        owner, _ = self.project("Combined")
        lines = [
            "# 雾港",
            "画面风格为淡灰，船灯使用暖色。",
            "视觉方向：为安全航线保留橙色标记。",
            "灯塔用轮廓区分远近。",
            "世界设定：两座城市由旧商路相连。",
            "画面使用红灯区分角色家族。",
            "交互反馈：确认后界面提示实际费用。",
            "再次确认时响一声短音。",
            "## Art and Audio Direction",
            "Show the beacon through an amber halo.",
            "### Audio and Music",
            "Use a bell when a ship reaches the pier.",
            "### Art Style",
            "Keep sail silhouettes recognizable.",
            "## Technical Specifications",
            "Avoid heavy post processing.",
        ]
        source_text = "\r\n".join(lines) + "\r\n"
        self.intake(owner, "combined-source", source_text, 1)
        view = self.query(owner, self.current(owner["name"]))
        expected = {"visual": [2, 3, 4, 10, 14], "interaction": [7, 8]}
        for kind, refs in view["gdd"].items():
            self.assertEqual([ref["line"] for ref in refs], expected[kind])
            self.assertTrue(all(ref["excerpt"] == source_text[ref["start"]:ref["end"]] for ref in refs))


    def test_combined_direction_excludes_audio_code_and_inline_technical_body(self):
        owner, _ = self.project("Visual boundary")
        lines = [
            "## Art and Audio Direction",
            "Play the soundtrack during entry.",
            "An amber light marks each successful signal.",
            "The chime and blue light share onset.",
            "\x60\x60\x60\x60example",
            "\x60\x60\x60",
            "Code example: render a bright panel.",
            "\x60\x60\x60\x60",
            "技术规格：最低 8GB。",
            "Use a blue screen during graphics debugging.",
            "Minimum resolution is still open.",
            "交互反馈：玩家确认后显示代价。",
        ]
        text = "\r\n".join(lines) + "\r\n"
        self.intake(owner, "visual-boundary", text, 1)
        view = self.query(owner, self.current(owner["name"]))
        self.assertEqual([ref["line"] for ref in view["gdd"]["visual"]], [3, 4])
        self.assertEqual([ref["line"] for ref in view["gdd"]["interaction"]], [12])

    def test_atx_heading_keeps_inline_direction_at_the_original_offsets(self):
        owner, _ = self.project("Inline ATX")
        lines = [
            "## 视觉方向：用暖色突出航线。",
            "## 交互反馈：确认时显示本次费用。",
            "## Feedback: Show whether the charge succeeded.",
            "## Art and Audio Direction: Use a bell at the pier.",
            "## 技术规格：最低 8GB。",
            "## Visual Direction",
        ]
        text = "\r\n".join(lines) + "\r\n"
        self.intake(owner, "inline-atx", text, 1)
        view = self.query(owner, self.current(owner["name"]))
        for kind, numbers in {"visual": [1], "interaction": [2, 3]}.items():
            refs = view["gdd"][kind]
            self.assertEqual([ref["line"] for ref in refs], numbers)
            for ref, line in zip(refs, numbers):
                self.assertEqual(ref["excerpt"], lines[line - 1])
                self.assertEqual(text[ref["start"]:ref["end"]], ref["excerpt"])

    def test_ux_front_matter_ignores_empty_mapping_keys_and_list_variants(self):
        owner, source = self.project("YAML lists")
        visual = "---\n# Metadata\ntags:\n- 视觉方向：忽略元数据。\n---\nVisual direction: Use warm beacons.\n"
        interaction = (
            "---\ntags:\n  - 交互反馈：忽略元数据。\naliases: [route, draft]\n...\n\n"
            "Interaction: Show the fee before charging.\n"
        )
        materials = (("DESIGN.md", visual), ("EXPERIENCE.md", interaction))
        self.save_pair(owner, source, materials=materials)
        pair, = self.query(owner, source)["ux_options"]
        for artifact, (_, text), number in zip(pair["artifacts"], materials, (6, 7)):
            ref, = artifact["excerpts"]
            self.assertEqual(ref["line"], number)
            self.assertEqual(ref["excerpt"], text.splitlines()[number - 1])
            self.assertEqual(ref["excerpt"], text[ref["start"]:ref["end"]])

    def test_unclosed_opening_separator_does_not_hide_direction(self):
        owner, _ = self.project("Unclosed metadata")
        text = "---\ntags:\n## Visual Direction: Use amber for the return route.\n"
        self.intake(owner, "unclosed-metadata", text, 1)
        ref, = self.query(owner, self.current(owner["name"]))["gdd"]["visual"]
        self.assertEqual((ref["line"], ref["excerpt"]), (3, text.splitlines()[2]))

    def test_native_chinese_control_sections_preserve_original_positions(self):
        # ADR-0031/32. Only native interaction documents assign these generic section names.
        owner, source = self.project("Control response")
        headers = ["基础操作", "组件行为", "状态与切换", "战斗反馈", "信息架构"]
        text = "# Prototype\n" + "".join(f"## {h}\n- **手牌：**选中显示费用，能量不足则禁用出牌。\n" for h in headers)
        text += "## 玩法规则\n点击显示外部内容。\n"
        self.save_pair(owner, source, materials=(UX[0], ("EXPERIENCE.md", text)))
        pair, = self.query(owner, source)["ux_options"]
        refs = pair["artifacts"][1]["excerpts"]
        self.assertEqual([r["line"] for r in refs], [3, 5, 7, 9, 11])
        for ref in refs:
            self.assertEqual(text[ref["start"]:ref["end"]], ref["excerpt"])

    def test_native_control_section_does_not_validate_placeholder_or_unrelated_text(self):
        owner, source = self.project("No control response")
        text = "## 基础操作\n待定\n## 战斗反馈\n故事发生在港口。\n## 组件行为\n```\n点击显示费用。\n```\n"
        self.save_pair(owner, source, materials=(UX[0], ("EXPERIENCE.md", text)))
        pair, = self.query(owner, source)["ux_options"]
        self.assertEqual(pair["artifacts"][1]["excerpts"], [])

    def test_native_pair_without_category_keeps_originals_and_reports_no_excerpt(self):
        owner, source = self.project("Unclassified UX")
        originals = (("DESIGN.md", "# Overview\nData arrives with the local project.\n"),
                     ("EXPERIENCE.md", "# Overview\nThe procedural outline is pending.\n"))
        task = self.save_pair(owner, source, materials=originals)
        pair, = self.query(owner, source)["ux_options"]
        self.assertEqual([artifact["excerpts"] for artifact in pair["artifacts"]], [[], []])
        history = self.store(owner).parent_history({**owner, "task_id": task["task_id"]})
        self.assertEqual([(artifact["name"], artifact["markdown"]) for artifact in history["artifacts"]], list(originals))

    def test_ux_excerpt_prefers_document_body_to_metadata_and_title(self):
        owner, source = self.project("UX")
        self.save_pair(owner, source)
        pair, = self.query(owner, source)["ux_options"]
        expected = ["Show the route in amber.", "Confirm the route to see the cost."]
        for artifact, line in zip(pair["artifacts"], expected):
            self.assertEqual([ref["excerpt"] for ref in artifact["excerpts"]], [line])
            self.assertEqual(artifact["excerpts"][0]["line"], 6)
