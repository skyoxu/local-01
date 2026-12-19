# ADR-0053. Same input and isolated broker as the whole-document run.
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import json
from pathlib import Path
from time import perf_counter

from scripts.kb_replay import run
from scripts.kb_replay.prepare import inputs, rows, digest, canonical, require, key, ROOT
from workbench import kb_reader_gdd as views, kb_reader_io as io

HERE = Path(__file__).resolve().parent


@contextmanager
def detail_process():
    # The trusted broker resolves only a fixed sibling worker, never a user-supplied executable.
    original = run.HERE
    require(original == ROOT/'scripts/kb_replay', 'unexpected_broker')
    try:
        run.HERE = HERE
        yield
    finally:
        run.HERE = original


def fingerprint():
    config = run.fingerprint()
    for name in ('worker.py', 'runner.py'):
        config['algorithm']['scripts/kb_details/'+name] = digest((HERE/name).read_bytes())
    return dict(config, protocol='details-1', max_parallel=3)


def folder(name):
    require(name.startswith('details-'), 'wrong_namespace')
    return run.directory(name)


def validated(path, pilot):
    seal = json.loads((path/('pilot.json' if pilot else 'full.json')).read_bytes())
    stamp = digest(canonical(fingerprint())+b'\n')
    require(stamp == seal['stamp'] == digest((path/'run.json').read_bytes()), 'changed_run')
    require(digest((path/'gate.json').read_bytes()) == seal['gate'], 'changed_gate')
    require(set(seal['pairs']) == {key(r) for r in rows(pilot)}, 'wrong_sample_set')
    for sample, sha in sorted(seal['pairs'].items()):
        raw = (path/(sample+'.json')).read_bytes()
        pair = json.loads(raw)
        v = pair['payload']
        require(digest(raw)==sha and v['run_hash']==stamp and key(v['input'])==sample and
                pair['sha256']==digest(canonical(v)), 'changed_pair')
        if v['A']:
            require(v['probes']==run.DENIED and v['A']['answer_sha']==v['B']['answer_sha']==v['input']['answer_sha']
                    and v['A']['source_sha']==v['B']['source_sha']==v['input']['source_sha'], 'pair_identity')
        yield sample,v


def gate(path, stamp):
    with views.evaluation_view(run.REPO) as read:
        request = views._request(dict(id='bad-filter',command='query',text='bin_bit'), views.EVALUATION)
        bad, code = io.call(read.directory, read.argv, dict(request, filter_sha256='0'*64))
        require((bad['status'],code)==('isolation_failed',6), 'wrong_filter_accepted')
        result = dict(stamp=stamp, negative=bad['status'], tests=run.preflight(read), controls=run.controls(read))
        for record in (result['tests'],result['controls']):
            record.pop('elapsed_us')
        return run.freeze(path/'gate.json',result)


def process(path, stamp, meta, data):
    sample = key(meta)
    target = path/(sample+'.json')
    state = 'resume' if target.exists() else 'new'
    with views.evaluation_view(run.REPO) as lookup:
        sha = run.record(target, stamp, meta, data, lookup)
    print(sample, state, meta['status'], flush=True)
    return sample,sha


def run_set(name, pilot):
    start = perf_counter()
    path = folder(name)
    path.mkdir(parents=True,exist_ok=True)
    run.check_package(run.REPO)
    config = fingerprint()
    stamp = run.freeze(path/'run.json', config)
    if not pilot:
        require(sum(1 for _ in validated(path,True))==10, 'pilot_required')
    gate_sha = gate(path,stamp)
    results = {}
    with detail_process(), ThreadPoolExecutor(max_workers=3) as pool:
        pending = [pool.submit(process,path,stamp,meta,data) for meta,data in inputs(pilot)]
        try:
            for future in as_completed(pending):
                sample,sha = future.result()
                results[sample] = sha
        finally:
            for future in pending:
                future.cancel()
    require(config==fingerprint() and len(results)==(10 if pilot else 100), 'incomplete_run')
    result = run.freeze(path/('pilot.json' if pilot else 'full.json'),
                        dict(stamp=stamp, gate=gate_sha, pairs=results))
    print('frozen',result,'seconds',round(perf_counter()-start,2))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('phase',choices=['pilot','full'])
    args = parser.parse_args()
    run_set(args.name,args.phase=='pilot')
