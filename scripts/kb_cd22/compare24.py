"""ADR-0053. One sealed worker per document and release. Freeze before scoring."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from .compare23 import HERE, BUNDLE, PIN, FILES, TARGET
from .controls23 import CHECKS, EXTRA
from .gate import RELEASES, SRC, check, encode, ENV, freeze, items, OUT, read, sha
from .replay import run
from .queries24 import inputs

DEST = OUT.parent/"cd24-519eded7"
ZIP = "519eded7d858defef31884ad7ffe50e91ccb58444721fbe9c93ec7b133897cd3"


def install(temp,version):
    check(version in ("23", "24"), "unsupported comparison version")
    latest = version=="24"
    path = RELEASES/"v2.4/evaluation" if latest else BUNDLE
    pin = ZIP if latest else PIN
    receipt = (path/"receipt.json").read_bytes()
    expected = ("a60192eea17fbb7600f224638762aca3828d55155520a7c85fc645b8f94ca630" if latest else
                "45c532ffbad08b13278d36ee0512c1a17c94d53ea8da25c3264d0de69155db27")
    check(sha(receipt) == expected, "wrong release receipt")
    r = json.loads(receipt)
    check(r in read(SRC/("v"+version)/"receipts.json") and r["mode"]=="evaluation"
          and r["zip_sha256"]==pin==sha((path/"bundle.zip").read_bytes()),"release")
    folder = Path(temp)/version
    folder.mkdir()
    files = ["reader.py","reader24.py","ranking.py","evidence.py","senses.py","view.json"] if latest else FILES
    with ZipFile(path/"bundle.zip") as z:
        for f in files:
            raw = z.read(f)
            check(sha(raw)==(r["view_sha256"] if f=="view.json" else r["retrieval"][f]), "files")
            (folder/f).write_bytes(raw)
    v = read(folder/"view.json")
    check(all(v[k]==r[k] for k in ("mode","snapshot_id","filter_sha256","catalog_version"))
          and set(v["sources"])=={"genres","gdi","glb","ogm"}
          and all(doc["source"]!="a2z" for doc in v["documents"].values())
          and not any("bin_bit" in t for t in v["nodes"]), "scope")
    return folder,r


def call(folder,r,fields):
    raw = encode(fields)
    check(len(raw)<4*1024*1024,"worker size")
    p = subprocess.run([sys.executable,"-I","-B",str(HERE/"worker24.py"),r["view_sha256"],folder.name],
                       input=raw+b"\n",cwd=folder,env=ENV,capture_output=True,timeout=150)
    check(p.returncode==0,p.stderr[-650:])
    sealed,reply = map(json.loads,p.stdout.splitlines())
    check(sealed==["sealed",run.DENIED] and reply[0]=="results","seal")
    return reply[1]


def controls(folder,r):
    texts = [t for row in CHECKS for t in row[2:]]+EXTRA
    req = dict(schema="local-capability.request.v2",mode="evaluation",snapshot_id=r["snapshot_id"],
               filter_sha256=r["filter_sha256"],items=items(texts,"D"))
    p = subprocess.run([sys.executable,"-I","-B","reader"+folder.name+".py","--mode","evaluation",
                        "--view-sha256",r["view_sha256"]],input=encode(req),cwd=folder,env=ENV,
                       capture_output=True,timeout=120)
    check(p.returncode==0,p.stderr[-400:])
    rows = json.loads(p.stdout)["items"]
    check(len(rows)==32 and sha(encode(rows))==call(folder,r,dict(control=texts))["control"],"parity")
    if folder.name=="23":
        check(rows==read(TARGET/"controls.json"),"controls changed")
    return freeze(DEST/("controls"+folder.name+".json"),rows)


def main():
    for package in (BUNDLE, RELEASES/"v2.4/evaluation"):
        for name in ("receipt.json", "bundle.zip"):
            if not (package/name).is_file():
                raise FileNotFoundError(package/name)
    work = list(inputs())
    sizes = {key:sum(len(fields[key]) for _,_,fields in work) for key in "CDEHSN"}
    check(len(work)==100 and sizes["E"]==24590 and sizes["H"]==3246 and sizes["N"]==sizes["S"]
          and sum(len(m["groups"]) for _,m,_ in work)==1984,"counts")
    print("paired",sizes,flush=True)
    DEST.mkdir(exist_ok=True)
    stamp = sha(encode([PIN,ZIP]+[sha((HERE/(k+"24.py")).read_bytes()) for k in ("queries","compare","worker")]))
    with TemporaryDirectory(dir=DEST) as temp:
        readers = {k:install(temp,k) for k in ("23","24")}
        tests = {k:controls(*args) for k,args in readers.items()}
        print("CLI parity 32 x 2",flush=True)

        def one(task):
            name,meta,fields = task
            path = DEST/(name+".json")
            if path.exists():
                saved = read(path)
                check(saved["meta"]==meta and saved["stamp"]==stamp and
                      sha(encode(saved["results"]))==saved["checksum"],"resume")
                return sha(path.read_bytes())
            res = {}
            if meta["groups"]:
                for k in (("24","23") if int(meta["digest"][0],16)%2 else ("23","24")):
                    # Time the same S queries first on warm readers. Historical C/D/E/H are already frozen.
                    keys = "S" if k=="23" else "SNCDEH"
                    res[k] = call(*readers[k],{key:fields[key] for key in keys})
                    check(all(len(res[k][a]["rows"])==len(fields[a]) for a in keys),"length")
            saved = freeze(path,dict(meta=meta,stamp=stamp,results=res,checksum=sha(encode(res))))
            print(name,len(meta["groups"]),flush=True)
            return saved
        with ThreadPoolExecutor(3) as pool:
            pairs = dict(zip([x[0] for x in work],pool.map(one,work),strict=True))
        print("frozen",freeze(DEST/"manifest.json",dict(stamp=stamp,controls=tests,pairs=pairs,sizes=sizes,
                    pins=[PIN,ZIP])))


if __name__=="__main__":
    main()
