"""ADR-0053. Reconstruct citations before comparison. Keep per-GDD execution isolated."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json

from workbench.kb_group import chunks
from .compare23 import TARGET, BUNDLE, PIN, call, FILES
from .gate import read, freeze, sha, check, encode, OUT
from .assess import samples
from .replay import DesignInput, MechanicSource, prepare, fragments


def make():
    prior = {s["name"]:s for s,_ in samples() if s["groups"]}
    manifest = read(TARGET/"manifest.json")
    check(manifest["pin"]==PIN, "pin")
    for meta,data in prepare.inputs(False):
        name = prepare.key(meta)
        if name not in prior:
            continue
        s = prior.pop(name)
        doc = DesignInput(name,data["gdd"].encode(),"utf-8",data["gdd"])
        check(s["source"]==doc.sha256 and s["answer"]==sha(data["answer"].encode()),"pair")
        model = MechanicSource(doc.sha256,2,doc)
        lines = list(model.lines())
        pointer = fragments.Citations(model,lines,range(1,len(lines)+1))
        raw = json.loads(data["answer"])["mechanisms"]
        path = TARGET/(name+".json")
        check(sha(path.read_bytes())==manifest["pairs"][name], "prior")
        record = read(path)
        queries = []
        changed = []
        old = read(OUT/"segments.json")["games"][name]["queries"]
        for g,(gid,start,size) in zip(s["groups"],record["groups"],strict=True):
            facts = raw[gid-1]["facts"]
            refs = [[pointer.resolve(q) for q in facts[i-1]["source_refs"]] for i,_,_ in g["details"]]
            texts = [x["text"] for x in chunks(g["title"],refs)]
            plain = [g["text"]]+[t for ident,_,t in old if ident==gid]
            check(len(queries)==start and gid==g["g"] and len(texts)==size and
                  all(t.replace("\n"," ")==p for t,p in zip(texts,plain,strict=True)),"boundaries")
            for text,orig in zip(texts,plain):
                if text!=orig:
                    changed.append(len(queries))
                queries.append(text)
        yield name,record,queries,changed
    check(not prior,"missing")


def main():
    receipt = read(BUNDLE/"receipt.json")
    check(sha((BUNDLE/"bundle.zip").read_bytes())==PIN==receipt["zip_sha256"],"zip")
    work = list(make())
    print("games",len(work),"changed",sum(len(x[3]) for x in work),flush=True)
    with TemporaryDirectory(dir=TARGET) as temp:
        root = Path(temp)
        with ZipFile(BUNDLE/"bundle.zip") as archive:
            for n in FILES:
                (root/n).write_bytes(archive.read(n))
        check(sha((root/"view.json").read_bytes())==receipt["view_sha256"], "view")
        def one(arg):
            name,record,queries,changed = arg
            rows = list(record["rows"]["D"])
            if changed:
                update = call(root,receipt,dict(D=[queries[i] for i in changed]))["D"]
                for i,row in zip(changed,update,strict=True):
                    rows[i] = row
            return dict(q=sha(encode(queries)),changed=changed,rows=rows)
        with ThreadPoolExecutor(2) as pool:
            result = dict(zip([x[0] for x in work],pool.map(one,work),strict=True))
    print("boundary",freeze(TARGET/"boundary.json",dict(games=result,pin=PIN,
          original=sha((TARGET/"manifest.json").read_bytes()))))


if __name__=="__main__":
    main()
