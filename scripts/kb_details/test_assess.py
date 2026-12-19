# ADR-0053. Count incremental advice separately from evidence on the quoted lines.
import unittest
from unittest.mock import patch

from scripts.kb_details import runner, assess
from scripts.kb_replay import run
from workbench.tests.test_kb_evaluation import sample, stub


def pair(knowledge):
    def lookup(item):
        result=stub(item)
        if knowledge:
            result['items'][0].update(status='hit', candidates=[dict(source='gdi',comparison='different_effect')])
        for entry in result['items']:
            entry.update(truncated=False)
        return result
    with runner.detail_process():
        obj=run.worker(sample(),lookup)
    obj['input']=dict(size='small',game='deck',status='completed')
    prior=dict(status='completed',candidate='pass',rules=2,answer_sha256=obj['A']['answer_sha'],
               explicit=1,refs=1,valid_refs=1,anchored=1,raw_facts=1,line_hits=2)
    return obj,prior


class ScoreTests(unittest.TestCase):
    def test_no_double_credit_for_source_check_or_partial_span(self):
        for added in [False,True]:
            obj,prior=pair(added)
            result=assess.measure(obj,prior,[range(1,2),range(1,3)])['metrics']
            self.assertEqual((result['A_span_all'],result['B_span_all'],result['A_span_any']),(1,1,2))
            self.assertEqual((result['a_signals'],result['b_signals'],result['changed_signals']),(1,1,0))
            self.assertEqual(result['changed_questions'],int(added))
            self.assertEqual(result['question_change_details'],int(added))
            self.assertEqual(result['hit_details'],int(added))
            self.assertEqual(result['B_valid'],1)

    def test_mismatched_answers_cannot_be_compared(self):
        obj,prior=pair(False)
        prior['answer_sha256']='other'
        with self.assertRaisesRegex(ValueError,'answer_changed'):
            assess.measure(obj,prior,[range(1,2),range(1,3)])

    def test_no_scoring_without_frozen_manifest(self):
        with patch.object(assess.score,'citations',side_effect=AssertionError):
            with self.assertRaises(FileNotFoundError):
                assess.calculate('details-unit-test-absent')
