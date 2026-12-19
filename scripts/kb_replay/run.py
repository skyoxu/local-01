"""ADR-0053. Trusted pipe broker, evaluation-only package checks, immutable paired checkpoints."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Timer
from time import perf_counter_ns
from zipfile import ZipFile
from io import BytesIO

from .prepare import (OUTPUT, ROOT, MANIFEST, REV, PROMPT, PILOT, canonical, digest,
                      inputs, key, require, rows)
from workbench.kb_review import actions, review_many

REPO = ROOT.parent / 'local04'
HERE = Path(__file__).resolve().parent
RECEIPT = dict(mode='evaluation', catalog_version='2026.12.0', snapshot_id='kbs-07b076cddbbd05bd',
               zip_sha256='dd54886eef4b75e29a4326d3c78704f388d3d35a44573b2bc9d78d630eba98d0',
               filter_sha256='030a1f9b803e960edee7378bf4711bf1066a7e12017dd9f05191829db32a7f5b',
               index_sha256='dd44b8365c1c5215398bc6e48c440d3b04c7293c245a819cf85997e094906cb1',
               sources_sha256='4c96466ea3268b21184fe89d329d7e29caae0c4d845b00a16668d9ea60f6a903',
               view_sha256='da977e8e9a3111fa2617682b61ca1aa077eff2784b20f42beda49573633f057d')
ALLOWED = dict(gdi=1750, genres=135, glb=73, ogm=225)
DENIED = dict(file='open', cross_sample='open', directory='os.listdir', metadata='metadata',
              network='socket.__new__', process='subprocess.Popen')


def check_package(root):
    release = root / 'logs/kb/gdd-v1/a2z100/release'
    require(json.loads((release / 'evaluation.receipt.json').read_bytes()) == RECEIPT, 'wrong_receipt')
    raw = (release / 'evaluation.zip').read_bytes()
    require(digest(raw) == RECEIPT['zip_sha256'], 'wrong_package')
    with ZipFile(BytesIO(raw)) as bundle:
        view = bundle.read('view.json')
    require(digest(view) == RECEIPT['view_sha256'], 'wrong_view')
    data = json.loads(view)
    identity(data)
    require(Counter(r['source'] for r in data['rows']) == ALLOWED and
            digest(canonical(data['rows'])) == RECEIPT['index_sha256'], 'contaminated_view')


def identity(result):
    require(all(result.get(k) == v for k,v in RECEIPT.items() if k not in ('view_sha256','zip_sha256')),
            'isolation_failed')


def preflight(read):
    tests = [dict(command='query', id='zero', kind='capability', text='bin_bit'),
             dict(command='open', id='derived', key='input.sort_side@0.1.0'),
             dict(command='query', id='visible', kind='capability', text='背包满时不入包', limit=1),
             dict(command='open', id='allowed', key='inventory.reject_full@0.1.0'),
             dict(command='open', id='small', key='a2z:gdds/small/bin_bit.md'),
             dict(command='open', id='big', key='a2z:gdds/big/afterglow.md')]
    batch = read(dict(command='batch', id='preflight', items=tests))
    identity(batch)
    require(batch['status'] == 'batch' and [r['status'] for r in batch['items']] ==
            ['zero_hit','id_missing','multiple','ok','id_missing','id_missing'], 'preflight_failed')
    for sample, expected in zip(tests, batch['items'], strict=True):
        item = read(sample)
        identity(item)
        require(all(item.get(k) == v for k,v in expected.items()), 'batch_mismatch')
    return batch


def controls(read):
    cases = [('打出这张牌；格挡可以抵消伤害', '格挡可以抵消伤害'),
             ('格挡跨回合保留', '格挡跨回合保留'), ('背包满时不入包', '背包满时不入包'),
             ('zxunseen477123', 'zxunseen477123'), ('禁止销毁多余奖励', '销毁多余奖励')]
    batch = review_many(cases, read)
    identity(batch)
    items = batch['items']
    require(items[1]['question'] and not items[2]['question'] and not items[2]['findings'] and
            items[3]['status'] == 'multiple' and items[4]['status'] == 'zero_hit' and
            not items[4]['findings'] and items[5]['findings'][0]['kind'] == 'conflict', 'control_failed')
    return batch


def serve(item, read, allowed):
    require(set(item) == {'command','id','items'} and item['command'] == 'batch' and item['id'] == 'review'
            and 1 <= len(item['items']) <= 32, 'bad_request')
    for n, query in enumerate(item['items']):
        text = query['text']
        require(allowed[text] > 0 and query == dict(command='query', id=f'part-{n}', text=text,
                                                   kind='all', limit=5), 'foreign_action')
        allowed[text] -= 1
    result = read(item)
    identity(result)
    require(result['status'] == 'batch' and result['id'] == item['id'], 'bad_batch')
    for query, row in zip(item['items'], result['items'], strict=True):
        require(query['id'] == row['id'] and row['status'] in ('hit','multiple','zero_hit') and
                row['searched'] == 2183 and all(c['source'] in ALLOWED for c in row['candidates']),
                'invalid_child')
    return result


def allowed_actions(data, a):
    lines = re.split(r'\r\n?|\n', data['gdd'])
    allowed = Counter()
    for n, excerpts in a.get('lines', []):
        require(1 <= n <= len(lines) and excerpts and all(ref and ref in lines[n-1] for ref in excerpts),
                'bad_citation')
        parts = actions(lines[n-1])
        if len(parts) <= 32 and all(len(p) <= 1024 for p in parts):
            allowed.update(parts)
    return allowed


def worker(data, read):
    """Start clean and send data only after all six denial probes succeed."""
    # Windows venv launchers can leave a child holding cwd on a forced stop.
    interpreter = getattr(sys, '_base_executable', sys.executable) if os.name == 'nt' else sys.executable
    args = [interpreter, '-I', '-S', '-B', '-X', 'utf8', str(HERE/'worker.py')]
    env = {k:os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ}
    with TemporaryDirectory() as cwd, subprocess.Popen(
            args, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        def send(value):
            child.stdin.write(canonical(value)+b'\n')
            child.stdin.flush()

        def message():
            line = child.stdout.readline(16 << 20)
            require(line.endswith(b'\n'), 'worker_interrupted')
            return json.loads(line)

        timer = Timer(180, child.kill)
        timer.start()
        try:
            require(message() == ['sealed', DENIED], 'worker_not_sealed')
            send(data)
            kind, a = message()
            require(kind == 'A' and a['source_sha'] == digest(data['gdd'].encode()) and
                    a['answer_sha'] == digest(data['answer'].encode()), 'different_input')
            allowed = allowed_actions(data, a)
            requests = []
            while True:
                kind, payload = message()
                if kind == 'B':
                    b = payload
                    break
                require(kind == 'query' and a['status'] == 'valid', 'unexpected_worker_state')
                result = serve(payload, read, allowed)
                requests.append(digest(canonical(payload)))
                send(result)
            require(child.wait(timeout=5) == 0 and not child.stdout.read(1), 'worker_exit')
        finally:
            timer.cancel()
            timer.join()
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
    require(all(b[k] == v for k,v in a.items() if k != 'verify_us') and not +allowed and
            len(requests) == len(b.get('batches', [])), 'unpaired')
    return dict(A=a, B=b, probes=DENIED, requests=requests)


def fingerprint():
    names = ['prepare.py','worker.py','run.py','score.py','receipts.json']
    paths = [HERE / f for f in names]
    for pattern in ('kb_reader*.py','kb_review.py','mechanics*.py','playable*.py','design_projection.py','gds_sources.py',
                    'opencode_prompt.py'):
        paths.extend((ROOT / 'workbench').glob(pattern))
    return dict(dataset=REV, manifest=MANIFEST, prompt=PROMPT, receipt=RECEIPT, pilot=list(PILOT),
                python=sys.version, algorithm={p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in paths})


def freeze(path, value):
    """Publish complete files only. Never replace a mismatched existing checkpoint."""
    raw = canonical(value)+b'\n'
    if not path.exists():
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
        try:
            os.link(temp.name, path)
        finally:
            Path(temp.name).unlink()
    require(path.read_bytes() == raw, 'different_checkpoint')
    return digest(raw)


def record(path, run_hash, meta, data, read):
    if path.exists():
        pair = json.loads(path.read_bytes())
        expected = pair['payload']
        require(expected['run_hash'] == run_hash and expected['input'] == meta and
                pair['sha256'] == digest(canonical(expected)), 'invalid_resume')
    else:
        start = perf_counter_ns()
        arms = worker(data, read) if data else dict(A=None, B=None)
        expected = dict(run_hash=run_hash, input=meta, **arms, elapsed_us=(perf_counter_ns()-start)//1000)
        pair = dict(payload=expected, sha256=digest(canonical(expected)))
    return freeze(path, pair)


def directory(name):
    require(re.fullmatch(r'[a-z][a-z0-9-]{1,50}', name), 'invalid_run_name')
    return OUTPUT / name


def run(name, pilot):
    from workbench.kb_reader_gdd import evaluation_view

    folder = directory(name)
    folder.mkdir(parents=True, exist_ok=True)
    check_package(REPO)
    config = fingerprint()
    run_hash = freeze(folder / 'run.json', config)
    if not pilot:
        validate(folder, True)
    with evaluation_view(REPO) as read:
        gate = folder/'preflight.json'
        if not gate.exists():
            gate_data = dict(checks=preflight(read), synthetic=controls(read), run_hash=run_hash)
            freeze(gate, dict(payload=gate_data, sha256=digest(canonical(gate_data))))
        existing = json.loads(gate.read_bytes())
        require(existing['payload']['run_hash'] == run_hash and
                digest(canonical(existing['payload'])) == existing['sha256'], 'invalid_preflight')
        records = {}
        for n, (meta, data) in enumerate(inputs(pilot), 1):
            sample = key(meta)
            path = folder/(sample+'.json')
            mode = 'resume' if path.exists() else 'new'
            records[sample] = record(path, run_hash, meta, data, read)
            print(n, sample, mode, meta['status'], flush=True)
    require(config == fingerprint(), 'algorithm_changed')
    seal = dict(run_hash=run_hash, preflight=digest((folder/'preflight.json').read_bytes()), records=records)
    print('frozen', freeze(folder/('pilot.json' if pilot else 'full.json'), seal))


def validate(folder, pilot):
    config = fingerprint()
    run_hash = digest(canonical(config)+b'\n')
    manifest = json.loads((folder/('pilot.json' if pilot else 'full.json')).read_bytes())
    require(run_hash == manifest['run_hash'] == digest((folder/'run.json').read_bytes()) and
            digest((folder/'preflight.json').read_bytes()) == manifest['preflight'] and
            {key(r) for r in rows(pilot)} == set(manifest['records']), 'wrong_run')
    results = {}
    for name, sha in manifest['records'].items():
        raw = (folder/(name+'.json')).read_bytes()
        pair = json.loads(raw)
        expected = pair['payload']
        require(digest(raw) == sha and expected['run_hash'] == run_hash and key(expected['input']) == name and
                pair['sha256'] == digest(canonical(expected)), 'corrupt_frozen_record')
        results[name] = expected
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('stage', choices=('pilot','full'))
    args = parser.parse_args()
    run(args.name, args.stage=='pilot')
