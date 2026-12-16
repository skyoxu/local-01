"""ADR-0039. Real browser, task registration and context propagation, synthetic OpenCode outputs."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from workbench import opencode_api
from workbench.tests.studio_workflow_edge import ROOT, Workspace, create, seed, service, harness


def run(mode):
    with TemporaryDirectory(dir=ROOT/"logs", prefix="model-picker-") as d:
        root = Path(d).resolve()
        (root/"private").mkdir()
        config = root/"openai.local.json"
        data = json.loads(opencode_api.TEMPLATE.read_text(encoding="utf-8"))
        data["mode"] = mode
        data["provider"]["openai"]["options"] = {"apiKey":"fake-local-key","baseURL":"https://example.invalid"}
        config.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(opencode_api,"CONFIG",config), service(
                Workspace(root,uuid4().hex,root/"private/service.json"),Counter()) as server:
            scope=create(server,"Harbor")
            seed(server,scope)
            create(server,"Clock")
            server.execution.login.status=lambda: {"workspace_id":server.workspace.id,
                                                   "status":"connected" if mode=="subscription" else "api_configured"}
            gate=Event()
            history=[]

            def controlled(work,_):
                endpoint, model = opencode_api.resolve()
                history.append((model["id"],model["variant"],bool(endpoint)))
                work.transition("session_ready",session_id=work.task["session_id"] or "ses_"+work.task["task_id"])
                work.before_send(running=True)
                number=len(history)
                if number==1:
                    work.reply_delta("Working")
                    assert gate.wait(25)
                return {"text":f"Received {number}"}

            def advance(expect,send):
                expect("queued")
                gate.set()
                send({"ok":True})

            server.execution.adapters={"opencode":controlled}
            try:
                proof=harness(server,mode,root/"profile",advance,script=Path(__file__).with_suffix(".cjs"))
            finally:
                gate.set()
            api = mode=="api"
            picked = ("gpt-5.4","medium",True) if api else ("gpt-6.1-sol","high",False)
            assert history==[picked,picked,("gpt-6.2-sol","high",api)], history
            print(mode,proof,history,flush=True)


if __name__=="__main__":
    run("subscription")
    run("api")
