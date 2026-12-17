"""ADR-0046. Synthetic task outputs, real paired browser and delivery service."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch
from workbench.tests import test_delivery_repair as fixture
from workbench.tests.test_playable_model import model, step
from workbench.tests.studio_workflow_edge import ROOT, Workspace, service, harness
from workbench.tests.test_delivery_repair import PATCH, prepare
from workbench import delivery_repair, delivery_preflight, delivery_selection


def conflicting_extraction(source_id, **options):
    from workbench.tests.test_handoff_combination import extraction
    raw = extraction(source_id, **options)
    first = dict(step("begin", "flip", "begin"), facts=["pay"])
    second = dict(step("begin", "flip", "done"), facts=["collect"])
    graph = raw["playability"] = model(first, second)
    graph["initial_fact"] = "pay"
    graph["targets"][0]["fact"] = graph["exits"][0]["fact"] = "collect"
    return raw


def run():
    with TemporaryDirectory(dir=ROOT/"logs", prefix="repair-edge-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        counts = Counter()
        with service(Workspace(root, uuid4().hex, root/"private/service.json"),Counter()) as server:
            with patch.object(fixture, "extraction", conflicting_extraction):
                response = dict(PATCH, trial=[])
                post, initial = prepare(server,counts,response)
            post(delivery_selection.CHANGE, action="directory", generation=1, operation_id="directory")
            proof = harness(server,"repair",root/"profile",lambda *_: None,script=Path(__file__).with_suffix(".cjs"))
            assert counts[delivery_repair.ROLE]==11 and not counts[delivery_preflight.ROLE]
            assert len(response["trial"]) == 2
            assert response["trial"][1]["errors"][0]["code"] == "unresolved_led_input_or_operation"
            from workbench import artifact_catalog
            records = post(artifact_catalog.LIST_ROUTE)["artifacts"]
            assert any(i["version_id"]==initial["version_id"] for i in records)
            draft, = [i for i in records if i.get("parent") and i["parent"]["version_id"]==initial["version_id"]]
            assert "示例修订" in post(artifact_catalog.READ_ROUTE, version_id=draft["version_id"])["artifact"]["markdown"]
            child, = [i for i in records if i.get("parent") and i["parent"]["version_id"] == draft["version_id"]]
            assert "Second revision from G2." in post(
                artifact_catalog.READ_ROUTE, version_id=child["version_id"])["artifact"]["markdown"]
            print(proof)


if __name__ == "__main__":
    run()
