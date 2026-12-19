"""ADR-0053. Separate post-freeze scoring. Rules and historical answer locks never reach workers."""
import argparse
from collections import Counter
import csv
import io
import json
import re

from .prepare import ARCHIVE, digest, key, require, rows
from .run import ALLOWED, directory, freeze, validate

CSV_LOCK = '8a0429920465c7b8d81956f815d83d0d00356eb046d69424bdc1e0a73a9f9b88'


def citations(row, *, rejected_source=None):
    raw = (ARCHIVE / row['rules']['path']).read_bytes()
    require(len(raw) == row['rules']['bytes'] and digest(raw) == row['rules']['sha256'], 'scoring_input_changed')
    rules = json.loads(raw)
    try:
        source = (ARCHIVE / row['gdd']['path']).read_bytes()
    except FileNotFoundError:
        if rejected_source == 'FileNotFoundError':
            return None
        raise
    # An input already rejected before dispatch has no comparable rule span.
    # Never relax the rule-key check or an actual pair's source lock.
    if rejected_source == 'gdd_mismatch' and digest(source) != row['gdd']['sha256']:
        return None
    require(digest(source) == row['gdd']['sha256'], 'scoring_input_changed')
    text = re.split(r'\r\n?|\n', source.decode())
    lines = []
    for rule in rules:
        ref = rule['provenance']['source']
        n, end = ref['line_start'], ref['line_end']
        require(ref['file'] == row['gdd']['upstream'] and 1 <= n <= end <= len(text)
                and '\n'.join(text[n-1:end]) == ref['quote'] == rule['provenance']['gdd_quote'], 'bad_rule')
        lines.append(range(n, end+1))
    return lines


def measure(record, lines, answer):
    meta, a, b = record['input'], record['A'], record['B']
    result = dict(size=meta['size'], game=meta['game'], status=meta['status'],
                  rules=len(lines) if lines is not None else None,
                  replay_us=record['elapsed_us'], reason=meta.get('reason'))
    if not a:
        return result
    require(answer == a['answer_sha'] == b['answer_sha'] == meta['answer_sha'], 'answer_mismatch')
    result.update(usage=meta['usage'], historical_s=meta['elapsed_s'], status=a['status'],
                  verify_a_us=a['verify_us'], verify_b_us=b['verify_us'], reason=a.get('reason'))
    if a['status'] != 'valid':
        result['diagnostic'] = a['diagnostic']
        return result
    cited = {n for n,_ in a['lines']}
    checks = a['checks']
    items = [item for batch in b['batches'] for item in batch['items']]
    findings = [dict(f, line=item['line']) for item in items for f in item['findings']]
    candidates = [c for item in items for c in item['candidates']]
    sources = {}
    for source in ALLOWED:
        subset = [c for c in candidates if c['source']==source]
        sources[source] = dict(appearances=len(subset), distinct=len({c['key'] for c in subset}),
                               queries=sum(any(c['source']==source for c in i['candidates']) for i in items),
                               comparison=Counter(c['comparison'] for c in subset))
    result.update(lines=len(cited), rule_lines=sum(cited.issuperset(span) for span in lines), open=a['open'],
                  explicit=a['explicit'], mechanisms=a['mechanisms'], facts=a['facts'], checks=checks,
                  transitions=a['transitions'], batches=len(b['batches']), reviewed_lines=len({i['line'] for i in items}),
                  review_us=b['review_us'], skipped=b['skipped'], queries=len(items), candidates=len(candidates),
                  numeric_queries=sum(i['text'].isdigit() for i in items),
                  numeric_candidates=sum(len(i['candidates']) for i in items if i['text'].isdigit()),
                  statuses=Counter(i['status'] for i in items), sources=sources, signals=findings,
                  questions=Counter(i['origin'] for i in items if i['question']), truncated=sum(i['truncated'] for i in items))
    return result


def summarize(items):
    posted = [r for r in items if 'usage' in r]
    valid = [r for r in posted if r['status']=='valid']
    metrics = ('replay_us','verify_a_us','verify_b_us','historical_s','lines','rule_lines','open',
               'explicit','mechanisms','facts','batches','reviewed_lines','review_us','queries','candidates','truncated',
               'numeric_queries','numeric_candidates')
    totals = {k:sum(r.get(k,0) for r in items) for k in metrics}
    known = [r['rules'] for r in items if r['rules'] is not None]
    totals['rules'] = sum(known) if len(known) == len(items) else None
    if totals['rules'] is None:
        totals.update(known_rules=sum(known), unavailable_rule_sets=len(items)-len(known))
    totals.update(total=len(items), sent=len(posted), valid=len(valid), accepted_rules=sum(r['rules'] for r in valid),
                  skipped=sum(len(r['skipped']) for r in valid),
                  status=Counter(r['status'] for r in items), reasons=Counter(r['reason'] for r in items if r['reason']),
                  signals=Counter(f['kind'] for r in valid for f in r['signals']),
                  tokens={k:sum(r['usage'][k] for r in posted) for k in ('input_tokens','output_tokens','total_tokens')})
    for field in ('statuses','questions'):
        totals[field] = sum((r[field] for r in valid), Counter())
    totals['sources'] = {}
    for source in ALLOWED:
        subsets = [r['sources'][source] for r in valid]
        totals['sources'][source] = dict(appearances=sum(s['appearances'] for s in subsets),
                                         queries=sum(s['queries'] for s in subsets),
                                         comparison=sum((s['comparison'] for s in subsets), Counter()))
    require(sum(s['appearances'] for s in totals['sources'].values()) == totals['candidates'], 'unbalanced')
    return totals


def score(folder, pilot):
    # Nothing below this gate is available during preparation or execution.
    records = validate(folder, pilot)
    raw = (ARCHIVE / 'blind-by-game.csv').read_bytes()
    require(digest(raw) == CSV_LOCK, 'changed_answer_manifest')
    answers = {key(r):r['answer_sha256'] for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))}
    items = []
    for row in rows(pilot):
        record = records[key(row)]
        unavailable = record['input']['status'] == 'input_invalid' and record['A'] is record['B'] is None
        reason = record['input'].get('reason') if unavailable else None
        items.append(measure(record, citations(row, rejected_source=reason), answers[key(row)]))
    totals = {size:summarize([r for r in items if r['size']==size]) for size in ('small','big')}
    totals['all'] = summarize(items)
    suffix = 'pilot' if pilot else 'full'
    locked = digest((folder/(suffix+'.json')).read_bytes())
    print('scored', freeze(folder/('score-'+suffix+'.json'), dict(frozen=locked, items=items, totals=totals)))
    print(json.dumps(totals, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('stage', choices=('pilot','full'))
    args = parser.parse_args()
    score(directory(args.name), args.stage=='pilot')
