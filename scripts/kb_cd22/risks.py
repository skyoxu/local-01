# Diagnostics and union with follow-up chunks; no re-ranking of previously returned candidates.
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from .assess import samples, bundle, caps
from .gate import sha, read, check, freeze, OUT
from . import segment


def is_game(m):
    return m[0].startswith('map.') and m[1]==m[0][4:].split('/')[0]


def main():
    extra = read(OUT/'segments.json')
    check(extra['frozen']==sha((OUT/'frozen.json').read_bytes())
          and extra['script']==sha(Path(segment.__file__).read_bytes()), 'follow-up')
    v = bundle()
    rev = defaultdict(set)
    added = set(v['changes']['added'])
    for e in v['edges']:
        if e['kind']=='supports':
            rev[e['to']].add(e['from'])
    overlap = sorted([(len(rev[a]&rev[b])/len(rev[a]|rev[b]),a,b,len(rev[a]&rev[b]),len(rev[a]|rev[b]))
                      for a,b in combinations(sorted(rev),2) if a in added or b in added],reverse=True)
    c, terms = Counter(), Counter()
    for s,r in samples():
        if not r:
            continue
        record = extra['games'][s['name']]
        c['seconds'] += record['result']['seconds']
        extras, counts = defaultdict(list), Counter()
        for (g,n,q),row in zip(record['queries'], record['result']['rows'],strict=True):
            extras[g].append(row)
            counts[g] += n
            c['extra_queries'] += 1
            c['quotes'] += n
            c['effects'] += sum(m[2] in ('equivalent','different_effect') for m in row[2])
        z = 0
        for g,x in zip(s['groups'],r['C']['rows'],strict=True):
            es = r['E']['rows'][z:z+len(g['details'])]
            z += len(es)
            h = any(e[2] for e in es)
            check(counts[g['g']]==g['omitted'], 'group')
            union = [x]+extras[g['g']]
            f = any(y[2] for y in union)
            c['F_hit'] += f
            c['F_caps'] += any(caps(y) for y in union)
            c['F_clean_caps'] += any(m[3] and not is_game(m) for y in union for m in y[2])
            c['F_new'] += f and not x[0]
            c['F_restored'] += h and not x[0] and f
            c['E_only_packed'] += h and not x[0] and bool(g['omitted'])
            for arm,row in [('C',x)]+[('E',e) for e in es]:
                if not row[2]:
                    continue
                flags = [is_game(m) for m in row[2]]
                alt = [m for m in row[2] if not is_game(m)]
                c[arm+'_first_game'] += flags[0]
                c[arm+'_any_game'] += any(flags)
                c[arm+'_only_game'] += all(flags)
                c[arm+'_non_game_cap'] += any(m[3] for m in alt)
                c[arm+'_non_game_added'] += bool({t for m in alt for t in m[3]}&added)
                c[arm+'_alias'] += sum(flags)
                c[arm+'_one_new_only'] += bool(caps(row)) and all(t in added and len(rev[t])==1 for t in caps(row))
                if flags[0] and arm=='C':
                    terms[row[2][0][1]] += 1
    check(c['quotes']==9855 and c['extra_queries']==1262, 'follow-up coverage')
    print('risks',freeze(OUT/'risks.json',dict(segments=sha((OUT/'segments.json').read_bytes()),
                       counts=c,terms=terms,overlap=overlap[:5],high=sum(t[0]>=.8 for t in overlap))))


if __name__=='__main__':
    main()
