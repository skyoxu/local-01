"""ADR-0053. A fresh interpreter for one GDD only. This worker executes no supplied code."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from time import perf_counter_ns

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# ADR-0053. Preload the verifier's lazy dependencies before sealing all imports.
from workbench import kb_review, mechanics_effects, mechanics_fragments, mechanics_patch, playable_model
from workbench import playable_audit, playable_cycles, playable_guards, playable_judgment
from workbench.gds_sources import DesignInput
from workbench.mechanics import MechanicSource
from workbench.native import NativeOutcome


def emit(kind, payload):
    data = json.dumps([kind, payload], ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    sys.stdout.buffer.write(data.encode() + b'\n')
    sys.stdout.buffer.flush()


def receive():
    data = sys.stdin.buffer.readline(4 << 20)
    if not data.endswith(b'\n'):
        raise ValueError('incomplete_input')
    return json.loads(data.decode())


def seal():
    """Deny ambient I/O after preloading; only the fixed in-process algorithm may run."""
    sys.path.clear()
    os.environ.clear()
    attempts = []

    def deny(*_args, **_kwargs):
        attempts.append('metadata')
        raise PermissionError

    def audit(event, args):
        if event not in ('sys._getframe', 'object.__getattr__', 'builtins.id'):
            attempts.append(event)
            raise PermissionError

    # stat and access may not emit CPython audit events.
    os.stat = os.lstat = os.access = os.readlink = deny
    sys.addaudithook(audit)
    probes = {
        'file': lambda: open(__file__, 'rb'),
        'cross_sample': lambda: open('other-game.json', 'rb'),
        'directory': lambda: os.listdir('.'),
        'metadata': lambda: os.stat(__file__),
        'network': lambda: socket.socket(),
        'process': lambda: subprocess.Popen(['kb-disabled-probe']),
    }
    denied = {}
    for name, check in probes.items():
        try:
            check()
        except PermissionError:
            denied[name] = attempts.pop()
        else:
            raise RuntimeError('unsealed_worker')
    emit('sealed', denied)
    return attempts


def elapsed(start):
    return (perf_counter_ns() - start) // 1000


def hash_bytes(value):
    return sha256(value.encode()).hexdigest()


def diagnostics(cause, source, data, prompt):
    """Classify failures from original references, never return untrusted keys or a salvaged projection."""
    trace = cause.__traceback__
    while trace.tb_next:
        trace = trace.tb_next
    code = trace.tb_frame.f_code
    location = os.path.basename(code.co_filename) + ':' + str(trace.tb_lineno)
    result = dict(location=location, function=code.co_name, indexed=bool(data['fragments']))
    if not isinstance(cause, KeyError):
        return result
    index = mechanics_fragments._issued(prompt)
    counts = Counter()
    result.update(field='unknown', first='unknown', counts=counts)
    if code.co_name == 'resolve':
        result.update(field='ref', masked=cause.args == ('index_not_supplied',))
    elif code.co_name == 'gds_reference':
        result.update(field='source_id')
    else:
        return result
    for row in mechanics_patch._rows(mechanics_patch._read(data['answer'])):
        for ref in row['source_refs']:
            line = ref['line']
            if 'ref' not in ref:
                problem = 'source_id' if ref['source_id'] != source.source_id else None
            elif not index:
                problem = 'index_absent'
            elif ref['ref'] not in index:
                problem = 'unknown_ref'
            elif line != index[ref['ref']][0] or type(line) is not int:
                problem = 'wrong_line'
            elif not mechanics_fragments._allowed(ref, index):
                problem = 'wrong_part'
            else:
                problem = None
            if problem:
                counts[problem] += 1
                if result['first'] == 'unknown':
                    result.update(first=problem, line=line if type(line) is int else None)
    return result


def project(data):
    start = perf_counter_ns()
    raw = data['gdd'].encode()
    doc = DesignInput(data['name'], raw, 'utf-8', data['gdd'])
    source = MechanicSource(doc.sha256, 2, doc)
    receipt = dict(source_sha=doc.sha256, answer_sha=hash_bytes(data['answer']))
    task = dict(workspace_id='replay', project_id=doc.sha256, base_revision=2,
                task_id=receipt['answer_sha'], operation_id='first')
    # Bind shorthand to the original issued index, never to a larger new prompt.
    prompt = '\n' + json.dumps({'fragments':data['fragments']}, separators=(',', ':'))
    if data['fragments']:
        issued_rows = ((n, t) for n, (_,t,_) in enumerate(source.lines(),1) if t.strip())
        regenerated = [list(r) for r in mechanics_fragments.fragments(source, issued_rows)]
        if regenerated != data['fragments']:
            raise ValueError('changed_index')
    checked = mechanics_fragments.restrict(prompt, data['answer'])
    try:
        projected = source.project(task, checked)
    except NativeOutcome as error:
        cause = error.__cause__
        reason = type(cause).__name__
        if type(cause) is ValueError:
            reason = str(cause)[:100]
        return dict(receipt, status='invalid_result', reason=reason, verify_us=elapsed(start),
                    diagnostic=diagnostics(cause, source, data, prompt))

    lines = defaultdict(list)
    facts = [row for group in projected['mechanisms'] for row in group['facts']]
    explicit = [row for row in facts if row['status'] == 'explicit']
    for row in explicit:
        for ref in row['sources']:
            if doc.text[ref['start']:ref['end']] != ref['excerpt'] or ref['sha256'] != doc.sha256:
                raise ValueError('invalid_evidence')
            lines[ref['line']].append(ref['excerpt'])
    model = projected.get('playability')
    checks = playable_model.inspect(model, {f['id'] for f in explicit}) if model else None
    return dict(receipt, status='valid', facts=len(facts), explicit=len(explicit),
                open=sum(row['status']=='open' for row in facts), mechanisms=len(projected['mechanisms']),
                lines=sorted(lines.items()), checks=checks, transitions=len(model['steps']) if model else None,
                projection_sha=hash_bytes(json.dumps(projected, sort_keys=True)), verify_us=elapsed(start))


def review(data, result):
    start = perf_counter_ns()
    lines = list(MechanicSource('', 2, DesignInput('', b'', 'utf-8', data['gdd'])).lines())
    batches, pending, skipped = [], [], []
    count = 0

    def lookup(item):
        emit('query', item)
        return receive()

    def flush():
        response = kb_review.review_many([pair for _, pair in pending], lookup)
        if response['status'] != 'batch':
            raise ValueError('incomplete_batch')
        for item in response['items']:
            item['line'] = pending[item['row']][0]
        batches.append(response)
        pending.clear()

    for n, refs in result['lines']:
        text = lines[n-1][1]
        parts = kb_review.actions(text)
        if not parts or len(parts) > 32 or any(len(part) > 1024 for part in parts):
            skipped.append(n)
            continue
        if count + len(parts) > 32:
            flush()
            count = 0
        pending.append((n, (text, '\n'.join(refs))))
        count += len(parts)
    if pending:
        flush()
    return dict(review_us=elapsed(start), batches=batches, skipped=skipped)


def main():
    denied = seal()
    data = receive()
    a = project(data)
    emit('A', a)
    b = project(data)
    if b['status'] == 'valid':
        b.update(review(data, b))
    if denied:
        raise PermissionError
    emit('B', b)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        emit('failed', type(error).__name__)
        sys.exit(1)
