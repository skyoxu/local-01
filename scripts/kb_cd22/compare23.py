"""ADR-0053. Fixed-query comparison against the new native reader, no index substitution."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .assess import samples
from .controls23 import CHECKS, EXTRA
from .gate import SRC, check, encode, ENV, freeze, items, OUT, PACK, read, sha
from .replay import run
import json


HERE = Path(__file__).resolve().parent
TARGET = OUT.parent/"cd23-9937884c"
BUNDLE = PACK.parents[1]/"capability-v2.3/evaluation"
FILES = ["reader.py","ranking.py","senses.py","reader23.py","view.json"]
PIN = "9937884c7e05c0eacf0fd9b07e4a842609e2b4383f2a89f5d5e18bf612899f95"


def corpus():
    check(sha((OUT/"frozen.json").read_bytes())=="4b21305c557a22d88ab73bc31bcc0d83bf37d5d61a24d60b0fb1e56bb8ce8972"
          and sha((OUT/"segments.json").read_bytes())=="58ea041fb16fa44ff495bf50ac999318dfbe713f52fea51993137b141b6ebe7e", "history")
    games = read(OUT/"segments.json")["games"]
    for s,_ in samples():
        queries, groups, details = [], [], []
        name = s["name"]
        extra = defaultdict(list)
        for g,n,txt in games.get(name,{}).get("queries",[]):
            extra[g].append(txt)
        for g in s["groups"]:
            texts = [g["text"]]+extra[g["g"]]
            groups.append([g["g"],len(queries),len(texts)])
            queries.extend(texts)
            details.extend(t for _,t,_ in g["details"])
        yield name,groups,dict(C=queries,D=queries,E=details)


def call(root, receipt, fields):
    args = [sys.executable,"-B","-I",str(HERE/"worker23.py"),receipt["view_sha256"]]
    proc = subprocess.run(args,cwd=root,input=encode(fields)+b"\n",capture_output=True,env=ENV,timeout=150)
    check(proc.returncode==0,proc.stderr[-700:])
    sealed, reply = map(json.loads,proc.stdout.splitlines())
    check(sealed==["sealed",run.DENIED] and reply[0]=="results","sealing")
    return reply[1]


def probe(root,receipt):
    texts = [t for row in CHECKS for t in row[2:]]+EXTRA
    request = dict(schema="local-capability.request.v2",mode="evaluation",snapshot_id=receipt["snapshot_id"],
                   filter_sha256=receipt["filter_sha256"],items=items(texts,"D"))
    cli = subprocess.run([sys.executable,"-B","-I","reader23.py","--mode","evaluation","--view-sha256",
                          receipt["view_sha256"]],input=encode(request),env=ENV,cwd=root,capture_output=True,timeout=100)
    check(cli.returncode==0,cli.stderr[-300:])
    response = json.loads(cli.stdout)["items"]
    check(call(root,receipt,dict(control=texts))["control"]==sha(encode(response)), "CLI parity")
    return response


def main():
    receipt = read(BUNDLE/"receipt.json")
    check(sha((BUNDLE/"receipt.json").read_bytes())=="45c532ffbad08b13278d36ee0512c1a17c94d53ea8da25c3264d0de69155db27"
          and receipt in read(SRC/"v23/receipts.json") and receipt["mode"]=="evaluation"
          and PIN==receipt["zip_sha256"]==sha((BUNDLE/"bundle.zip").read_bytes()),"pin")
    TARGET.mkdir(exist_ok=True)
    stamp = sha(encode([PIN]+[sha((HERE/name).read_bytes()) for name in ("worker23.py","controls23.py","compare23.py")]))
    with TemporaryDirectory(dir=TARGET) as directory:
        root = Path(directory)
        with ZipFile(BUNDLE/"bundle.zip") as z:
            for n in FILES:
                (root/n).write_bytes(z.read(n))
        check(sha((root/"view.json").read_bytes())==receipt["view_sha256"],"view")
        v = read(root/"view.json")
        check(set(v["sources"])=={"genres","gdi","ogm","glb"} and
              all(doc["source"]!="a2z" for doc in v["documents"].values()) and
              not any("bin_bit" in t for t in v["nodes"]), "isolation")
        del v
        controls = freeze(TARGET/"controls.json",probe(root,receipt))
        print("CLI parity 32",flush=True)

        def one(data):
            name,groups,queries = data
            path = TARGET/(name+".json")
            q = sha(encode(queries))
            if path.exists():
                prior = read(path)
                check(prior["stamp"]==stamp and prior["q"]==q and prior["groups"]==groups
                      and sha(encode(prior["rows"]))==prior["checksum"],"resume")
                return sha(path.read_bytes())
            rows = call(root,receipt,queries) if groups else dict(C=[],D=[],E=[])
            check(all(len(rows[a])==len(queries[a]) for a in "CDE"),"rows")
            digest = freeze(path,dict(stamp=stamp,groups=groups,q=q,rows=rows,checksum=sha(encode(rows))))
            print(name,len(groups),flush=True)
            return digest

        work = list(corpus())
        check(len(work)==100 and sum(len(q["C"]) for _,_,q in work)==3246
              and sum(len(q["E"]) for _,_,q in work)==24590,"cohort")
        with ThreadPoolExecutor(2) as pool:
            pairs = dict(zip([m[0] for m in work],pool.map(one,work),strict=True))
        check(receipt==read(BUNDLE/"receipt.json") and receipt in read(SRC/"v23/receipts.json"),"release changed")
        print("complete",freeze(TARGET/"manifest.json",dict(pairs=pairs,stamp=stamp,controls=controls,pin=PIN)))


if __name__=="__main__":
    main()
