"""ADR-0053. Freeze independent control results on the earlier isolated release."""
from .gate import native, offline, HEADER, items, OUT, freeze, check
from .controls23 import CHECKS, EXTRA


if __name__=="__main__":
    texts = [t for row in CHECKS for t in row[2:]]+EXTRA
    with offline() as folder:
        out = native(folder,dict(HEADER,items=items(texts,"D")))["items"]
        check(len(out)==32 and [x["text"] for x in out]==texts, "controls")
        print("prior",freeze(OUT/"contrast-controls.json",out))
