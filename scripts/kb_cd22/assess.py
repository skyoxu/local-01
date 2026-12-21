# Post-freeze diagnostics only. No semantic gold labels on the historical corpus.
from collections import Counter, defaultdict
import csv
from io import StringIO
import json
import re
import statistics
from zipfile import ZipFile

from .gate import AB, OUT, PACK, VIEW, ZIP, read, check, freeze, sha, encode
from .replay import stamp, GATE, LOCK


def csvfile(name, rows):
    buf = StringIO(newline='')
    writer = csv.DictWriter(buf, list(rows[0]), lineterminator='\r\n')
    writer.writeheader()
    for row in rows:
        safe = {k: "'" + t if isinstance(t, str) and t.lstrip().startswith(('=', '+', '-', '@')) else t
                for k, t in row.items()}
        writer.writerow(safe)
    path = OUT/name
    content = buf.getvalue().encode('utf-8-sig')
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(content)
    check(path.read_bytes()==content, 'CSV drift')
    return sha(content)


def bundle():
    check(sha((PACK/'bundle.zip').read_bytes())==ZIP, 'ZIP')
    with ZipFile(PACK/'bundle.zip') as z:
        raw = z.read('view.json')
    check(sha(raw)==VIEW, 'view')
    return json.loads(raw)


def samples():
    raw = (OUT/'frozen.json').read_bytes()
    meta = json.loads(raw)
    # Read-only historical evidence predates the release-path migration. Never resume it as a new run.
    historical = sha(raw) == '4b21305c557a22d88ab73bc31bcc0d83bf37d5d61a24d60b0fb1e56bb8ce8972'
    expected = '1e55eb9739132689f41cb5ae6cd627cbc8cc61ab58bb4cbdc2b0b2e151a8e53d' if historical else stamp()
    check(meta['stamp']==expected and meta['parity']==sha((OUT/'parity.json').read_bytes())
          and len(meta['pairs'])==100, 'manifest')
    for name, digest in meta['pairs'].items():
        path = OUT/(name+'.json')
        raw = path.read_bytes()
        check(sha(raw)==digest, name)
        r = json.loads(raw)
        s = r['data']['sample']
        check(r['input']==sha(encode(s)) and r['stamp']==meta['stamp'] and s['name']==name
              and sha(encode(r['data']))==r['checksum'], name)
        yield s, r['data']['results']


def baseline():
    p = AB/'details-full.json'
    check(sha(p.read_bytes())=='3dbd57628af4e5ec7ea6103b2d379181affc7408f25a4573bcf47ca4837df472'
          and sha((AB/'full.json').read_bytes())==LOCK and sha((OUT/'gate.json').read_bytes())==GATE, 'history')
    return read(p)['totals']['all']


def controls(links):
    gate = read(OUT/'gate.json')['records']
    out = Counter()
    for arm in 'CD':
        for a, b in zip(gate[arm][:20:2], gate[arm][1:20:2]):
            zh, en = a['refs'], b['refs']
            out[arm+'zh'] += bool(zh)
            out[arm+'en'] += bool(en)
            out[arm+'same_first'] += bool(zh and en and zh[0]==en[0])
            out[arm+'shared_L2'] += bool(set(zh) & set(en))
            out[arm+'shared_L1'] += bool(set.union(set(),*(links[t] for t in zh))
                                         & set.union(set(),*(links[t] for t in en)))
    return out


def caps(row):
    return {t for m in row[2] for t in m[3]}


def refs(row):
    return [m[0] for m in row[2]]


def report(arm, rows, times, links, nodes, added):
    counts, terms, relations = Counter(), Counter(), Counter()
    used, first, origins = set(), set(), set()
    for row in rows:
        n, rel, ms = row
        check(len(ms)==min(n,10), 'limit')
        counts.update(dict(n=1, hit=n>0, multiple=n>1, truncated=n>10, candidates=n, shown=len(ms),
                           linked=bool(caps(row)), first_linked=bool(ms and ms[0][3]),
                           new=bool(caps(row)&added), only_new=bool(caps(row)) and caps(row)<=added,
                           several_caps=len(caps(row))>1))
        if ms:
            terms[ms[0][1]] += 1
            first.add(ms[0][0])
        relations[rel] += 1
        for ref, term, relation, ids in ms:
            check(set(ids)==links[ref], 'link mismatch')
            origins.add(ref)
            used.update(ids)
            counts['anchored'] += bool(nodes[ref]['parents'])
            counts['effect'] += relation in ('equivalent','different_effect')
    counts.update(distinct=len(origins), first=len(first), caps=len(used), added=len(used&added))
    return dict(counts=counts, relations=relations, terms=terms.most_common(12),
                seconds=round(sum(times),4), median=round(statistics.median(times),4),
                p95=round(sorted(times)[int(.95*len(times))],4))


