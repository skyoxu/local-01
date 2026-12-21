"""ADR-0053. Score only complete, pinned outputs. Units are groups unless explicitly E."""
from collections import defaultdict, Counter
from itertools import zip_longest
import csv
import json
from io import StringIO
from statistics import median

from .compare24 import DEST, PIN, ZIP, HERE
from .compare23 import TARGET
from .score23 import controls
from .gate import check, encode, read, freeze, sha, OUT


def save(name, rows):
    buf = StringIO(newline="")
    out = csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator="\r\n")
    out.writeheader()
    for row in rows:
        out.writerow({k:"'"+s if isinstance(s,str) and s.lstrip().startswith(("=","@","-","+")) else s
                      for k,s in row.items()})
    raw = buf.getvalue().encode("utf-8-sig")
    p = DEST/(name+".csv")
    if not p.exists():
        with p.open("xb") as f:
            f.write(raw)
    check(p.read_bytes()==raw,"CSV mismatch")
    return sha(raw)


def merge(pages):
    ordered = {}
    for rank in zip_longest(*pages):
        for m in rank:
            if m and m[2]!="work":
                ordered.setdefault(m[0],[]).append(m)
    return dict(list(ordered.items())[:10])


def strength(slate):
    labels = {m[5].get("strength","unknown") for occurrences in slate.values() for m in occurrences}
    if not labels:
        return "none"
    return next(t for t in ("reviewed","strong","unknown","reference") if t in labels)


def update(c, before, now):
    grade = strength(now)
    old = next(iter(before),"")
    top = next(iter(now),"")
    matched = [m for matches in now.values() for m in matches]
    c.update(dict(n=1,previous=bool(before),current=bool(now),gain=not before and bool(now),
                  lost=bool(before) and not now,both=bool(before and now),retained_first=bool(old and old==top),
                  lost_first=bool(old and old not in now),lost_ref=len(before.keys()-now.keys()),
                  gained_ref=len(now.keys()-before.keys()),added_only=not before and bool(now) and grade=="reference",
                  added_strong=not before and bool(now) and grade=="strong",multiple=len(now)>1,
                  prior_linked=any(m[4] for values in before.values() for m in values),
                  linked=any(m[4] for m in matched),effect=any(m[3] in ("equivalent","different_effect") for m in matched),
                  joined=any(len(m[5].get("lines",[]))>1 for m in matched)))
    c[grade]+=1
    return grade


