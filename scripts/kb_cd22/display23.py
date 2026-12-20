"""ADR-0053. Read-only audit of the final grouped display on the isolated corpus."""
from collections import Counter
import csv
from io import StringIO
from zipfile import ZipFile
import json

from .compare23 import TARGET, BUNDLE, PIN
from .gate import OUT, check, freeze, read, sha, encode
from .assess import samples
from .boundary23 import make
from workbench.kb_group import combine


def display(parts, rows):
    segments = [dict(text=t) for t in parts]
    pages = [dict(id=str(i),text=part,total=len(row),matches=[
        dict(ref=m[0],matched=m[1],basis=m[2],relation=m[3],entry=dict(abilities=m[4]))
        for m in row]) for i,(part,row) in enumerate(zip(parts,rows,strict=True))]
    return combine(segments,pages)["candidates"]


def main():
    final = read(TARGET/"boundary.json")
    check(final["original"]==sha((TARGET/"manifest.json").read_bytes()) and
          final["pin"]==PIN==sha((BUNDLE/"bundle.zip").read_bytes()), "pin")
    with ZipFile(BUNDLE/"bundle.zip") as z:
        v = json.loads(z.read("view.json"))
    evidence = read(OUT/"assessment.json")
    audit = {(n,g):ref for _,n,g,ref in evidence["audit"]}
    prior = read(OUT/"segments.json")["games"]
    first = {s["name"]:r for s,r in samples() if s["groups"]}
    basis, origins, counts = Counter(), Counter(), Counter()
    output = StringIO(newline="")
    writer = csv.writer(output,lineterminator="\r\n")
    writer.writerow(["样本","原组号","分段数","v2.2 有候选","v2.3 原分段有候选","v2.3 分行展示数",
                     "当前首项","依据","来源","关联能力","分行变化"])
    for name,record,queries,changed in make():
        current = final["games"][name]
        check(current["q"]==sha(encode(queries)) and current["changed"]==changed,"query drift")
        counts["games"] += 1
        counts["changed"] += len(changed)
        for idx,(g,i,n) in enumerate(record["groups"]):
            old = bool(first[name]["C"]["rows"][idx][0]) or any(row[0] for (gid,_,_),row in zip(
                prior[name]["queries"],prior[name]["result"]["rows"],strict=True) if gid==g)
            base = any(record["rows"]["D"][i:i+n])
            page = display(queries[i:i+n],current["rows"][i:i+n])
            cap = sorted({a for m in page for a in m["abilities"]})
            change = "新增" if page and not base else "减少" if base and not page else "不变"
            counts.update(dict(groups=1,queries=n,old=old,base=base,hit=bool(page),linked=bool(cap),
                               added=change=="新增",lost=change=="减少",multiple=len(page)>1,
                               earlier_only=old and not page,current_only=not old and bool(page),
                               audit=(name,g) in audit,audit_returned=(name,g) in audit and bool(page),
                               decisions=sum(h["relation"] in ("equivalent","different_effect")
                                             for m in page for h in m["hits"])))
            ref = label = origin = ""
            if page:
                ref, label = page[0]["ref"], page[0]["hits"][0]["basis"]
                origin = v["documents"][v["nodes"][ref]["parents"][0]]["source"]
                basis[label] += 1
                origins[origin] += 1
            writer.writerow([name,g,n,int(old),int(base),len(page),ref,label,origin," | ".join(cap),change])
    check(counts["groups"]==1984 and counts["old"]==998 and counts["audit"]==15,"cohort")
    p = TARGET/"by-group.csv"
    raw = output.getvalue().encode("utf-8-sig")
    if not p.exists():
        with p.open("xb") as stream:
            stream.write(raw)
    check(p.read_bytes()==raw,"CSV mismatch")
    print("verified",freeze(TARGET/"final.json",dict(counts=counts,basis=basis,origins=origins,
                            csv=sha(raw),boundary=sha((TARGET/"boundary.json").read_bytes()))))


if __name__=="__main__":
    main()
