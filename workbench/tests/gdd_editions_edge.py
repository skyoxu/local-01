"""Paired Edge with two conversations and synthetic documents. No provider calls."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import artifact_catalog as catalog, artifact_revisions, project_chat
from workbench.tests.artifact_lineage_edge import adapter_for
from workbench.tests.studio_workflow_edge import ROOT, Workspace, service, harness, until
from workbench.tests.test_delivery_repair import PATCH, prepare


def run():
    with TemporaryDirectory(dir=ROOT/"logs", prefix="gdd-editions-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        with service(Workspace(root, uuid4().hex, root/"private/service.json"), Counter()) as server:
            post, source = prepare(server, Counter(), PATCH)
            original = post(catalog.READ_ROUTE, version_id=source["version_id"])["artifact"]
            adapters = server.execution.adapters
            server.execution.adapters = {"opencode": adapter_for([])}
            threads = []
            for marker in ("A", "B"):
                result = post(project_chat.SEND_ROUTE, base_revision=0, thread_id=None,
                              operation_id="edition-seed-"+marker, text="Tide "+marker)
                threads.append(result["turn"]["thread_id"])
                until(lambda: not server.execution.running)
            server.execution.adapters = adapters
            draft = post(artifact_revisions.ROUTE, **artifact_revisions._ref(source), thread_id=threads[0],
                         operation_id="working", markdown=original["markdown"]+"\nWorking A")["artifact"]
            until(lambda: not server.execution.running)
            result = harness(server, "editions", root/"profile", lambda *_: None,
                             script=Path(__file__).with_suffix(".cjs"), threads=threads, draft=draft)
            entries = [i for i in post(catalog.LIST_ROUTE)["artifacts"] if i["native_name"] == "gdd.md"]
            assert len(entries) == 4 and len({i["edition_id"] for i in entries}) == 2
            for thread, suffix in zip(threads, ["Working A", "Updated B"]):
                item, = [i for i in entries if i["edition_head"] == i["version_id"] and i["thread_id"] == thread]
                assert post(catalog.READ_ROUTE, version_id=item["version_id"])["artifact"]["markdown"].endswith(suffix)
            print(result)


if __name__ == "__main__":
    run()
