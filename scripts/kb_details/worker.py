# ADR-0047/0053. Diagnostics only. Never emit a repaired draft or treat partial results as publication.
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys
from time import perf_counter_ns

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.kb_replay import worker as core
from workbench import kb_review, mechanics_fragments
from workbench.native import NativeOutcome
from workbench.paths import ProjectError

INVALID = (KeyError, ValueError, TypeError, IndexError, ProjectError, NativeOutcome)


def observe(data):
    start = perf_counter_ns()
    doc = core.DesignInput(data['name'], data['gdd'].encode(), 'utf-8', data['gdd'])
    source = core.MechanicSource(doc.sha256, 2, doc)
    rows = list(source.lines())
    check = mechanics_fragments.Citations(source, rows, range(1, len(rows)+1))
    issued = mechanics_fragments._issued('\n'+json.dumps(dict(fragments=data['fragments'])))
    if data['fragments']:
        regenerated = [list(v) for v in mechanics_fragments.fragments(
            source, ((n,t) for n,(_,t,_) in enumerate(rows,1) if t.strip()))]
        if regenerated != data['fragments']:
            raise ValueError('changed_index')
    counts = Counter()
    by_line = defaultdict(dict)
    details = []
    base = dict(source_sha=doc.sha256, answer_sha=core.hash_bytes(data['answer']))

    def pairs(values):
        result = dict(values)
        if len(result) != len(values):
            counts['duplicates'] += 1
        return result

    try:
        raw = json.loads(data['answer'], object_pairs_hook=pairs)
    except ValueError:
        return dict(base, status='invalid_json', verify_us=core.elapsed(start))
    known = {q['id'] for q in raw.get('quantities', []) if isinstance(q, dict) and 'id' in q}
    for group_no, group in enumerate(raw['mechanisms']):
        for fact_no, fact in enumerate(group['facts']):
            counts['all_facts'] += 1
            if fact['status'] != 'explicit':
                counts['other_'+fact['status']] += 1
                continue
            refs = fact.get('source_refs') or []
            valid, spans, original = [], set(), set()
            counts['explicit'] += 1
            for ref in refs:
                counts['refs'] += 1
                try:
                    v = check.resolve(ref)
                except INVALID:
                    continue
                counts['old_refs'] += 1
                original.add((v['start'],v['end']))
                if ('ref' in ref or 'part' in ref) and not mechanics_fragments._allowed(ref, issued):
                    continue
                if doc.text[v['start']:v['end']] != v['excerpt'] or v['sha256'] != doc.sha256:
                    raise ValueError('source_mismatch')
                valid.append(v)
                spans.add((v['start'],v['end']))
            counts['valid_refs'] += len(valid)
            if 1 <= len(refs) <= 5 and len(original) == len(refs):
                counts['old_anchored'] += 1
            if 1 <= len(refs) <= 5 and len(spans) == len(refs):
                counts['anchored'] += 1
                try:
                    source._fact(fact, rows, check, known)
                except INVALID:
                    state = 'other_field_error'
                else:
                    state = 'valid'
                    for v in valid:
                        by_line[v['line']][v['excerpt']] = True
            else:
                state = 'invalid_citation'
            counts[state] += 1
            details.append([group_no, fact_no, state, len(refs), len(valid),
                            sorted({v['line'] for v in valid}), fact.get('kind')])
    lines = [[n,list(items)] for n,items in sorted(by_line.items())]
    source_checks = []
    for n, quotes in lines:
        line = rows[n-1][1]
        chunks = kb_review.actions(line)
        if len(chunks) > 32 or any(len(t)>1024 for t in chunks):
            continue
        for idx, text in enumerate(chunks):
            following = chunks[idx+1] if idx+1 < len(chunks) else ''
            # Local-only control: no external results or candidate effects.
            neutral = kb_review._contrast(line, text, '\n'.join(quotes),
                                          dict(status='zero_hit',candidates=[]), following)
            if neutral['findings'] or neutral['question']:
                source_checks.append([n,idx,neutral['findings'],neutral['question']])
    return dict(base, status='valid', counts=counts, details=details, lines=lines,
                source_checks=source_checks, verify_us=core.elapsed(start))


def main():
    denied = core.seal()
    data = core.receive()
    a = observe(data)
    core.emit('A', a)
    b = observe(data)
    if b['status'] == 'valid':
        b.update(core.review(data, b))
    if denied:
        raise PermissionError
    core.emit('B', b)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        core.emit('failed', type(error).__name__)
        sys.exit(1)
