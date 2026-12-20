"""ADR-0053. Keep the old ordering as a diagnostic. Reconstruct true source spans for both readers."""
import json
import re
from .compare23 import TARGET, corpus
from .boundary23 import make
from .gate import check, read, sha, encode
from .assess import samples
from .replay import DesignInput, MechanicSource, prepare, fragments

HEADER = re.compile(r"^\s*(?:#|\||[-=]{3}|\x60\x60\x60)")


def segments(g, raw, pointer, lines):
    # Deduplicate repeated pointers, keep disjoint excerpts separate; never join across a gap.
    by_span = {}
    for i,_,_ in g["details"]:
        for q in raw["facts"][i-1]["source_refs"]:
            p = pointer.resolve(q)
            key = (p["line"],p["start"],p["end"])
            text = p["excerpt"].strip()
            check(text and text in lines[p["line"]-1] and "\n" not in text and len(text)<=1024,"quote")
            by_span.setdefault(key,[text,set()])[1].add(i)
    pieces = []
    prev = None
    # Reserve two separators even for adjacent lines, so the ablation has the same segments.
    for (line,start,end),(text,ids) in sorted(by_span.items()):
        same = prev and line==prev[0]+1 and ids & prev[1] and not (
            HEADER.search(lines[line-1]) or HEADER.search(lines[line-2]))
        if not pieces or len(pieces[-1]["apart"])+len(text)+2>1024:
            pieces.append(dict(text=text,apart=text,mapping=[line]))
        else:
            item = pieces[-1]
            item["text"] += ("\n" if same else "\n\n")+text
            item["apart"] += "\n\n"+text
            item["mapping"].extend([line] if same else [None,line])
        prev = line,ids
    return pieces


def inputs():
    check(sha((TARGET/"manifest.json").read_bytes())=="f13c047abc9d9f155620940a1e5c70e5839c1a55184e7c26f93d581031b1e771"
          and sha((TARGET/"boundary.json").read_bytes())=="951e4bba0f499b70af87b49aed1c6f5d1ff450b830e502723dfb9a4f1f6c2a11",
          "prior lock")
    boundary = read(TARGET/"boundary.json")["games"]
    old = {n:(groups,fields) for n,groups,fields in corpus()}
    historical = {n:queries for n,_,queries,_ in make()}
    data_by_name = {prepare.key(meta):data for meta,data in prepare.inputs(False)}
    for sample,_ in samples():
        name = sample["name"]
        groups,fields = old[name]
        clean, offsets = [],[]
        fields["H"] = historical.get(name,[])
        if groups:
            check(sha(encode(fields["H"]))==boundary[name]["q"], "previous text")
            data = data_by_name[name]
            doc = DesignInput(name,data["gdd"].encode(),"utf-8",data["gdd"])
            check(sample["source"]==doc.sha256 and sample["answer"]==sha(data["answer"].encode()),"identity")
            model = MechanicSource(doc.sha256,2,doc)
            lines = list(model.lines())
            pointer = fragments.Citations(model,lines,range(1,len(lines)+1))
            raw = json.loads(data["answer"])["mechanisms"]
            physical = re.split(r"\r\n?|\n",data["gdd"])
            for g in sample["groups"]:
                pieces = segments(g,raw[g["g"]-1],pointer,physical)
                offsets.append([g["g"],len(clean),len(pieces)])
                clean.extend(pieces)
        fields["S"] = [x["text"] for x in clean]
        fields["N"] = [x["apart"] for x in clean]
        yield name,dict(status=sample["status"],groups=groups,offsets=offsets,
                        lines=[x["mapping"] for x in clean],digest=sha(encode(fields))),fields
