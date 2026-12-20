# Exploratory follow-up: preserve the frozen first query. Pack only omitted quotes.
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from .assess import samples
from .gate import OUT, check, encode, freeze, offline, sha
from .replay import call, prepare, fragments, MechanicSource, DesignInput, pack


def segments(s, data):
    check(sha(data['gdd'].encode())==s['source'] and sha(data['answer'].encode())==s['answer'], 'pair')
    doc = DesignInput(data['name'],data['gdd'].encode(),'utf-8',data['gdd'])
    model = MechanicSource(doc.sha256,2,doc)
    lines = list(model.lines())
    pointer = fragments.Citations(model,lines,range(1,len(lines)+1))
    raw = json.loads(data['answer'])['mechanisms']
    extra = []
    for g in s['groups']:
        if not g['omitted']:
            continue
        facts = raw[g['g']-1]['facts']
        quotes = [[pointer.resolve(r)['excerpt'] for r in facts[i-1]['source_refs']] for i,_,_ in g['details']]
        unique = dict.fromkeys(t.strip() for t in [g['title']]+[q[i] for i in range(max(map(len,quotes)))
                                  for q in quotes if len(q)>i] if t.strip())
        check(pack(unique)==(g['text'],g['omitted']), 'first query')
        pending = list(unique)
        count = 0
        while pending:
            batch, rest = [], []
            for text in pending:
                (batch if len(' '.join(batch+[text]))<=1024 else rest).append(text)
            check(batch, 'oversized')
            if count:
                extra.append([g['g'],len(batch),' '.join(batch)])
            else:
                check(len(rest)==g['omitted'] and ' '.join(batch)==g['text'], 'first pass')
            count += 1
            pending = rest
    return extra


def main():
    todo = {s['name']:s for s,_ in samples() if any(g['omitted'] for g in s['groups'])}
    tasks = []
    for meta,data in prepare.inputs(False):
        key = prepare.key(meta)
        if key in todo:
            tasks.append((key,segments(todo.pop(key),data)))
    check(not todo and sum(n for _,t in tasks for _,n,_ in t)==9855, 'omissions')
    print('documents',len(tasks),'extra queries',sum(len(t) for _,t in tasks),flush=True)
    with offline() as root:
        def run(pair):
            name,extra = pair
            result = call(root,dict(groups=[t for _,_,t in extra],order='C',details=[]))['C']
            check(len(result['rows'])==len(extra), 'length')
            return dict(queries=extra,result=result)
        with ThreadPoolExecutor(2) as pool:
            output = dict(zip([n for n,_ in tasks],pool.map(run,tasks),strict=True))
    print('segments',freeze(OUT/'segments.json',dict(frozen=sha((OUT/'frozen.json').read_bytes()),
                              script=sha(Path(__file__).read_bytes()),games=output)))


if __name__=='__main__':
    main()
