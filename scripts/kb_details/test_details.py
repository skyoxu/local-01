# ADR-0047/0053. Synthetic inputs exercise reviewer attribution and worker isolation.
from copy import deepcopy
import json
import unittest

from scripts.kb_details import runner, worker
from scripts.kb_replay import run
from workbench.tests.test_kb_evaluation import sample, stub


class DetailTests(unittest.TestCase):
    def test_one_bad_neighbor_does_not_erase_a_valid_fact_or_add_knowledge(self):
        data = sample()
        raw = json.loads(data['answer'])
        facts = raw['mechanisms'][0]['facts']
        other = deepcopy(facts[0])
        other['source_refs'][0]['line'] = 2
        facts.append(other)
        data['answer'] = json.dumps(raw)
        with runner.detail_process():
            pair = run.worker(data, stub)
        self.assertEqual(pair['probes'],run.DENIED)
        self.assertEqual(pair['A']['counts']['explicit'],2)
        self.assertEqual(pair['A']['counts']['valid'],1)
        self.assertEqual(pair['A']['counts']['invalid_citation'],1)
        self.assertEqual(pair['A']['details'],pair['B']['details'])
        self.assertEqual(pair['A']['source_checks'][0][2][0]['kind'],'omission')
        self.assertNotIn('batches',pair['A'])
        self.assertEqual(len(pair['B']['batches'][0]['items']),1)

    def test_no_lookup_with_invalid_json_or_unissued_ref(self):
        data = sample()
        raw = json.loads(data['answer'])
        raw['mechanisms'][0]['facts'][0]['source_refs']=[dict(line=1,ref='0000000000000000')]
        with runner.detail_process():
            for answer in ['{',json.dumps(raw)]:
                pair = run.worker(dict(data,answer=answer),lambda _: self.fail())
                self.assertFalse(pair['requests'])

    def test_repeated_field_and_duplicate_quote_are_not_silent_passes(self):
        data = sample()
        raw = json.loads(data['answer'])
        refs = raw['mechanisms'][0]['facts'][0]['source_refs']
        refs.append(refs[0])
        data['answer']='{"quantities": [],'+json.dumps(raw)[1:]
        result = worker.observe(data)
        self.assertEqual(result['counts']['duplicates'],1)
        self.assertEqual(result['counts']['invalid_citation'],1)
        self.assertEqual(result['lines'],[])

    def test_candidate_question_is_different_from_local_check(self):
        def alternate(item):
            result=stub(item)
            result['items'][0].update(status='hit', candidates=[dict(comparison='different_effect',source='ogm')])
            return result
        with runner.detail_process():
            pair=run.worker(sample(), alternate)
        b=pair['B']['batches'][0]['items'][0]
        self.assertEqual(b['origin'],'candidate')
        self.assertTrue(b['question'])
        self.assertFalse(pair['A']['source_checks'][0][3])
        self.assertEqual(pair['A']['source_checks'][0][2], b['findings'])
