"""ADR-0053. No model, no external calls, no production workspace."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.kb_replay import prepare, run, score


def stub(item):
    rows = [dict(id=q['id'], status='zero_hit', searched=2183, candidates=[], truncated=False)
            for q in item['items']]
    return dict(run.RECEIPT, status='batch', items=rows, id=item['id'])


def sample():
    gdd = 'When the vault opens, you gain one card.'
    ref = dict(source_id=prepare.digest(gdd.encode()), line=1, quote='you gain one card')
    fact = dict(id='draw', kind='result', status='explicit', detail=None, quantity_id=None,
                depends_on=[], source_refs=[ref])
    answer = dict(mechanisms=[dict(id='deck', title='Deck', facts=[fact])], quantities=[])
    return dict(name='deck.md', gdd=gdd, answer=json.dumps(answer), fragments=[])


class Isolation(unittest.TestCase):
    def test_sealed_single_sample_keeps_input_and_questions_out_of_base_arm(self):
        data = sample()
        result = run.worker(data, stub)
        self.assertEqual(result['probes'], run.DENIED)
        self.assertEqual(result['A']['status'], 'valid')
        self.assertEqual(result['A']['projection_sha'], result['B']['projection_sha'])
        self.assertNotIn('batches', result['A'])
        self.assertEqual(result['B']['batches'][0]['items'][0]['findings'][0]['basis'], 'source')

    def test_rejected_projection_is_not_queried(self):
        result = run.worker(dict(sample(), answer='{}'), lambda _: self.fail())
        self.assertEqual(result['A']['status'], 'invalid_result')
        self.assertEqual([], result['requests'])

    def test_cross_sample_even_with_valid_query_shape(self):
        item = dict(id='review', command='batch', items=[dict(id='part-0', command='query',
                    text='other source', kind='all', limit=5)])
        with self.assertRaisesRegex(ValueError,'foreign_action'):
            run.serve(item, lambda _: self.fail(), Counter(['original']))

    def test_wrong_mode_view_or_partial_failure_stops_worker(self):
        for field in ('mode','snapshot_id','filter_sha256','index_sha256'):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,'isolation_failed'):
                run.identity({**run.RECEIPT, field:'wrong'})
        def failed(item):
            result = stub(item)
            result['items'][0]['status'] = 'unavailable'
            return result
        with self.assertRaisesRegex(ValueError,'invalid_child'):
            run.worker(sample(), failed)

    def test_missing_or_wrong_receipt_or_zip_never_falls_back(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root/'logs/kb/gdd-v1/a2z100/release'
            folder.mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                run.check_package(root)
            receipt = folder/'evaluation.receipt.json'
            receipt.write_bytes(prepare.canonical(dict(run.RECEIPT, mode='author')))
            with self.assertRaisesRegex(ValueError, 'wrong_receipt'):
                run.check_package(root)
            receipt.write_bytes(prepare.canonical(run.RECEIPT))
            (folder/'evaluation.zip').write_bytes(b'old')
            with self.assertRaisesRegex(ValueError,'wrong_package'):
                run.check_package(root)

    def test_resume_matches_config_input_and_pair_checksum(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)/'pair.json'
            meta = dict(answer_sha='original')
            expected = run.record(path, 'version', meta, None, stub)
            self.assertEqual(expected, run.record(path,'version',meta,None,stub))
            for version, identity in [('other', meta), ('version', dict(answer_sha='other'))]:
                with self.assertRaisesRegex(ValueError,'invalid_resume'):
                    run.record(path, version, identity, None, stub)
            data = json.loads(path.read_bytes())
            data['payload']['B'] = 'substituted'
            path.write_bytes(prepare.canonical(data))
            with self.assertRaisesRegex(ValueError,'invalid_resume'):
                run.record(path, 'version', meta, None, stub)

    def test_no_scores_before_freeze(self):
        with TemporaryDirectory() as temp, patch.object(score,'citations', side_effect=AssertionError):
            with self.assertRaises(FileNotFoundError):
                score.score(Path(temp), False)

    def test_pinned_receipt_and_marker_are_indivisible(self):
        row = prepare.rows(True)[0]
        with self.assertRaisesRegex(ValueError, 'receipt_or_marker_mismatch'):
            prepare.prepare(row, {prepare.key(row): ['wrong', None]})

    def test_multiline_rule_requires_every_original_line(self):
        row = next(r for r in prepare.rows(False) if r['game']=='hell_casino')
        spans = score.citations(row)
        self.assertEqual(sum(len(span)>1 for span in spans), 11)
        self.assertIn(range(90,93), spans)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            original = (prepare.ARCHIVE/row['gdd']['path']).read_bytes()
            changed = original.replace(b'target. `RL-03`', b'targex. `RL-03`')
            self.assertNotEqual(changed, original)
            for kind, data in [('gdd',changed), ('rules',(prepare.ARCHIVE/row['rules']['path']).read_bytes())]:
                path = root/row[kind]['path']
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            changed_row = dict(row, gdd=dict(row['gdd'], sha256=prepare.digest(changed)))
            with patch.object(score, 'ARCHIVE', root), self.assertRaisesRegex(ValueError, 'bad_rule'):
                score.citations(changed_row)

    def test_key_error_is_attributed_to_the_original_shorthand(self):
        data = sample()
        answer = json.loads(data['answer'])
        ref = answer['mechanisms'][0]['facts'][0]['source_refs'][0]
        ref.pop('source_id')
        ref.pop('quote')
        ref.update(ref='unissued')
        actual = run.worker(dict(data, answer=json.dumps(answer)), lambda _: self.fail())['A']
        self.assertEqual(actual['reason'], 'KeyError')
        self.assertEqual(actual['diagnostic']['first'], 'index_absent')
        self.assertTrue(actual['diagnostic']['masked'])
        self.assertNotIn('unissued', str(actual))
