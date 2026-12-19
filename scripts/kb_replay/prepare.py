"""ADR-0053, ADR-0047. Trusted one-shot receipt verification. Never import the dispatch script."""
import ast
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from types import FunctionType, SimpleNamespace

from workbench import mechanics, opencode_prompt
from workbench.gds_sources import DesignInput
from workbench.paths import ProjectError

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / 'logs/local01/mechanics-evaluation/a2z100-sol-high'
OUTPUT = ROOT / 'logs/local01/mechanics-evaluation/kb-a2z'
REV = '74343b5fa8522b4167a355bedbe8c004cb7450e2'
PROMPT = 'd6a0255efba8cf5852f8a763f1c76ee1a8464145'
MODEL = 'gpt-6.2-sol'
MANIFEST = '0522e5c5b3cb2e8218128ddbb0a6067028f1b23e494a91f4a39b7beaa7ce1bc9'
DISPATCH = '4f2a1bab9683008bb8163d60e21f22effae791ce0828b499a0de5c6dd80854c4'
PILOT = ('bin_bit', 'greedy_die', 'chalk_escape', 'beat_bistro', 'mini_nonogram',
         'afterglow', 'siege_deck_2d', 'anomaly_factory', 'backwalker_camp', 'cold_case_archive')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def key(row):
    return row['size'] + '-' + row['game']


def rows(pilot):
    raw = (ARCHIVE / 'manifest.json').read_bytes()
    require(digest(raw) == MANIFEST and digest((ARCHIVE / 'blind_once.py').read_bytes()) == DISPATCH,
            'unexpected_manifest_or_collector')
    data = json.loads(raw)
    items = data['rows']
    require(data['revision'] == REV and len(set(map(key, items))) == len(items) == 100 and
            Counter(i['size'] for i in items) == {'small': 50, 'big': 50}, 'dataset_mismatch')
    return [r for r in items if not pilot or r['game'] in PILOT]


@lru_cache
def old_prompt():
    """Read two historical string constants, never run historical modules or APIs."""
    def literal(module, name):
        code = subprocess.check_output(['git', 'show', f'{PROMPT}:workbench/{module}.py'], cwd=ROOT)
        return next(ast.literal_eval(n.value) for n in ast.parse(code).body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', None) == name)

    def with_guide(source, instructions, data, limit):
        # d6a0255 retained fragment instructions even when the optional index did not fit.
        output = mechanics.encode_prompt(source, instructions, data, limit)
        if mechanics.GUIDE not in output.split('\n', 1)[0]:
            return instructions + '\n' + json.dumps(data, ensure_ascii=False, separators=(',', ':'))
        return output

    current = mechanics.MechanicSource.prompt
    globals_v1 = dict(current.__globals__, encode_prompt=with_guide,
                      _INSTRUCTIONS=literal('mechanics_prompt', '_INSTRUCTIONS'),
                      playable_model=SimpleNamespace(PROMPT=literal('playable_model', 'PROMPT')))
    return FunctionType(current.__code__, globals_v1)


def historical(row, raw):
    doc = DesignInput(row['game'] + '.md', raw, 'utf-8', raw.decode())
    source = mechanics.MechanicSource(doc.sha256, 2, doc)
    suffix = opencode_prompt.schema_suffix(mechanics.MECHANICS_SCHEMA)
    try:
        text = old_prompt()(source, '', reserve=0, budget=131072-len(suffix.encode())) + suffix
    except ProjectError as error:
        require(error.code == 'mechanics_input_too_large', 'unexpected_prompt_error')
        return None, None
    require(len(text.encode()) <= 131072, 'budget')
    envelope = json.loads(text.split('\n')[1])
    require(envelope['lines'] == [[n,t] for n,(_,t,_) in enumerate(source.lines(), 1) if t.strip()],
            'changed_source_lines')
    return text, envelope.get('fragments', [])


def prepare(row, pins):
    """No access to contracts, grades, other responses or provider configuration here."""
    name = key(row)
    source = (ARCHIVE / row['gdd']['path']).read_bytes()
    require(digest(source) == row['gdd']['sha256'] and len(source) == row['gdd']['bytes'], 'gdd_mismatch')
    raw = (ARCHIVE / 'blind' / (name+'.json')).read_bytes()
    marker = ARCHIVE / 'blind' / (name+'.sent')
    marker_bytes = marker.read_bytes() if marker.exists() else b''
    require([digest(raw), digest(marker_bytes) if marker_bytes else None] == pins[name], 'receipt_or_marker_mismatch')
    rec = json.loads(raw)
    expected = dict(game=row['game'], size=row['size'], source_sha=digest(source),
                    snapshot=PROMPT, model=MODEL, effort='high', started=rec['started'])
    require(all(rec[k] == v for k, v in expected.items()), 'identity_mismatch')
    meta = dict(expected, receipt_sha=digest(raw), status=rec['status'], budget_bytes=131072)
    text, fragments = historical(row, source)
    if text is None:
        require(not marker.exists() and rec == dict(expected, status='over_limit', posted=False), 'not_over_limit')
        return meta, None
    body = json.dumps(dict(model=MODEL, input=text, reasoning={'effort':'high'},
                           store=False, stream=True), ensure_ascii=False).encode()
    expected.update(text_bytes=len(text.encode()), body_sha=digest(body))
    require(marker_bytes and json.loads(marker_bytes) == dict(expected, posted=False) and
            all(rec[k] == v for k,v in expected.items()), 'request_mismatch')
    require(rec['status'] == 'completed' and rec['posted'] is True and rec['http'] == 200 and
            rec['response_model'] == MODEL and rec['reported_effort'] == 'high' and
            not rec['error'] and rec['answer'].strip(), 'no_verified_answer')
    meta.update(answer_sha=digest(rec['answer'].encode()), body_sha=digest(body), prompt_sha=digest(text.encode()),
                sent_sha=digest(marker_bytes), usage=rec['usage'], elapsed_s=rec['elapsed_s'], text_bytes=rec['text_bytes'])
    return meta, dict(name=row['game']+'.md', gdd=source.decode(), answer=rec['answer'], fragments=fragments)


def inputs(pilot):
    pins = json.loads(Path(__file__).with_name('receipts.json').read_bytes())
    for row in rows(pilot):
        try:
            yield prepare(row, pins)
        except (FileNotFoundError, ValueError, KeyError, TypeError, AttributeError) as error:
            reason = str(error) if type(error) is ValueError and str(error).isidentifier() else type(error).__name__
            yield dict(game=row['game'], size=row['size'], source_sha=row['gdd']['sha256'],
                       status='input_invalid', reason=reason), None
