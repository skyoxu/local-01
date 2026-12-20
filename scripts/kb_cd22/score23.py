"""Post-freeze candidate diagnostics only. ADR-0053."""
from collections import Counter, defaultdict
from itertools import zip_longest
from .assess import samples
from .compare23 import TARGET, PIN, BUNDLE, SRC, corpus
from .controls23 import CHECKS, EXTRA
from .gate import OUT, check, freeze, read, sha, encode


def controls(rows):
    texts = [t for row in CHECKS for t in row[2:]]+EXTRA
    check([r["text"] for r in rows]==texts, "control order")
    c = Counter()
    for i,(concept,ability,*_) in enumerate(CHECKS):
        for idx in range(4):
            r = rows[4*i+idx]
            matches = r["matches"]
            detected = any(m["node"]["ref"].split("@")[0].split(":")[-1]==concept or
                           any(a.split("@")[0]==ability for a in m["node"]["linked"]) for m in matches)
            c["negative_with_target" if idx<2 else "positive_with_target"] += detected
            c["negative_with_any" if idx<2 else "positive_with_any"] += bool(matches)
            if idx>=2 and not detected:
                c["miss_"+str(4*i+idx)] += 1
    c["work"] = sum(bool(r["matches"]) and all(m["comparison"].get("basis")=="work"
                    for m in r["matches"]) for r in rows[24:26])
    c["generic"] = sum(bool(r["matches"]) for r in rows[26:28])
    c["mixed"] = sum(any(m["node"]["ref"].startswith("map.slay-the-spire/deck-composition")
                         for m in r["matches"]) for r in rows[28:30])
    c["novel"] = sum(bool(r["matches"]) for r in rows[30:])
    return c


def stats(result,rows):
    refs = {m[0] for m in rows}
    caps = {k for m in rows for k in m[4]}
    result.update(dict(n=1,hit=bool(refs),multiple=len(refs)>1,linked=bool(caps),
                       work=sum(m[2]=="work" for m in rows),
                       decision=any(m[3] in ("equivalent","different_effect") for m in rows)))
    return len(refs),len(caps)


def main():
    meta = read(TARGET/"manifest.json")
    receipt = read(BUNDLE/"receipt.json")
    check(PIN==meta["pin"]==receipt["zip_sha256"] and receipt in read(SRC/"v23/receipts.json"), "release")
    check(meta["controls"]==sha((TARGET/"controls.json").read_bytes())
          and sha((OUT/"contrast-controls.json").read_bytes())==
          "2c68eb0ffeec53139bb902734fbb861d23dd9e9b9e0f3df96c28802308d55b9d","controls")
    previous = read(OUT/"contrast-controls.json")
    now = read(TARGET/"controls.json")
    old = {s["name"]:r for s,r in samples()}
    audit = {(n,g):ref for _,n,g,ref in read(OUT/"assessment.json")["audit"]}
    summary = defaultdict(Counter)
    records, cases = [], []
    for name,groups,queries in corpus():
        path = TARGET/(name+".json")
        check(sha(path.read_bytes())==meta["pairs"][name], "receipt")
        batch = read(path)
        check(batch["q"]==sha(encode(queries)) and batch["groups"]==groups
              and batch["stamp"]==meta["stamp"] and batch["checksum"]==sha(encode(batch["rows"])), "paired")
        r = batch["rows"]
        for item in r["E"]:
            stats(summary["E"],item)
        for i,(g,offset,size) in enumerate(groups):
            before = old[name]["C"]["rows"][i]
            first = r["C"][offset]
            direct = r["D"][offset]
            merged = [m for row in r["D"][offset:offset+size] for m in row]
            for tag in "CD":
                pages = r[tag][offset:offset+size]
                slate = {}
                for row in zip_longest(*pages):
                    for match in row:
                        if match and match[2]!="work":
                            slate.setdefault(match[0],match)
                stats(summary["top10_"+tag],list(slate.values())[:10])
            stats(summary["F_C"],[m for row in r["C"][offset:offset+size] for m in row])
            stats(summary["C"],first)
            stats(summary["D"],direct)
            n,caps = stats(summary["segments"],merged)
            summary["delta"].update(dict(lost=bool(before[0]) and not first,
                new=not before[0] and bool(first),changed=first!=direct,extra=not direct and bool(merged)))
            if (name,g) in audit:
                ref = audit[name,g]
                cases.append(dict(name=name,g=g,old=ref,top=next((m[0] for m in first),""),
                                  retained=any(m[0]==ref for m in first),later=any(m[0]==ref for m in merged)))
            records.append(dict(name=name,g=g,old=before[0],C=len(first),D=len(direct),segments=size,
                                F=n,linked=caps,top=next((m[0] for m in direct),""),
                                basis=next((m[2] for m in direct),"")))
    check(len(records)==1984 and len(cases)==15 and len(meta["pairs"])==100 and summary["E"]["n"]==24590,
          "sample")
    # Keep files next to their own run, not in the earlier fixed batch.
    result = dict(summary=summary,cases=cases,previous=controls(previous),current=controls(now),
                  manifest=sha((TARGET/"manifest.json").read_bytes()))
    print("report",freeze(TARGET/"report.json",result),freeze(TARGET/"groups.json",records))


if __name__=="__main__":
    main()
