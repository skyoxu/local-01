"""ADR-0053. Replay the frozen A/B/C catalog inputs without executing archived model jobs."""
from io import BytesIO
from zipfile import ZipFile
import json

from workbench import kb_reader_io as io
from .prepare import digest, require, ROOT


# v2.5 and v2.6 share a view. Only the exact v2.6 archive supplies counterexamples.
PINS = {
    "v2.4": ("a60192eea17fbb7600f224638762aca3828d55155520a7c85fc645b8f94ca630",
             "519eded7d858defef31884ad7ffe50e91ccb58444721fbe9c93ec7b133897cd3"),
    "v2.5": ("cf933031bd007cd5781fe13956ef517c607b326e7071074baf8aad44e893eadf",
             "942a95b0d4ad5c72cbaf48c28ecab480a0fcd1e24c544c40cb5eff0fff9293fe"),
    "v2.6": ("53cb1bbee33fa6bd8ec9ea78e1c5efe398a08cb63805d96434b3db5f9ab598c1",
             "3f0a531b73f8edaacb0bb3681ff26abf7fece93868671834a6ce0ec0024fe5fb"),
}
FILTER = "18b50135c53f24fc7a6229247e6c595d782838a9222ff04fe28dca37a1efce0e"


def catalog(version, root):
    require(version in PINS, "unsupported_version")
    receipt_sha, zip_sha = PINS[version]
    root = io.root(root)
    base = f"kb/releases/{version}/evaluation/"
    receipt = io.load(root, base + "receipt.json", 32768, "wrong_receipt")
    require(digest(receipt) == receipt_sha, "wrong_receipt")
    pin = json.loads(receipt)
    require(pin["mode"] == "evaluation" and pin["filter_sha256"] == FILTER, "wrong_scope")
    data = io.load(root, base + "bundle.zip", 24*1024*1024, "wrong_package")
    require(digest(data) == zip_sha == pin["zip_sha256"], "wrong_package")

    def checked(name, field):
        raw = archive.read(name)
        require(digest(raw) == pin[field], "wrong_member")
        obj = json.loads(raw)
        require(all(obj[k] == pin[k] for k in ("snapshot_id", "mode", "filter_sha256", "catalog_version")),
                "wrong_scope")
        return obj

    with ZipFile(BytesIO(data)) as archive:
        view = checked("view.json", "view_sha256")
        require(set(view["sources"]) == {"gdi", "ogm", "genres", "glb"} and
                all(doc["source"] in view["sources"] for doc in view["documents"].values()), "wrong_sources")
        nodes = {k: v for k, v in view["nodes"].items() if v["level"] == "L2" and "map" not in v}
        require(len(nodes) == (545 if version == "v2.4" else 564), "wrong_count")
        examples = {}
        if version == "v2.6":
            contrasts = checked("counterexamples.json", "counterexamples_sha256")
            for key, row in contrasts["counterexamples"].items():
                require(row["definition_sha256"] == nodes[key]["sha256"] and
                        row["parents"] == nodes[key]["parents"], "wrong_definition")
                examples[key] = [dict(kind=q["kind"], **{k: q[k]["zh"] for k in
                                 ("description", "similarity", "distinction")}) for q in row["examples"]]
            require(len(examples) == 31 and sum(map(len, examples.values())) == 37, "wrong_examples")
        else:
            require("counterexamples.json" not in archive.namelist(), "unexpected_examples")
    return nodes, examples, pin["view_sha256"]


def replay(root):
    results = {}
    previous = None
    for version in PINS:
        nodes, examples, view = catalog(version, root)
        if version == "v2.5":
            previous = nodes, view
        if version == "v2.6":
            require(previous == (nodes, view), "mismatched_definitions")
        results[version] = dict(definitions=len(nodes), counterexamples=sum(map(len, examples.values())),
                                view_sha256=view)
    return results


if __name__ == "__main__":
    print(json.dumps(replay(ROOT.parent / "local04"), sort_keys=True))
