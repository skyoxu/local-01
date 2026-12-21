# Pinned offline A2Z regression, evaluation side only (ADR-0053).
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT.parent / 'local04'
RELEASES = KB / 'kb/releases'
PACK = RELEASES / 'v2.2/evaluation'
SRC = KB / 'kb/capabilities'
BASE = ROOT / 'logs/local01/mechanics-evaluation/kb-a2z'
AB = BASE / 'details-ab1'
OUT = BASE / 'cd22'
ZIP = '94dc439102902d3a9980b418359f0ee7d2317afd943ab8703316968aff3b5ece'
VIEW = 'c50d7d1db0c32ca5b4810fd2c69e83982b554ddbab52e5a2cf3940210dd0b0a5'
HEADER = dict(schema='local-capability.request.v2', mode='evaluation',
              snapshot_id='kbc-3d96ebd0894484f3d4a25fe4',
              filter_sha256='18b50135c53f24fc7a6229247e6c595d782838a9222ff04fe28dca37a1efce0e')
ENV = {k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(raw):
    return sha256(raw).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()


def freeze(path,obj):
    data = encode(obj)+b'\n'
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(data)
    check(path.read_bytes()==data, 'freeze conflict '+path.name)
    return sha(data)


@contextmanager
def offline():
    OUT.mkdir(parents=True,exist_ok=True)
    raw = (PACK/'receipt.json').read_bytes()
    check(sha(raw) == '23e13f093e0eceddf3f30dea024b6b22305ac139d5decb5ffd42f0d9cb296df3', 'receipt')
    receipt = json.loads(raw)
    check(receipt in read(SRC/'v22/receipts.json') and receipt['zip_sha256']==ZIP
          and receipt['view_sha256']==VIEW and all(receipt[k]==HEADER[k] for k in ('snapshot_id','mode','filter_sha256')), 'receipt')
    with tempfile.TemporaryDirectory(dir=OUT) as folder:
        root=Path(folder)
        with (PACK/'bundle.zip').open('rb') as fp:
            check(sha(fp.read())==ZIP,'bundle')
            with zipfile.ZipFile(fp) as z:
                for name in ['reader.py','reader22.py','view.json']:
                    (root/name).write_bytes(z.read(name))
        check(sha((root/'view.json').read_bytes())==VIEW,'view')
        v=read(root/'view.json')
        check(set(v['sources'])=={'glb','gdi','genres','ogm'} and
              all(x['source']!='a2z' for x in v['documents'].values()) and
              not any('bin_bit' in r for r in v['nodes']),'forbidden source')
        del v
        yield root


def native(root,request,rc=0):
    proc=subprocess.run([sys.executable,'-I','-B','reader22.py','--mode','evaluation','--view-sha256',VIEW],
                        cwd=root,input=encode(request),capture_output=True,env=ENV,timeout=120)
    check(proc.returncode==rc, 'cli '+str(proc.returncode))
    return json.loads(proc.stdout)


def items(texts,profile):
    return [dict(id=str(i),text=t,level='L2',profile=profile,limit=10,command='query') for i,t in enumerate(texts)]


def checked_batch(root, queries, expected, case):
    reply = native(root, dict(HEADER, items=queries))
    check(reply.get("status") == "batch" and reply.get("schema") == "local-capability.result.v2"
          and reply.get("catalog_version") == "2026.12.3"
          and all(reply.get(k) == HEADER[k] for k in ("mode", "filter_sha256", "snapshot_id")), case)
    rows = reply["items"]
    check(len(rows) == len(queries) and sha(encode(rows)) == expected, case)
    return rows


def preflight(root):
    # Keep the control inputs and the independent oracle out of all sealed workers.
    from . import controls22

    check(native(root,dict(HEADER,filter_sha256='0'*64),6)['status']=='isolation_failed','filter')
    check(native(root,dict(HEADER,snapshot_id='missing'),3)['status']=='snapshot_missing','snapshot')
    check(native(root,dict(HEADER,id='x',command='open',ref='input.sort_side@0.1.0'),4)['status']=='id_missing','derived')
    records={}
    for case, queries in controls22.probes(SRC).items():
        request_sha, expected = controls22.PROBES[case]
        check(sha(encode(queries)) == request_sha, case + " request")
        records[case] = len(checked_batch(root, queries, expected, case))
    texts = [q for pair in controls22.pairs(SRC) for q in pair]
    tests=['Glass orchids turn into promises when the echo fades',
           'Glass orchids defy gravity and turn into promises when the echo fades',
           'Each turret recovers independently','All turrets share a cooldown',
           '每座炮塔独立冷却','所有炮塔共享冷却','Each turret takes a separate pause after firing']
    for profile in 'CD':
        req=dict(HEADER,items=items(texts+tests,profile))
        reply=native(root,req)
        check(reply['status']=='batch','profiles')
        records[profile]=[dict(q=r['text'],status=r['status'],comparison=r['comparison'],
                               refs=[x['node']['ref'] for x in r['matches']]) for r in reply['items']]
    result = dict(records=records,zip=ZIP,view=VIEW,negatives=['isolation_failed','snapshot_missing','id_missing'])
    check(sha(encode(result)+b'\n') == 'fdfd03eb806e3a3d09a85af07fd90d372a38ad8e73d916d775557b38384da40e',
          'gate drift')
    return result


if __name__=='__main__':
    with offline() as folder:
        result=preflight(folder)
        print('gate',freeze(OUT/'gate.json',result),result['records']['smoke'],result['records']['paired'])
