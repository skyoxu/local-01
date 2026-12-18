"""Shared parent scope from structural anchors through delivery matching (ADR-0047)."""

import json
from unittest import TestCase

import test_mechanics_focused_review as focused
from workbench import delivery_match, mechanics_evidence
from workbench.mechanics_anchors import AnchorMap
from workbench.tests.test_mechanics_patch import source


BODIES = {
    "paragraph": "  休息：恢复能量\n  摸牌：抽牌",
    "list": "  我方回合：\n  - 休息：恢复能量\n  - 摸牌：抽牌",
    "heading": "  ### 我方回合\n  休息：恢复能量\n  摸牌：抽牌",
    "table": "  | 动作 | 结果 |\n  | --- | --- |\n  | 休息 | 恢复能量 |\n  | 摸牌 | 抽牌 |",
    "code": "  ~~~\n  # literal\n  休息：恢复能量\n  摸牌：抽牌\n  ~~~",
}


class ScopeTests(TestCase):
    def test_condition_applies_across_block_boundaries_and_ends_on_dedent(self):
        text = "- 白天：\n\n" + "\n\n".join(BODIES.values()) + "\n\n- 其他\n  - 地图"
        anchors = AnchorMap(source(text), source(text.replace("白天", "夜晚")))
        sibling = text.splitlines().index("- 其他") + 1
        for n in anchors.old.keys:
            self.assertEqual(anchors._number(n), (None, "anchor_changed") if n < sibling else (n, None))

    def test_caption_scope_includes_peer_content_and_ends_at_next_caption(self):
        for kind, body in BODIES.items():
            if kind in ("heading", "list"):
                continue
            with self.subTest(kind=kind):
                text = "**白天：**\n\n" + body.replace("  ", "") + "\n探索：\n- 查看地图"
                anchors = AnchorMap(source(text), source(text.replace("白天", "夜晚")))
                end = len(text.splitlines())
                self.assertEqual(anchors._number(end), (end, None))
                for n in range(3, end - 1):
                    self.assertEqual(anchors._number(n), (None, "anchor_changed"))

    def test_mode_parent_is_shared_by_evidence_and_revision_for_all_block_types(self):
        for caption, mode in (("白天模式", "白天"), ("模式：白天", "白天"),
                              ("Day mode", "day"), ("Mode: Day", "day")):
            for kind, body in BODIES.items():
                with self.subTest(caption=caption, kind=kind):
                    text = caption + "\n\n" + body + "\n\n探索模式\n- 查看地图"
                    anchors = AnchorMap(source(text), source(text.replace(caption, "夜晚模式")))
                    before = mechanics_evidence._claim_scopes(anchors.old.lines)
                    after = mechanics_evidence._claim_scopes(anchors.new.lines)
                    end = len(text.splitlines())
                    self.assertIsNone(after[2][1])
                    for n in range(3, 3 + len(body.splitlines())):
                        self.assertEqual((before[n][1], after[n][1]), (mode, "夜晚"))
                        self.assertEqual(anchors._number(n), (None, "anchor_changed"))
                    self.assertIsNone(after[end - 2][1])
                    self.assertEqual(after[end][1], "探索")
                    self.assertEqual(anchors._number(end), (end, None))

    def test_mode_survives_regular_captions_but_ends_at_next_mode_or_heading(self):
        text = "白天模式\n休息：\n- 恢复能量\n\n行动：\n- 抽牌\n模式：战斗\n- 出击\n## 地图\n- 查看"
        anchors = AnchorMap(source(text), source(text.replace("白天", "夜晚")))
        self.assertEqual({n for n in anchors.old.keys if anchors._number(n)[1]}, {1, 2, 3, 5, 6})
        self.assertEqual(anchors.review_candidates([6]), {1, 5, 6})
        modes = mechanics_evidence._claim_scopes(anchors.new.lines)
        self.assertEqual([modes[n][1] for n in (3, 6, 8, 10)], ["夜晚", "夜晚", "战斗", None])

    def test_mode_boundaries_ignore_literals_and_preserve_unrelated_sections(self):
        text = ("白天模式\n操作：\n- 收获\n~~~\n\n夜晚模式\n~~~\n- 播种\n"
                "  模式：战斗\n  - 出击\n- 休息\n## 地图\n- 查看")
        anchors = AnchorMap(source(text), source(text.replace("白天", "雨天")))
        modes = mechanics_evidence._claim_scopes(anchors.old.lines)
        for n in (3, 8, 11):
            self.assertEqual(modes[n][1], "白天")
            self.assertEqual(anchors._number(n), (None, "anchor_changed"))
        self.assertEqual(modes[10][1], "战斗")
        self.assertIsNone(modes[13][1])
        self.assertEqual(anchors._number(13), (13, None))
        literal = AnchorMap(source(text), source(text.replace("夜晚", "晴天")))
        self.assertEqual(literal._number(8), (8, None))

    def test_wrapped_condition_includes_the_first_line_and_stops_at_its_peer(self):
        text = "仅在白天且\n能量充足时：\n- 收获\n探索：\n- 地图"
        anchors = AnchorMap(source(text), source(text.replace("白天", "夜晚")))
        self.assertEqual(anchors._number(3), (None, "anchor_changed"))
        self.assertEqual(anchors.review_candidates([3]), {1, 2, 3})
        self.assertEqual(anchors._number(5), (5, None))

    def test_edited_row_does_not_become_a_parent_of_other_rows(self):
        text = "- 条件：\n" + BODIES["table"] + "\n  | 地点 | 次数 |\n  | --- | --- |\n  | 交易 | 一次 |"
        edited = AnchorMap(source(text), source(text.replace("恢复能量 |", "恢复能量 | 额外内容")))
        self.assertEqual(edited._number(4), (None, "anchor_changed"))
        self.assertEqual(edited._number(5), (5, None))
        renamed = AnchorMap(source(text), source(text.replace("动作", "行为")))
        self.assertEqual(renamed._number(5), (None, "anchor_changed"))
        self.assertEqual(renamed._number(8), (8, None))

    def test_movement_preserves_scope_but_changing_a_nested_heading_stays_local(self):
        text = "## Rules\n- time\n  ### turn\n  - draw\n- other\n  - keep"
        moved = AnchorMap(source(text), source("# Title\n" + text))
        self.assertEqual(moved._number(4), (5, None))
        changed = AnchorMap(source(text), source(text.replace("turn", "phase")))
        self.assertEqual(changed._number(4), (None, "anchor_changed"))
        self.assertEqual(changed._number(6), (6, None))


