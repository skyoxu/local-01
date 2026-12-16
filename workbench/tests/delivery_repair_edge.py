"""ADR-0037. Synthetic task outputs, real paired browser and delivery service."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from workbench.tests.studio_workflow_edge import ROOT, Workspace, service, harness
from workbench.tests.test_delivery_repair import PATCH, prepare
from workbench import delivery_repair, delivery_preflight


def run():
    with TemporaryDirectory(dir=ROOT/"logs", prefix="repair-edge-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        counts = Counter()
        with service(Workspace(root, uuid4().hex, root/"private/service.json"),Counter()) as server:
            prepare(server,counts,PATCH)
            proof = harness(server,"repair",root/"profile",lambda *_: None,script=Path(__file__).with_suffix(".cjs"))
            assert counts[delivery_repair.ROLE]==counts[delivery_preflight.ROLE]==1
            print(proof)


if __name__ == "__main__":
    run()
