# Keep the v2.2 candidate slate fixed, then compare associated L1 sets only.
from collections import defaultdict, Counter
import json
from zipfile import ZipFile

from .assess import samples
from .risks import is_game
from .gate import OUT, PACK, SRC, read, check, freeze, sha, native, offline, HEADER, encode


def main():
    old = PACK.parents[1]/'capability-v2.1/evaluation'
    receipt = read(old/'receipt.json')
    check(receipt in read(SRC/'v21/receipts.json') and receipt['mode']=='evaluation'
          and receipt['zip_sha256']==sha((old/'bundle.zip').read_bytes())
          =='518c07f1f529ccc8e47cab37812681f52ebca26589727a2c551eaea972df7005', 'v2.1')
    with ZipFile(old/'bundle.zip') as z:
        raw = z.read('view.json')
    check(sha(raw)==receipt['view_sha256'], 'view')
    v = json.loads(raw)
    check(v['mode']=='evaluation' and 'a2z' not in v['sources'], 'mode')
    links = defaultdict(set)
    for edge in v['edges']:
        if edge['kind']=='supports':
            links[edge['from']].add(edge['to'])
    counts = defaultdict(Counter)
    for s,r in samples():
        if not r:
            continue
        for arm in 'CE':
            for row in r[arm]['rows']:
                check(all(m[0] in v['nodes'] for m in row[2]), 'unpaired L2')
                for tag,items in [('all',row[2]),('without_game',[m for m in row[2] if not is_game(m)])]:
                    old_ids = set().union(*(links[m[0]] for m in items))
                    new_ids = set().union(*(m[3] for m in items))
                    counts[arm+'_'+tag].update(dict(old=bool(old_ids),new=bool(new_ids),
                        gained=not old_ids and bool(new_ids),lost=bool(old_ids) and not new_ids))
    with offline() as root:
        expected = read(PACK/'verified.json')['capability_pairs']
        queries = [x['query'] for x in expected]
        res = native(root,dict(HEADER,items=queries))['items']
        check(len(expected)==len(res)==20 and all(r['actual']==[m['node']['ref'] for m in x['matches']]
              for r,x in zip(expected,res)), 'L1 controls')
        first = sum(r['expected']==x['matches'][0]['node']['ref'] for r,x in zip(expected,res))
    print('link-only',freeze(OUT/'link-only.json',dict(counts=counts,first=first,controls=sha(encode(res)),
                            frozen=sha((OUT/'frozen.json').read_bytes()),old=receipt['zip_sha256'])))


if __name__=='__main__':
    main()
