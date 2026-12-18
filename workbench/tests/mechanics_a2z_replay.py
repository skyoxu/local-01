"""ADR-0047. Replay public A2Z citations offline, without generating game rules.

Fixture root: logs/local01/mechanics-evaluation/a2z-74343b5.
From https://huggingface.co/datasets/KRAFTON/A2Z-GameSpec-Bench at REV,
save gdds/small/<game>.md and contracts/small/<game>/rules.json as
<game>.md and <game>.json respectively. Only these exact pairs are read.
Run as python -B -m workbench.tests.mechanics_a2z_replay.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from workbench.gds_sources import DesignInput
from workbench.mechanics import MechanicSource
from workbench.native import NativeOutcome
from workbench.tests.test_mechanics import TASK

REV = '74343b5fa8522b4167a355bedbe8c004cb7450e2'
ROOT = Path(__file__).resolve().parents[2] / 'logs/local01/mechanics-evaluation/a2z-74343b5'
SAMPLES = {
    'bin_bit': ('8ffbcd8f739fd434f7f4d084b241ac7255fd3886d53b4455452469f684463fd3',
                '8a12bde3f2724a90f9822890e91c66d72dd7e68965ffa1cda79736da47326a97'),
    'blink_count': ('6ce5731e7f2c82c5b9d88f3bdff82f9d722ae5572f4127df2c4209055bb8bfd5',
                    '7d63e0da119fe1bb11db4bbb128a317c6ade29ecd97d14786ebc01cf041812d0'),
    'bloom_or_weed': ('425968983e9aee9da0ceeb97aa7b294056cc069a3d562804bbbdf81465887563',
                      '8e17c27278d24cbcb010bb4974b82697a591aa181b4081a662625426307886af'),
    'chalk_escape': ('704f08c80024382dbebb2b9e91e93e98f8d8b71565659eefd748ac8c2a8df8af',
                     '605e243e81a09e4c1bb41e7896a9d222a00b1ba650cd7155f45b185d5e7cef9f'),
}


def read(name):
    contract = (ROOT / (name+'.json')).read_bytes()
    raw = (ROOT / (name+'.md')).read_bytes()
    assert (sha256(contract).hexdigest(), sha256(raw).hexdigest()) == SAMPLES[name]
    doc = DesignInput(name+'.md', raw, 'utf-8', raw.decode('utf-8'))
    source = MechanicSource(doc.sha256, 2, doc)
    lines = doc.text.splitlines()
    groups = []
    for ordinal, rule in enumerate(json.loads(contract), 1):
        ref = rule['provenance']['source']
        line = ref['line_start']
        assert ref['file'] == 'gdds/small/'+doc.name and line == ref['line_end']
        quote = lines[line-1]
        assert ref['quote'] == quote == rule['provenance']['gdd_quote']
        # Only test exact source binding. Do not claim a generated classification.
        parts = [quote[i:i+260] for i in range(0,len(quote),260)]
        refs = [dict(source_id=doc.sha256,line=line,quote=s) for s in parts]
        # Some public IDs contain '#'. Use a stable fixture ordinal, keep quotes untouched.
        key = 'a2z-'+str(ordinal)
        fact = dict(id=key, kind='result', status='explicit', detail=None,
                    source_refs=refs, depends_on=[], quantity_id=None)
        groups.append(dict(id=key, title=rule['label'], facts=[fact]))
    return source, dict(mechanisms=groups, quantities=[])


def compact(source, fixture):
    """Exercise the actual producer table. Long or nonunique excerpts use literal pins."""
    prompt = json.loads(source.prompt('').split('\n',1)[1])
    keys = {n:key for n,key,_ in prompt['fragments']}
    sample = deepcopy(fixture)
    shortened = 0
    lines = source.document.text.splitlines()
    for group in sample['mechanisms']:
        fact = group['facts'][0]
        refs = fact['source_refs']
        line = refs[0]['line']
        if len(refs)==1 and refs[0]['quote']==lines[line-1].strip() and line in keys:
            fact['source_refs'] = [dict(line=line, ref=keys[line])]
            shortened += 1
    assert shortened
    def encoded(data):
        return json.dumps(data, ensure_ascii=False, separators=(',',':'))
    full, short = encoded(fixture), encoded(sample)
    assert source.project(TASK,full)==source.project(TASK,short)
    assert len(short.encode()) < len(full.encode())
    return dict(short_references=shortened, full_bytes=len(full.encode()), short_bytes=len(short.encode()))


def revise(source, fixture):
    from workbench.mechanics_anchors import AnchorMap
    from workbench.mechanics_revisions import _rebase
    from workbench.mechanics_blocks import structure
    before = source.project(TASK,json.dumps(fixture))
    lines = source.document.text.splitlines(keepends=True)
    index = fixture['mechanisms'][0]['facts'][0]['source_refs'][0]['line']
    span = next(b.numbers for b in structure(list(source.lines())) if index in b.numbers)
    out = {}
    for case, value in [('insert', ['\n']+lines),
                        ('duplicate', lines[:span.start-1]+lines[span.start-1:span.stop-1]+lines[span.start-1:]),
                        ('modify', lines[:index-1]+[lines[index-1].rstrip('\r\n')+' changed.\n']+lines[index:])]:
        text = ''.join(value)
        doc = DesignInput(source.document.name,text.encode(),'utf-8',text)
        changed = MechanicSource(doc.sha256,source.revision+1,doc)
        revision = _rebase(deepcopy(before),AnchorMap(source,changed))
        rows = [g['facts'][0] for g in revision['mechanisms']]
        assert len(rows)==len(fixture['mechanisms'])
        if case=='insert':
            assert all(row['sources'] and not row.get('review_reason') for row in rows)
        else:
            assert rows[0]['review_reason'] and not rows[0]['sources']
        for row in rows:
            for ref in row['sources']:
                assert ref['source_id']==doc.sha256 and text[ref['start']:ref['end']]==ref['excerpt']
        out[case] = sum(1 for row in rows if row['sources'])
    assert out['duplicate']==out['modify']==out['insert']-1
    return out


def baseline_source():
    """Replay only the pinned legacy source projection against the same public fixtures."""
    import subprocess
    import sys
    import types

    baseline = '00cb0153c1093b0dfde0f637dfc506846a44ee81'
    code = subprocess.check_output(['git','show',baseline+':workbench/mechanics.py'],cwd=ROOT.parents[3])
    if sha256(code).hexdigest() != '06dfc7e3f0c6ed9880da55048f17b66ab9cdf2ee5179d363d474e8f544acfc00':
        raise RuntimeError('Unexpected baseline projection')
    old = types.ModuleType('workbench.baseline_mechanics')
    old.__package__ = 'workbench'
    sys.modules[old.__name__] = old
    try:
        exec(compile(code,'baseline-mechanics.py','exec'),old.__dict__)
        return old.MechanicSource
    finally:
        del sys.modules[old.__name__]


def evaluate(name, legacy=None):
    source, fixture = read(name)
    n = len(fixture['mechanisms'])
    if legacy:
        source = legacy(source.source_id, source.revision, source.document)
    result = dict(rules=n, prompt_bytes=len(source.prompt('').encode()))
    if not legacy:
        result.update(retained=revise(source,fixture), **compact(source,fixture))
    for case in ('exact','extra','wrong_line','wrong_project'):
        candidate = deepcopy(fixture)
        for group in candidate['mechanisms']:
            fact = group['facts'][0]
            if case == 'extra':
                fact['detail'] = 'untrusted extra explanation'
            if case == 'wrong_line':
                fact['source_refs'][0]['line'] += 1
            if case == 'wrong_project':
                fact['source_refs'][0]['source_id'] = '0'*64
        start = perf_counter()
        try:
            out = source.project(TASK, json.dumps(candidate, ensure_ascii=False))
        except NativeOutcome as exc:
            if case == 'wrong_project':
                assert isinstance(exc.__cause__, KeyError)
            if case == 'wrong_line':
                assert 'quotation' in str(exc.__cause__)
            result[case]=dict(accepted=0,diagnostic=str(exc.__cause__)[:75])
            continue
        assert out['record_count']==n
        for group in out['mechanisms']:
            for item in group['facts']:
                assert item['detail'] is None and item['sources']
                for ref in item['sources']:
                    assert source.document.text[ref['start']:ref['end']]==ref['excerpt']
        result[case]=dict(accepted=n,ms=round((perf_counter()-start)*1e3,2))
    return result


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--compare',action='store_true',help='Require the pinned Git baseline')
    if parser.parse_args().compare:
        baseline = baseline_source()
        for game in SAMPLES:
            stats = evaluate(game, baseline)
            print('baseline',game,json.dumps(stats))
            assert stats['exact']['accepted']==stats['rules']
            assert all(stats[key]['accepted']==0 for key in ('extra','wrong_line','wrong_project'))
    for game in SAMPLES:
        stats = evaluate(game)
        print(game,json.dumps(stats))
        assert stats['exact']['accepted']==stats['rules']
        assert stats['extra']['accepted']==stats['rules']
        assert stats['wrong_line']['accepted']==stats['wrong_project']['accepted']==0
