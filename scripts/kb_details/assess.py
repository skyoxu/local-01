# ADR-0053. Independent read-only measurement, exclusively after freezing both arms.
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import csv
import io
import json

from scripts.kb_replay import run, score
from scripts.kb_replay.prepare import ARCHIVE, rows, key, require, digest
from .runner import validated, folder


def measure(pair, historical, spans):
    meta, a, b = pair['input'], pair['A'], pair['B']
    require(meta['status']==historical['status'] and len(spans)==int(historical['rules']), 'historic_status')
    m = Counter(samples=1, rules_all=len(spans), strict_whole=int(historical['candidate']=='pass'))
    result = dict(size=meta['size'], game=meta['game'], metrics=m, signals=[])
    if not a:
        require(meta['status']=='over_limit' and b is None, 'missing_input')
        m['unsent'] = 1
        return result
    require(a['answer_sha']==historical['answer_sha256'], 'answer_changed')
    require(all(a[k]==b[k] for k in a if k!='verify_us'), 'asymmetric_control')
    m['answers'] = 1
    if a['status']=='invalid_json':
        require(not historical['explicit'] and not pair['requests'], 'unreadable')
        m['invalid_json'] = 1
        return result
    c=Counter(a['counts'])
    for k, name in [('explicit','explicit'),('old_refs','valid_refs'),('refs','refs'),
                    ('old_anchored','anchored'),('all_facts','raw_facts')]:
        require(c[k]==int(historical[name]), 'historic_'+k)
    m.update(c)
    m.update(readable=1, rules=len(spans), duplicate_file=int(bool(c['duplicates'])),
             batches=len(b['batches']), extra_us=b['review_us'], a_us=a['verify_us'], b_us=b['verify_us'])
    require(m['explicit']==m['valid']+m['invalid_citation']+m['other_field_error']==len(a['details']),
            'denominator')
    cited={n for n,_ in a['lines']}
    m['cited_lines']=len(cited)
    # Results on whole cited lines. Attribute local findings separately from new reference questions.
    considered, with_hits, with_related, confirmed, asked, noticed = (set() for _ in range(6))
    by_source=defaultdict(set)
    by_line=Counter()
    local={(n,index):(findings,question) for n,index,findings,question in a['source_checks']}
    for batch in b['batches']:
        for row in batch['items']:
            n=row['line']
            require(n in cited, 'unverified_line')
            action = (n,by_line[n])
            by_line[n]+=1
            considered.add(n)
            findings,question=local.pop(action,([], ''))
            m.update(queries=1,truncated=int(row['truncated']))
            m['q_'+row['status']]+=1
            require(row['searched']==2183, 'wrong_scope')
            if row['candidates']:
                with_hits.add(n)
            relevant=set()
            for hit in row['candidates']:
                src=hit['source']
                relation=hit['comparison']
                m.update(candidates=1)
                m['rel_'+relation]+=1
                m['from_'+src]+=1
                relevant.add(src)
                by_source[src].add(n)
                if relation!='insufficient':
                    with_related.add(n)
                if relation in ('different_effect','equivalent'):
                    confirmed.add(n)
            for src in relevant:
                m['q_from_'+src]+=1
            if row['text'].isdigit():
                m['numeric_candidates']+=len(row['candidates'])
            m['a_signals']+=len(findings)
            m['b_signals']+=len(row['findings'])
            m['changed_signals']+=int(findings!=row['findings'])
            m['a_questions']+=int(bool(question))
            m['b_questions']+=int(bool(row['question']))
            if question!=row['question']:
                m['changed_questions']+=1
                asked.add(n)
            if findings or row['findings']:
                noticed.add(n)
            if question or findings or row['question'] or row['findings'] or n in confirmed:
                result['signals'].append(dict(line=n,part=action[1],origin=row['origin'],
                    a=[f['kind'] for f in findings],b=[f['kind'] for f in row['findings']],
                    changed_question=question!=row['question']))
    skipped=set(b['skipped'])
    require(not local and considered.isdisjoint(skipped) and considered|skipped==cited,'missing_actions')
    m.update(consulted_lines=len(considered),skipped_lines=len(skipped),hit_lines=len(with_hits))
    for arm in ('A','B'):
        # Score evidence carried by the two outputs independently; no speculative acceptance.
        arm_lines={n for n,_ in pair[arm]['lines']}
        m[arm+'_span_all']=sum(arm_lines.issuperset(span) for span in spans)
        m[arm+'_span_any']=sum(bool(arm_lines.intersection(span)) for span in spans)
        m[arm+'_valid']=sum(v[2]=='valid' for v in pair[arm]['details'])
    m['historical_span_any']=int(historical['line_hits'])
    m['uncovered']=m['rules']-m['B_span_all']
    for _,_,state,_,_,ns,_ in a['details']:
        if state!='valid':
            continue
        m['consulted']+=int(considered.issuperset(ns))
        m['reached']+=int(bool(considered.intersection(ns)))
        m['hit_details']+=int(bool(with_hits.intersection(ns)))
        m['related_details']+=int(bool(with_related.intersection(ns)))
        m['relation_details']+=int(bool(confirmed.intersection(ns)))
        m['question_change_details']+=int(bool(asked.intersection(ns)))
        m['signal_line_details']+=int(bool(noticed.intersection(ns)))
        for src in by_source:
            m['detail_from_'+src]+=int(bool(by_source[src].intersection(ns)))
    require(m['valid']==m['A_valid']==m['B_valid'], 'invalid_count')
    return result


def calculate(name, pilot=False):
    path=folder(name)
    phase='pilot' if pilot else 'full'
    frozen=digest((path/(phase+'.json')).read_bytes())
    pairs=dict(validated(path,pilot))
    # No scoring data opened above.
    data=(ARCHIVE/'blind-by-game.csv').read_bytes()
    require(digest(data)==score.CSV_LOCK,'historical_lock')
    history={key(r):r for r in csv.DictReader(io.StringIO(data.decode('utf-8-sig')))}
    results=[measure(pairs[key(r)],history[key(r)],score.citations(r)) for r in rows(pilot)]
    totals=defaultdict(Counter)
    for row in results:
        m=row['metrics']
        groups=['all',row['size']]
        if m['readable']:
            groups.append('duplicates' if m['duplicate_file'] else 'unique_fields')
            groups.append('whole' if m['strict_whole'] else 'partial')
        for group in groups:
            totals[group].update(m)
    payload=dict(frozen=frozen,scorer=digest(Path(__file__).read_bytes()),rows=results,totals=totals)
    sha=run.freeze(path/('details-'+phase+'.json'),payload)
    print('scored',sha)
    print(json.dumps(totals['all'],sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('phase',choices=['pilot','full'])
    args=parser.parse_args()
    calculate(args.name,args.phase=='pilot')
