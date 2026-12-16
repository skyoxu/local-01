"""ADR-0041. Reference selection is scoped data access, never an action."""

import unittest

from workbench import child_bridge as bridge, project_chat_context as context


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(kind="design", sequence=1, operation_id="a", title="骰子", workflow_id="gds-gdd")
        self.b = dict(self.a, sequence=2, operation_id="b", title="地图", workflow_id="gds-ux")
        self.guard = dict(discussion_slot="design", discussion_child="b")

    def choose(self, text, items=None, guard=None):
        return bridge.select(items or [self.a, self.b], text, guard, context._QUESTION, context._KINDS)

    def test_user_named_child_overrides_active_child_and_duplicate_titles_need_disambiguation(self):
        self.assertIs(self.choose("读取子会话骰子", guard=self.guard), self.a)
        self.assertIs(self.choose("看看设计稿子会话"), self.a)
        self.assertIsNone(self.choose("读取子会话", guard=self.guard))
        twin = dict(self.a, sequence=3, operation_id="c")
        self.assertIsNone(self.choose("读取子会话骰子", [self.a, twin]))
        self.assertIs(self.choose("读取 GDD 创作 · 骰子 · 3", [self.a, twin]), twin)
        self.assertIsNone(self.choose("地图怎么样"))
        self.assertIs(self.choose("我的新想法", guard=self.guard), self.b)
        self.assertIsNone(self.choose("我的新想法", guard=dict(self.guard, discussion_child="other")))

    def test_only_bounded_terminal_feedback_is_advisory(self):
        for label, kind in (("更新问题", "update"), ("问题已过时", "stale"), ("建议回复", "answer"), ("恢复原问题", "restore")):
            self.assertEqual(bridge.feedback("Answer.\n" + label + "： New topic?\n"), {"kind": kind, "text": "New topic?"})
        for invalid in ("Update.", "建议回复： ", "更新问题：token=private", "Quoted 更新问题：Hi",
                        "更新问题：Hi\nLater.", "问题已过时：" + "a" * 601):
            self.assertIsNone(bridge.feedback(invalid))

    def test_read_overview_omits_private_lines(self):
        row = dict(candidate_id="one", artifact_name="brief.md", markdown="Loop.\ntoken=hidden\nDetails.")
        self.assertEqual(bridge.broader("读取子会话", [row], [])["artifacts"][0]["excerpt"], "Loop.\nDetails.")
        self.assertEqual(bridge.broader("Unrelated question?", [row], []), {"evidence_missing": True})
