"""ADR-0031/35. Paired Edge with long main replies and independent child discussions."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench.tests.studio_workflow_edge import ROOT, Workspace, create, service, harness, project_chat, until


def run():
    counts = Counter()
    with TemporaryDirectory(dir=ROOT/"logs", prefix="scroll-edge-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        with service(Workspace(root, uuid4().hex, root/"private/service.json"), counts) as server:
            scope = create(server, "Harbor")
            adapter = server.execution.adapters["opencode"]

            def respond(work, directory):
                result = adapter(work, directory)
                if not work.workflow and not work.design_flow:
                    result["text"] = ("A long conversation for scrolling.\n" * 96) + "End " + work.prompt
                return result

            def post(op, title, thread=None, **kwargs):
                turn = server.instance.request("POST", project_chat.SEND_ROUTE, dict(
                    scope, operation_id=op, text=title, thread_id=thread, base_revision=0, **kwargs))["turn"]
                until(lambda: not server.execution.running)
                return turn

            server.execution.adapters = {"opencode":respond}
            anchor = post("anchor", "Anchor", main=True)["thread_id"]
            post("neighbor", "Neighbor")
            previous = "anchor"
            for name, kind in [("Design", "design"), ("Scope", "research")]:
                turn = post(name, name, anchor, previous_operation=previous, main=True, kind=kind)
                post("aside-"+name, "Discussion "+name, anchor, child_task_id=turn["task"]["task_id"])
                previous = name
            post("latest", "Latest", anchor, previous_operation=previous, main=True)
            other = create(server, "Clock")
            server.instance.request("POST", project_chat.SEND_ROUTE, dict(
                other, operation_id="foreign", text="Another project", thread_id=None, base_revision=0, main=True))
            until(lambda: not server.execution.running)
            before = counts["dispatches"]
            proof = harness(server, "scroll", root/"profile", lambda *_:None, script=Path(__file__).with_suffix(".cjs"))
            assert before == counts["dispatches"]
            print(proof)


if __name__ == "__main__":
    run()
