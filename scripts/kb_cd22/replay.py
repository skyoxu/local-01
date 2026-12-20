# Offline post-extraction diagnostics only. ADR-0053.
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import time

from scripts.kb_details import runner
from scripts.kb_replay import run, prepare
from workbench import mechanics_fragments as fragments
from workbench.mechanics import MechanicSource
from workbench.gds_sources import DesignInput
from .gate import AB, OUT, ENV, HEADER, ZIP, check, encode, freeze, items, native, offline, read, sha

HERE=Path(__file__).parent.resolve()
LOCK='452bc1954ae114767a293e94b609578d2d0026201bde101e3a16f99bd0c9842d'
GATE='fdfd03eb806e3a3d09a85af07fd90d372a38ad8e73d916d775557b38384da40e'


def pack(parts):
    # Keep exact excerpts; one per fact before supplementary references.
    selected=[]
    omitted=0
    for part in dict.fromkeys(p.strip() for p in parts):
        if not part:
            continue
        if len(' '.join(selected+[part]))<=1024:
            selected.append(part)
        else:
            omitted+=1
    check(bool(selected),'empty query')
    return ' '.join(selected),omitted


def source(data,pair):
    doc=DesignInput(data['name'],data['gdd'].encode(),'utf-8',data['gdd'])
    model=MechanicSource(doc.sha256,2,doc)
    lines=list(model.lines())
    citations=fragments.Citations(model,lines,range(1,len(lines)+1))
    a=pair['A']
    check(a['source_sha']==doc.sha256 and a['answer_sha']==sha(data['answer'].encode()),'wrong document')
    raw=json.loads(data['answer'])['mechanisms']
    groups=defaultdict(list)
    all_ids=set()
    for g,i,state,_,_,ns,_ in a['details']:
        all_ids.add(g)
        if state!='valid':
            continue
        refs=raw[g]['facts'][i]['source_refs']
        ptr=[citations.resolve(r) for r in refs]
        check(sorted({v['line'] for v in ptr})==ns,'citation drift')
        groups[g].append((i+1,[v['excerpt'] for v in ptr]))
    rows=[]
    for g,facts in groups.items():
        quotes=[quotes for _,quotes in facts]
        title=raw[g].get('title') or ''
        merged=[q[i] for i in range(max(map(len,quotes))) for q in quotes if len(q)>i]
        query,omitted=pack([title]+merged)
        details=[[i,*pack(q)] for i,q in facts]
        rows.append(dict(g=g+1,title=title,text=query,omitted=omitted,details=details))
    return rows,len(all_ids)


def inputs():
    check(sha((AB/'full.json').read_bytes())==LOCK and sha((OUT/'gate.json').read_bytes())==GATE,'locks')
    pairs=dict(runner.validated(AB,False))
    for meta,data in prepare.inputs(False):
        name=prepare.key(meta)
        v=pairs.pop(name)
        check(v['input']==meta and meta['status'] in ('completed','over_limit'),'input changed')
        status=v['A']['status'] if data else 'over_limit'
        rows,count=source(data,v) if status=='valid' else ([],0)
        yield dict(name=name,status=status,all_groups=count,groups=rows,source=meta['source_sha'],
                   answer=meta.get('answer_sha'))
    check(not pairs,'unpaired')


def call(root,payload):
    raw=encode(payload)
    check(len(raw)<4*1024*1024,'worker size')
    proc=subprocess.run([sys.executable,'-I','-B',str(HERE/'worker.py')],cwd=root,env=ENV,
                        input=raw+b'\n',capture_output=True,timeout=150)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors='replace')[-820:])
    msg,record=map(json.loads,proc.stdout.splitlines())
    check(msg==['sealed',run.DENIED] and record[0]==('verified' if 'check' in payload else 'results'),'isolation')
    return record[1]


def compare(root,req):
    expected=native(root,dict(HEADER,items=req))['items']
    check(call(root,dict(check=req))==sha(encode(expected)),'CLI mismatch')
    return dict(count=len(req),input=sha(encode(req)),output=sha(encode(expected)))


def controls(root,samples):
    # Compare full output including rankings and evidence to unmodified one-shot CLI.
    gate=read(OUT/'gate.json')['records']
    fixtures=[items([q['q'] for q in gate[prof]],prof) for prof in 'CD']
    tests={}
    for s in samples:
        if not s['groups']:
            continue
        g=s['groups']
        queries=[v['text'] for v in g[:3]+g[-2:]]+[v['details'][0][1] for v in g[:3]]
        req=items(queries*2,'C')
        for q in req[len(queries):]:
            q['profile']='D'
        tests[s['name']]=req
        if len(tests)>=2:
            break
    tests.update(dict(zip(['controls-C','controls-D'],fixtures)))
    with ThreadPoolExecutor(2) as pool:
        results=dict(zip(tests,pool.map(lambda req:compare(root,req),tests.values())))
    return results


def process(root,s,stamp):
    target=OUT/(s['name']+'.json')
    fingerprint=sha(encode(s))
    if target.exists():
        old=read(target)
        check(old['stamp']==stamp and old['input']==fingerprint and old['checksum']==sha(encode(old['data'])),'resume')
        return sha(target.read_bytes())
    groups=s['groups']
    result={}
    if groups:
        order='CDE' if int(fingerprint[0],16)%2 else 'DCE'
        payload=dict(groups=[r['text'] for r in groups],order=order,
                     details=[t for r in groups for _,t,_ in r['details']])
        result=call(root,payload)
        for arm in 'CDE':
            check(len(result[arm]['rows'])==len(payload['details' if arm=='E' else 'groups']),'shape')
    payload=dict(sample=s,results=result)
    value=freeze(target,dict(data=payload,input=fingerprint,stamp=stamp,checksum=sha(encode(payload))))
    print(s['name'],len(groups),round(sum(r['seconds'] for r in result.values()),2),flush=True)
    return value


def stamp():
    return sha(encode([LOCK,ZIP,GATE]+[sha((HERE/f).read_bytes()) for f in ['worker.py','replay.py','gate.py']]))


def main():
    start=time.perf_counter()
    samples=list(inputs())
    check(len(samples)==100 and sum(x['all_groups'] for x in samples)==2077
          and sum(len(x['groups']) for x in samples)==1984
          and sum(len(g['details']) for x in samples for g in x['groups'])==24590,'counts')
    print('paired 100 / 2077 / 1984 / 24590',flush=True)
    pin=stamp()
    with offline() as root:
        path=OUT/'parity.json'
        if not path.exists():
            tests=controls(root,samples)
            freeze(path,dict(stamp=pin,tests=tests))
        record=read(path)
        check(record['stamp']==pin and len(record['tests'])==4,'parity')
        print('native parity',sum(t['count'] for t in record['tests'].values()),flush=True)
        with ThreadPoolExecutor(2) as pool:
            hashes=dict(zip([s['name'] for s in samples],pool.map(lambda s:process(root,s,pin),samples)))
        check(stamp()==pin and len(hashes)==100,'incomplete')
        print('frozen',freeze(OUT/'frozen.json',dict(stamp=pin,parity=sha(path.read_bytes()),pairs=hashes)),
              round(time.perf_counter()-start,2))


if __name__=='__main__':
    main()
