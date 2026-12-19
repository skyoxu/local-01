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


def archive_row(root, game='deck'):
    gdd = b'before\nfirst\nmiddle\nlast\nafter'
    path = game + '.md'
    ref = dict(file=path, line_start=2, line_end=4, quote='first\nmiddle\nlast')
    rules = prepare.canonical([dict(provenance=dict(source=ref, gdd_quote=ref['quote']))])
    (root/path).write_bytes(gdd)
    (root/(game+'.json')).write_bytes(rules)
    return dict(game=game, size='small',
                gdd=dict(path=path, upstream=path, bytes=len(gdd), sha256=prepare.digest(gdd)),
                rules=dict(path=game+'.json', bytes=len(rules), sha256=prepare.digest(rules)))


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
        with TemporaryDirectory() as temp, patch.object(prepare, 'ARCHIVE', Path(temp)):
            root = Path(temp)
            row = archive_row(root)
            name = prepare.key(row)
            folder = root/'blind'
            folder.mkdir()
            (folder/(name+'.json')).write_bytes(b'{}')
            (folder/(name+'.sent')).write_bytes(b'sent')
            for pins in (['wrong', prepare.digest(b'sent')], [prepare.digest(b'{}'), None]):
                with self.assertRaisesRegex(ValueError, 'receipt_or_marker_mismatch'):
                    prepare.prepare(row, {name: pins})

    def test_multiline_rule_requires_every_original_line(self):
        with TemporaryDirectory() as temp, patch.object(score, 'ARCHIVE', Path(temp)):
            row = archive_row(Path(temp))
            self.assertEqual(score.citations(row), [range(2, 5)])
            source = Path(temp)/row['gdd']['path']
            changed = source.read_bytes().replace(b'middle', b'absent')
            source.write_bytes(changed)
            with self.assertRaisesRegex(ValueError, 'scoring_input_changed'):
                score.citations(row)
            row['gdd']['sha256'] = prepare.digest(changed)
            with self.assertRaisesRegex(ValueError, 'bad_rule'):
                score.citations(row)

    def test_missing_gdd_preserves_invalid_sample_without_masking_changed_keys_or_pairs(self):
        with TemporaryDirectory() as temp, patch.object(score, 'ARCHIVE', Path(temp)):
            root = Path(temp)
            missing, present = archive_row(root, 'missing'), archive_row(root)
            (root/missing['gdd']['path']).unlink()
            csv = b'size,game,answer_sha256\nsmall,missing,x\nsmall,deck,y\n'
            (root/'blind-by-game.csv').write_bytes(csv)
            (root/'pilot.json').write_bytes(b'{}')
            failed = dict(input=dict(size='small', game='missing', status='input_invalid',
                                     reason='FileNotFoundError'), A=None, B=None, elapsed_us=1)
            records = {'small-missing': failed, 'small-deck': dict(
                input=dict(size='small', game='deck', status='over_limit'), A=None, B=None, elapsed_us=2)}
            with patch.object(score, 'validate', return_value=records), patch.object(score, 'CSV_LOCK', prepare.digest(csv)), \
                    patch.object(score, 'rows', return_value=[missing, present]), patch('builtins.print'):
                score.score(root, True)
                output = json.loads((root/'score-pilot.json').read_bytes())
                self.assertIsNone(output['items'][0]['rules'])
                self.assertEqual(output['items'][0]['reason'], 'FileNotFoundError')
                self.assertEqual(output['items'][1]['rules'], 1)
                totals = output['totals']['all']
                self.assertEqual(totals['total'], 2)
                self.assertEqual(totals['status'], {'input_invalid': 1, 'over_limit': 1})
                self.assertIsNone(totals['rules'])
                self.assertEqual(totals['known_rules'], 1)
                self.assertEqual(totals['unavailable_rule_sets'], 1)
                records['small-missing'] = dict(failed, input=dict(failed['input'], status='completed'),
                                                 A=dict(answer_sha='x'), B=dict(answer_sha='x'))
                with self.assertRaises(FileNotFoundError):
                    score.score(root, True)
                records['small-missing'] = failed
                (root/missing['gdd']['path']).write_bytes(b'wrong before freeze')
                with self.assertRaisesRegex(ValueError, 'scoring_input_changed'):
                    score.score(root, True)
                failed['input']['reason'] = 'gdd_mismatch'
                with patch.object(score, 'freeze') as freeze:
                    score.score(root, True)
                    result = freeze.call_args.args[1]
                    self.assertIsNone(result['items'][0]['rules'])
                    self.assertEqual(result['items'][0]['reason'], 'gdd_mismatch')
                    self.assertEqual(result['items'][1]['rules'], 1)
                (root/missing['rules']['path']).write_bytes(b'[]')
                with self.assertRaisesRegex(ValueError, 'scoring_input_changed'):
                    score.score(root, True)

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