def main():
    base = baseline()
    pairs = list(samples())
    v = bundle()
    nodes = v['nodes']
    links, reverse = defaultdict(set), defaultdict(set)
    for edge in v['edges']:
        if edge['kind']=='supports':
            links[edge['from']].add(edge['to'])
            reverse[edge['to']].add(edge['from'])
    added = set(v['changes']['added'])
    groups, games, audit = [], [], []
    rows, times = defaultdict(list), defaultdict(list)
    c = Counter()
    for sample, result in pairs:
        name = sample['name']
        gs = sample['groups']
        game = dict(name=name,status=sample['status'],explicit_groups=sample['all_groups'],groups=len(gs))
        c[sample['status']] += 1
        c['usable'] += bool(gs)
        c['all'] += sample['all_groups']
        for arm in 'CDE':
            run = result.get(arm,dict(seconds=0,rows=[]))
            for key, num in [('n',len(run['rows'])), ('hit',sum(bool(r[0]) for r in run['rows'])),
                             ('linked',sum(bool(caps(r)) for r in run['rows'])), ('seconds',run['seconds'])]:
                game[arm+'_'+key] = num
            if gs:
                times[arm].append(run['seconds'])
                rows[arm].extend(run['rows'])
        games.append(game)
        if not gs:
            continue
        offset = 0
        for g, x, y in zip(gs,result['C']['rows'],result['D']['rows'],strict=True):
            count = len(g['details'])
            es = result['E']['rows'][offset:offset+count]
            offset += count
            hit = sum(bool(e[0]) for e in es)
            eh = set().union(*(caps(e) for e in es))
            xr, yr = refs(x), refs(y)
            c.update(dict(groups=1, omitted=g['omitted'], packed=g['omitted']>0,
                          detail_omitted=sum(e[2] for e in g['details']),
                          han=bool(re.search('[\u3400-\u9fff]',g['text'])), changed=x!=y,
                          list_changed=xr!=yr, first_changed=xr[:1]!=yr[:1],
                          gained=not xr and bool(yr), lost=bool(xr) and not yr,
                          gained_cap=not caps(x) and bool(caps(y)), lost_cap=bool(caps(x)) and not caps(y),
                          new_cap=bool(caps(y)-caps(x)), drop_cap=bool(caps(x)-caps(y)),
                          C_only=bool(xr) and not hit, E_only=not xr and bool(hit),
                          both=bool(xr and hit), neither=not xr and not hit,
                          shared=bool(caps(x)&eh), both_caps=bool(caps(x) and eh),
                          c_only_caps=bool(caps(x)) and not eh, e_only_caps=bool(eh) and not caps(x)))
            record = dict(name=name,g=g['g'],title=g['title'],details=count,omitted=g['omitted'])
            for arm, r in [('C',x),('D',y)]:
                record.update({arm+'_n':r[0],arm+'_top':next(iter(refs(r)),''),
                               arm+'_term':r[2][0][1] if r[0] else '',arm+'_L1':' | '.join(sorted(caps(r)))})
            record.update(E_hits=hit,E_L1=' | '.join(sorted(eh)))
            groups.append(record)
            if xr:
                audit.append((sha((name+'#'+str(g['g'])).encode()),name,g['g'],xr[0]))
        check(offset==len(result['E']['rows']), 'unaligned')
    check(c['groups']==1984 and c['all']==2077 and len(rows['E'])==base['valid']==24590, 'population')
    reports = {a:report(a,rows[a],times[a],links,nodes,added) for a in 'CDE'}
    signatures = Counter(tuple(sorted(reverse[t])) for t in added if reverse[t])
    stats = dict(added=len(added), orphan=sum(not reverse[t] for t in added),
                 single=sum(len(reverse[t])==1 for t in added), shared=sum(n>1 for n in signatures.values()),
                 one_parent=sum(len(nodes[t]['parents'])==1 for t in added))
    output = dict(frozen=sha((OUT/'frozen.json').read_bytes()),baseline=base,totals=c,arms=reports,
                  catalog=stats,controls=controls(links),audit=sorted(audit)[:15],
                  groups=csvfile('by-group.csv',groups),games=csvfile('by-game.csv',games))
    print('score',freeze(OUT/'assessment.json',output))


if __name__=='__main__':
    main()