def score():
    raw = (DEST/"manifest.json").read_bytes()
    manifest = json.loads(raw)
    stamp = sha(encode([PIN,ZIP]+[sha((HERE/(n+"24.py")).read_bytes()) for n in ("queries","compare","worker")]))
    # Only the exact sealed pre-migration manifest may use its original producer stamp.
    if sha(raw) == "421a285ef1f9d827ee79678a2c0436386c498e0323d23252902839dea7097776":
        stamp = "aa475daa095d6e2f9e38f86ee6d9d0a1c897106441b186713022b15d59f95e4d"
    check(manifest["stamp"]==stamp and manifest["pins"]==[PIN,ZIP],"manifest")
    prev = read(TARGET/"manifest.json")
    check(sha((TARGET/"manifest.json").read_bytes())=="f13c047abc9d9f155620940a1e5c70e5839c1a55184e7c26f93d581031b1e771"
          and sha((TARGET/"boundary.json").read_bytes())=="951e4bba0f499b70af87b49aed1c6f5d1ff450b830e502723dfb9a4f1f6c2a11",
          "history")
    old_lines = read(TARGET/"boundary.json")["games"]
    check(prev["pairs"].keys()==manifest["pairs"].keys() and len(manifest["pairs"])==100,"unpaired")
    baseline = {(n,g):ref for _,n,g,ref in read(OUT/"assessment.json")["audit"]}
    stats = defaultdict(Counter)
    source, basis, gained_terms, state = Counter(),Counter(),Counter(),Counter()
    comparison = []
    games, groups, timing, audit = [], [], defaultdict(list), []
    control = {}
    for k,digest in manifest["controls"].items():
        path = DEST/("controls"+k+".json")
        check(sha(path.read_bytes())==digest,"control")
        control[k] = controls(read(path))
    for name,digest in manifest["pairs"].items():
        p, q = DEST/(name+".json"), TARGET/(name+".json")
        check(sha(p.read_bytes())==digest and sha(q.read_bytes())==prev["pairs"][name],"pair")
        rec = read(p)
        meta, res = rec["meta"],rec["results"]
        check(rec["stamp"]==stamp and rec["checksum"]==sha(encode(res)),"run")
        state[meta["status"]] += 1
        a = Counter()
        if res:
            state["queried"] += 1
            old = read(q)["rows"]
            old["H"] = old_lines[name]["rows"]
            old["S"] = res["23"]["S"]["rows"]
            new = {k:v["rows"] for k,v in res["24"].items()}
            for k in ("23","24"):
                timing[k].append(res[k]["S"]["ns"]/1e6)
            for oldrow, newrow in zip(old["E"],new["E"],strict=True):
                update(stats["E"],merge([oldrow]),merge([newrow]))
            for seg,rows in zip(meta["lines"],new["S"],strict=True):
                for m in rows:
                    evidence = m[5].get("lines",[])
                    if evidence:
                        check(all(0<i<=len(seg) and seg[i-1] for i in evidence),"unmapped")
                    if len(evidence)>1:
                        u,v = evidence
                        check(v==u+1 and seg[v-1]==seg[u-1]+1,"bad join")
            for (g,i,n),(g2,j,m) in zip(meta["groups"],meta["offsets"],strict=True):
                check(g==g2,"group")
                for k in "CDH":
                    update(stats[k],merge([old[k][i]]),merge([new[k][i]]))
                    update(stats[k+"_all"],merge(old[k][i:i+n]),merge(new[k][i:i+n]))
                before,after = merge(old["S"][j:j+m]), merge(new["S"][j:j+m])
                apart = merge(new["N"][j:j+m])
                grade = update(stats["source"],before,after)
                update(stats["adjacency"],apart,after)
                update(a,before,after)
                historical = merge(old["H"][i:i+n])
                update(stats["net"],historical,after)
                top = next(iter(after),"")
                if top:
                    first = after[top][0]
                    basis[first[2]] += 1
                    source[first[6]] += 1
                    if not before:
                        gained_terms[top] += 1
                change = ("kept" if before else "gained") if after else ("lost" if before else "empty")
                groups.append(dict(name=name,g=g,status=change,v23_display=len(historical),v23_aligned=len(before),
                                   v24=len(after),strongest=grade,previous=next(iter(before),""),first=top,
                                   first_strength=after[top][0][5].get("strength","unknown") if top else "",
                                   v24_refs=" | ".join(after),displaced=" | ".join(sorted(before.keys()-after.keys())),
                                   without_link=len(apart),n=m))
                h24 = merge(new["H"][i:i+n])
                old_top, new_top = next(iter(historical),""),next(iter(h24),"")
                diff = lambda x,y:"保留" if x and y else "新增" if y else "减少" if x else "均无"
                comparison.append(dict(样本=name,组序号=g,旧输入变化=diff(historical,h24),
                    旧输入上版首项=old_top,旧输入新版首项=new_top,
                    旧输入新增候选=" | ".join(t for t in h24 if t not in historical),
                    旧输入丢失候选=" | ".join(t for t in historical if t not in h24),
                    原文对齐变化=diff(before,after),对齐上版首项=next(iter(before),""),
                    对齐新版首项=top,对齐新增候选=" | ".join(t for t in after if t not in before),
                    对齐丢失候选=" | ".join(t for t in before if t not in after),
                    对齐新版最强依据=grade,对齐段数=m))
                if (name,g) in baseline:
                    target = baseline[name,g]
                    audit.append([name,g,target,target in after,top])
        games.append(dict(name=name,status=meta["status"],groups=a["n"],before=a["previous"],after=a["current"],
                          gained=a["gain"],lost=a["lost"],strong=a["strong"],reference=a["reference"]))
    check(len(groups)==1984 and len(audit)==15 and stats["E"]["n"]==24590 and stats["H_all"]["previous"]==135,
          "population")
    picks = {}
    for tier in ("strong","reference"):
        pool = [(sha((g["name"]+"#"+str(g["g"])).encode()),g["name"],g["g"],g["first"])
                for g in groups if g["status"]=="gained" and g["first_strength"]==tier]
        picks[tier] = sorted(pool)[:10]
    totals = dict(stats=stats,cohort=state,origin=source,basis=basis,controls=control,audit=audit,
                  timing={k:dict(ms=sum(t),median=median(t),p95=sorted(t)[int(len(t)*.95)]) for k,t in timing.items()},
                  terms=gained_terms.most_common(15),picks=picks,
                  games=save("by-game",games),groups=save("by-group",groups),
                  manifest=sha((DEST/"manifest.json").read_bytes()))
    print("comparison",save("comparison",comparison))
    print("summary",freeze(DEST/"summary.json",totals))


if __name__=="__main__":
    score()
