"""ADR-0031/35. Real Edge and SQLite with a controlled reply delayed across navigation."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from uuid import uuid4

from workbench.tests.studio_workflow_edge import ROOT, Workspace, create, service, harness, project_chat, until


def run():
    with TemporaryDirectory(dir=ROOT/"logs", prefix="thread-activity-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        with service(Workspace(root, uuid4().hex, root/"private/service.json"), Counter()) as server:
            scope = create(server, "Harbor")
            for name in ("Anchor", "Neighbor"):
                server.instance.request("POST", project_chat.SEND_ROUTE, dict(
                    scope, thread_id=None, operation_id=name, text=name, base_revision=0, main=name=="Anchor"))
                until(lambda: not server.execution.running)
            create(server, "Clock")
            gate = Event()
            calls = []

            def delayed(work, directory):
                calls.append(work.task["operation_id"])
                work.transition("session_ready", session_id=work.task["session_id"] or "ses_"+work.task["task_id"])
                work.before_send(running=True)
                work.reply_delta("Working on the sample")
                assert gate.wait(40)
                return {"text":"Finished the sample"}

            def advance(expect, send):
                expect("switched")
                gate.set()
                send({"ok":True})

            server.execution.adapters = {"opencode":delayed}
            try:
                proof = harness(server, "activity", root/"profile", advance, script=Path(__file__).with_suffix(".cjs"))
                assert len(calls)==1
                print(proof)
            finally:
                gate.set()


if __name__ == "__main__":
    run()
