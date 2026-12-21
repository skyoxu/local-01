"""ADR-0053. Author-only Local 04 capability lookup over saved groups."""

from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from . import kb_group, kb_reader_io as io
from .kb_reader_io import require


PACK = "logs/kb/capability-v2.3/author/"
RECEIPT = "30b0f3d9db827094c70bf01dfbdced185ac6950404a1ed3e47f4931d89458a7f"
SNAPSHOT = "kbc-1daa99deb56e182cec1e3c45"
VERSION = "2026.12.4"
ENTRY = "reader23.py"


def _prepare(root, temp, *, pack=PACK, receipt_hash=RECEIPT, snapshot=SNAPSHOT, version=VERSION, readers=(ENTRY,)):
    receipt = io.load(root, pack+"receipt.json", 32768, "isolation_failed")
    require(sha256(receipt).hexdigest()==receipt_hash, "isolation_failed")
    pin = io.parse(receipt)
    require(pin["mode"]=="author" and pin["snapshot_id"]==snapshot and pin["catalog_version"]==version,
            "isolation_failed")
    data = io.load(root, pack+"bundle.zip", 24*1024*1024, "snapshot_corrupt")
    require(sha256(data).hexdigest()==pin["zip_sha256"], "snapshot_corrupt")
    with ZipFile(BytesIO(data)) as z:
        for name in ("reader.py","ranking.py","senses.py", *readers, "view.json"):
            raw = z.read(name)
            if name != "view.json":
                require(sha256(raw).hexdigest()==pin["retrieval"][name], "reader_corrupt")
            (temp/name).write_bytes(raw)
    require(sha256(raw).hexdigest()==pin["view_sha256"], "snapshot_corrupt")
    view = json.loads(raw)
    require(all(view[k]==pin[k] for k in ("mode","snapshot_id","catalog_version","filter_sha256")),
            "isolation_failed")
    return pin, view


def _project(view, links, match):
    node = match["node"]
    ref = node["ref"]
    original = view["nodes"][ref]
    require(original["level"]=="L2" and all(node[k]==v for k,v in original.items()))
    sources = [dict(view["documents"][key]) for key in original["parents"]]
    for source in sources:
        source["license"] = view["sources"][source["source"]]["license"]
    require(node["provenance"]==sources and node["linked"]==links[ref] and sources)
    abilities = []
    for key in links[ref]:
        target = view["nodes"][key]
        if target["level"]=="L1":
            names = target.get("translations") or [target["title"]]
            abilities.append(dict(ref=key,title=names[0],summary=target["summary"]))
    relation = match["comparison"]["relation"]
    require(relation in ("related","equivalent","different_effect","insufficient"))
    require(isinstance(match["matched"],str))
    proof = match["comparison"]
    basis = proof.get("basis")
    if basis == "scope":
        key = proof["evidence"]
        require(key in links[ref] and view["nodes"][key]["level"]=="L3")
        require(all(proof[field]==view["nodes"][key][field] for field in ("pointer","quote")))
    require(basis in ("title","alias","translation","capability","identifier","behavior","term",
                      "statement","reviewed","work","scope","context"))
    return dict(ref=ref, matched=match["matched"], relation=relation, basis=basis,
                entry=dict(title=original["title"],summary=original["summary"],abilities=abilities,
                           sources=sources,sha256=original["sha256"]))


def _validate(view, queries, result, code):
    require(all(result[k]==view[k] for k in ("snapshot_id","catalog_version","mode","filter_sha256")),
            "isolation_failed")
    require(code==0 and result["schema"]=="local-capability.result.v2" and result["status"]=="batch")
    require(len(result["items"])==len(queries))
    links = defaultdict(list)
    for e in view["edges"]:
        if e["kind"] in ("detail","supports","preset"):
            links[e["from"]].append(e["to"])
    rows = []
    for q,row in zip(queries,result["items"]):
        require(all(row[k]==q[k] for k in ("id","text","profile","level","limit")) and row["source"]=="all")
        total = row["total"]
        require(type(total) is int and total>=0 and len(row["matches"])==min(total,q["limit"]))
        require(row["status"]==("multiple" if total>1 else "hit" if total else "zero_hit"))
        matches = [_project(view,links,m) for m in row["matches"]]
        require(len({m["ref"] for m in matches})==len(matches))
        rows.append(dict(id=q["id"], text=q["text"], total=total, matches=matches))
    return rows


def _lookup(segments):
    root = io.root()
    require(0<len(segments)<=32, "group_limit")
    queries = [dict(command="query",id=str(i),text=s["text"],level="L2",profile="D",limit=10)
               for i,s in enumerate(segments)]
    with TemporaryDirectory() as directory:
        pin, view = _prepare(root, Path(directory))
        body = dict(schema="local-capability.request.v2",mode="author",snapshot_id=SNAPSHOT,
                    filter_sha256=pin["filter_sha256"],items=queries)
        result, code = io.call(directory,[ENTRY,"--mode","author","--view-sha256",pin["view_sha256"]],
                               body,timeout=22)
        rows = _validate(view,queries,result,code)
    return dict(kb_group.combine(segments, rows), snapshot_id=SNAPSHOT, catalog_version=VERSION)


def lookup(segments):
    return io.safe(lambda: _lookup(segments))
