"""ADR-0053. Load the pinned evaluation-only CLI code before reading a single GDD."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.kb_replay.worker import seal, emit, receive
from scripts.kb_cd22.gate import check, encode, sha, items


def run():
    root = Path.cwd()
    sys.path.insert(0,str(root))
    if sys.argv[2]=="24":
        from reader24 import ScopedReader, parse
    else:
        from reader23 import ScopedReader, parse
    from time import perf_counter_ns
    import ranking  # Lazy import must occur before sealing.
    raw = (root/"view.json").read_bytes()
    check(sha(raw)==sys.argv[1], "view")
    view = parse(raw)
    check(view["mode"]=="evaluation" and view["catalog_version"]==("2026.12.5" if sys.argv[2]=="24" else "2026.12.4"), "scope")
    reader = ScopedReader(view,root)
    header = dict(schema="local-capability.request.v2",mode="evaluation",snapshot_id=view["snapshot_id"],
                  filter_sha256=view["filter_sha256"])
    # Preload local modules and both indexes before timing the paired warm queries.
    test = reader.run(dict(header,items=items(["zzwarmup0"],"D")))
    check(test["status"]=="batch","warmup")
    denied = seal()
    payload = receive()
    results = {}
    for arm, texts in payload.items():
        queries = items(texts,"C" if arm in ("C","E") else "D")
        found = []
        started = perf_counter_ns()
        for i in range(0,len(queries),32):
            req = queries[i:i+32]
            raw = reader.run(dict(header,items=req))
            check(raw["status"]=="batch" and len(raw["items"])==len(req), "batch")
            for q,r in zip(req,raw["items"]):
                check(r["id"]==q["id"] and r["text"]==q["text"] and r["profile"]==q["profile"]
                      and r["status"] in ("hit","multiple","zero_hit"), "response")
                if arm=="control":
                    found.append(r)
                    continue
                row = []
                for hit in r["matches"]:
                    proof = hit["comparison"]
                    n = hit["node"]
                    check(n["level"]=="L2" and n["provenance"],"unanchored")
                    row.append([n["ref"],hit["matched"],proof["basis"],proof["relation"],
                                [ref for ref in n["linked"] if reader.nodes[ref]["level"]=="L1"],
                                proof,n["provenance"][0]["source"]])
                found.append(row)
        results[arm] = sha(encode(found)) if arm=="control" else dict(rows=found,ns=perf_counter_ns()-started)
    check(not denied,"unsealed")
    emit("results",results)


if __name__=="__main__":
    run()
