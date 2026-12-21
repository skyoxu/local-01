# Keep the v2.2 candidate slate fixed, then compare associated L1 sets only.
from collections import defaultdict, Counter
import json
from zipfile import ZipFile

from .assess import samples
from .risks import is_game
from . import controls22, gate
from .gate import check, freeze, sha, encode


# ADR-0053. Only the query fields cross into the isolated reader.
def capability_pairs(root):
    pairs = controls22.pairs(gate.SRC)
    labels = controls22.pinned(gate.SRC/"v21/expected-l1.json",
                               "6faac8e57851d784c281ea02ab09373ca8560760aaf45ee558d89213c18f3056")
    queries, expected = [], []
    for pair, label in zip(pairs, labels, strict=True):
        for text in pair:
            queries.append(dict(command="query", id=str(len(queries)), text=text, profile="D", level="L1", limit=10))
            expected.append(label)
    check(len(queries) == 20 and sha(encode(queries)) ==
          "ac8cab03841ac967e85ecd11621918ace11677b19b44eeaed1ba928916694ff8", "L1 inputs")
    # The original link-only.json pins the entire result list, not just its top hits.
    rows = gate.checked_batch(root, queries,
                              "34fd7c64acf1fc36839de62b4d5437b6f9b59a7b4c2da7bbdb4eb2fef418823c", "L1 controls")
    first = 0
    for query, label, row in zip(queries, expected, rows, strict=True):
        refs = [match["node"]["ref"] for match in row["matches"]]
        check(row["id"] == query["id"] and row["text"] == query["text"] and label in refs, "L1 label")
        first += label == refs[0]
    return first, sha(encode(rows))


def compare():
    old = gate.RELEASES/'v2.1/evaluation'
    receipt = controls22.pinned(old/"receipt.json",
                                "a8fd0e5a0ad19aabf387fdc7de02499c2a1b21e18c26072b78f3bdc62cde8d04")
    check(receipt in gate.read(gate.SRC/'v21/receipts.json') and receipt['mode']=='evaluation'
          and receipt['zip_sha256']==sha((old/'bundle.zip').read_bytes())
          =='518c07f1f529ccc8e47cab37812681f52ebca26589727a2c551eaea972df7005', 'v2.1')
    with ZipFile(old/'bundle.zip') as z:
        raw = z.read('view.json')
    check(sha(raw)==receipt['view_sha256'], 'view')
    v = json.loads(raw)
    check(v['mode']=='evaluation' and 'a2z' not in v['sources'], 'mode')
    links = defaultdict(set)
    for edge in v['edges']:
        if edge['kind']=='supports':
            links[edge['from']].add(edge['to'])
    counts = defaultdict(Counter)
    for s,r in samples():
        if not r:
            continue
        for arm in 'CE':
            for row in r[arm]['rows']:
                check(all(m[0] in v['nodes'] for m in row[2]), 'unpaired L2')
                for tag,items in [('all',row[2]),('without_game',[m for m in row[2] if not is_game(m)])]:
                    old_ids = set().union(*(links[m[0]] for m in items))
                    new_ids = set().union(*(m[3] for m in items))
                    counts[arm+'_'+tag].update(dict(old=bool(old_ids),new=bool(new_ids),
                        gained=not old_ids and bool(new_ids),lost=bool(old_ids) and not new_ids))
    with gate.offline() as root:
        first, controls = capability_pairs(root)
    return dict(counts=counts, first=first, controls=controls,
                frozen=sha((gate.OUT/'frozen.json').read_bytes()), old=receipt['zip_sha256'])


def main():
    result = compare()
    print('link-only', freeze(gate.OUT/'link-only.json', result))


if __name__ == '__main__':
    main()
