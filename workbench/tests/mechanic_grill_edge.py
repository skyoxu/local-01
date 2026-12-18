"""ADR-0046. Real editor and interview services in a paired, isolated Edge profile."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch

from workbench import artifact_catalog, delivery_preflight, delivery_selection
from workbench.tests import test_delivery_repair as fixture
from workbench.tests.inspection_edit_edge import conflicting_extraction
from workbench.tests.studio_workflow_edge import ROOT, Workspace, service, harness
from workbench.tests.test_mechanic_grill import adapter


def run():
    with TemporaryDirectory(dir=ROOT/"logs", prefix="mechanic-grill-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        counts, prompts = Counter(), []
        with service(Workspace(root, uuid4().hex, root/"private/service.json"), Counter()) as server:
            with patch.object(fixture, "extraction", conflicting_extraction):
                post, _ = fixture.prepare(server, counts, fixture.PATCH.copy())
            post(delivery_selection.CHANGE, action="directory", generation=1, operation_id="directory")
            before = post(artifact_catalog.LIST_ROUTE)["artifacts"]
            models = server.execution.adapters
            models["opencode"] = adapter(models["opencode"], prompts)
            proof = harness(server, "mechanic", root/"profile", lambda *_: None, script=Path(__file__).with_suffix(".cjs"))
            assert post(artifact_catalog.LIST_ROUTE)["artifacts"] == before
            assert not counts[delivery_preflight.ROLE] and len(prompts) == 4
            assert "先支付盐币" in prompts[0] and "Collect a clue" not in prompts[0]
            assert "盐币足够时才允许翻牌" in prompts[1] and "盐币足够时才允许翻牌" in prompts[2]
            assert "返回码头" in prompts[3]
            print(proof)


if __name__ == "__main__":
    run()
