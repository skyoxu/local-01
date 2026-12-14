"""AD-9, ADR-0031. Live structured turn fields are never a native transcript."""

from types import SimpleNamespace
import unittest

from workbench.execution_answers import AnswerPreviews, _question


class QuestionPreviewTests(unittest.TestCase):
    def test_split_question_and_no_trailing_or_nested_data(self):
        self.assertEqual(_question(r'{"question":"\u6e38\u620f\u9'), "游戏")
        self.assertEqual(_question(r'{"step":"now","question":"a\\b\"c","records":"private"}'), 'a\\b"c')
        self.assertEqual(_question(' {"step": {"question":"internal"} , "question" : "Which'), "Which")
        for other in ['{"question":null}', '{"records":[{"question":"internal"}]}',
                      'log {"question":"internal"}', '{"status":"question"}', '{"question":"']:
            self.assertIsNone(_question(other))

    def test_open_question_bound_to_generation_and_removed_even_on_failure(self):
        previews = AnswerPreviews()
        task = dict(role="design-child", executor="opencode", task_id="brief", operation_id="first", run=dict(generation=1))
        scope = ("workspace", "one")
        work = SimpleNamespace(store=SimpleNamespace(scope=scope), task=task, workflow=True)
        def adapter(work, _):
            work.reply_delta('{"question":"Why')
            self.assertEqual(previews.current(scope, task), "Why")
            self.assertIsNone(previews.current(("workspace", "two"), task))
            self.assertIsNone(previews.current(scope, dict(task, run=dict(generation=2))))
            work.reply_delta(' retry?","raw":"details"}')
            self.assertEqual(previews.current(scope, task), "Why retry?")
            raise ValueError("interrupted")
        with self.assertRaisesRegex(ValueError, "interrupted"):
            previews.run(adapter, work, None)
        self.assertIsNone(previews.current(scope, task))