def response(text, identity, period, *, original=False, complete=True):
    def fact(key, kind, quote, *links):
        number = next(i for i, line in enumerate(text.splitlines(), 1) if quote in line)
        return dict(id=key, kind=kind, status="explicit", detail=None, quantity_id=None,
                    depends_on=list(links), source_refs=[focused.reference(number, quote, identity)])

    facts = [] if original else [fact("time", "condition", period)]
    if complete:
        facts.extend([fact("rest", "trigger", "休息"), fact("gain", "result", "恢复能量", "rest"),
                      fact("draw", "result", "抽牌", "gain")])
    groups = [dict(id="phase", title=period+"效果", facts=facts)]
    if original:
        groups.append(dict(id="map", title="地图", facts=[fact("map_view", "result", "查看地图")]))
    return json.dumps(dict(mechanisms=groups, quantities=[]))


class ReviewTests(TestCase):
    def test_parent_only_reply_cannot_promote_stale_children(self):
        for kind, body in BODIES.items():
            with self.subTest(kind=kind):
                self.check_review(body, complete=False)

    def test_explicit_recheck_restores_matching_for_this_revision_only(self):
        for kind, body in BODIES.items():
            with self.subTest(kind=kind):
                self.check_review(body, complete=True)

    def test_mode_only_reply_cannot_promote_old_effects_but_full_recheck_can(self):
        for caption in ("白天模式", "模式：白天"):
            for complete in (False, True):
                with self.subTest(caption=caption, complete=complete):
                    self.check_review(BODIES["table"], complete=complete, caption=caption)

    def check_review(self, body, *, complete, caption="- 白天："):
        case = focused.FocusedRevisionTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        text = caption + "\n\n" + body + "\n\n## 探索\n- 查看地图"
        identity = case.edit(text, 0)
        first = case.start(identity, 1, "day")
        doc = case.store.load_mechanics(first)
        case.store.complete(first, doc.project(first, response(text, identity, "白天", original=True)))
        revised = text.replace("白天", "夜晚")
        changed = case.edit(revised, 1)
        states = {f["id"]: f["evidence_status"] for g in case.result(first)["mechanisms"] for f in g["facts"]}
        self.assertEqual(states, dict(rest="needs_review", gain="needs_review", draw="needs_review",
                                      map_view="verified"))
        task = case.start(changed, 2, "night", review_task_id=first["task_id"])
        doc = case.store.load_mechanics(task)
        prompt = json.loads(doc.prompt("").split("\n", 1)[1])
        lines = dict(prompt["lines"])
        self.assertEqual(lines[1], revised.splitlines()[0])
        for n, line in enumerate(revised.splitlines(), 1):
            if any(word in line for word in ("休息", "摸牌", "我方回合", "动作")):
                self.assertEqual(lines[n], line)
            if "探索" in line or "地图" in line:
                self.assertNotIn(n, lines)
        case.store.complete(task, doc.project(task, response(revised, changed, "夜晚", complete=complete)))
        saved = case.result(task)
        self.assertEqual(bool(saved["review_lines"]), not complete)
        self.assertEqual(saved["mechanisms"][0]["title"], "夜晚效果" if complete else "白天效果")
        self.assertEqual(case.result(first)["mechanisms"][0]["title"], "白天效果")
        src = dict(id=changed, revision=2, sha256=doc.document.sha256, filename=doc.document.name)
        pins, options, gaps = {}, {"mechanics": {}, "pillars": {}}, []
        with case.index.project_observation("Modes", case.pid) as (db, *_):
            delivery_match._mechanics(db, case.store.scope, src, doc.document, pins, options, gaps,
                                      True, {}, None, False)
        if complete:
            self.assertEqual(pins["mechanics"]["id"], saved["result_id"])
        else:
            self.assertNotIn("mechanics", pins)
            self.assertFalse(options["mechanics"])
