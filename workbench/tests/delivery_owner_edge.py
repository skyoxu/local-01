"""11.3 Real local pairing and Studio over a synthetic, temporary workspace only. AD-7/12, ADR-0031/35."""

from datetime import datetime, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench import delivery_owner, project_chat, service
from workbench.tests.artifact_catalog_edge import ROOT, until
from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_delivery_owner import OwnerFixture
from workbench.tests.test_owner_identity import OWNER
from workbench.tests.test_project_chat import ChatFixtureRegistry


class PairedOwner(OwnerFixture, unittest.TestCase):
    def runTest(self):
        runtime = self.server.execution
        runtime.gds = ChatFixtureRegistry()
        runtime.login.status = lambda: {"workspace_id": self.instance.workspace_id, "status": "unknown"}
        self.ready()
        group = self.save_ux()
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.change(0, "root", version_id=self.root_id)
        tree = self.change(1, "match")
        decision = self.defer()
        self.assertEqual(self.run_review("original")["status"], "passed")
        calls = []
        def reply(work, directory):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            calls.append(work.task["role"])
            return {"text": "Synthetic anchor"}
        runtime.adapters = {"opencode":reply}
        anchor = self.instance.request("POST", project_chat.SEND_ROUTE, dict(self.address, main=True, thread_id=None,
            base_revision=self.index.open(self.store.name)["project"]["revision"], operation_id="anchor", text="Start"))["turn"]["thread_id"]
        until(lambda: not runtime.running)
        self.assertEqual(len(calls), 1)
        confirmed = []
        original = service.WorkspaceHandler._reply
        def interrupt(handler, status, result):
            if handler.path == delivery_owner.CONFIRM and status == 200:
                confirmed.append(result)
                return  # SQL has committed, but the client gets no receipt.
            return original(handler, status, result)

        def sync(expect, send):
            expect("before-consent")
            self.count()
            send({})
            expect("viewed")
            changed = self.change(2, "select", kind="ux", id=group)
            send(dict(added=changed["pins"]["ux"]["files"]))
            expect("changed")
            self.damage(group)
            send({})
            expect("broken")
            self.count()
            self.change(3, "clear", kind="ux")
            self.assertEqual(self.run_review("again", budget=False)["requested"], 0)
            send({})
            expect("interrupted")
            self.count(1)
            receipt, = confirmed
            self.assertEqual(self.get()["owner"]["current"], receipt)
            self.assertEqual(receipt["creator"], OWNER)
            send(dict(snapshot=receipt["snapshot_id"], digest=receipt["members_sha256"]))
        with patch.object(service.WorkspaceHandler, "_reply", interrupt):
            result = harness(self.server, "owner", self.root / "profile", sync,
                             script=Path(__file__).with_suffix(".cjs"), anchor=anchor, owner=OWNER,
                             target=decision["target"]["item_id"], members=[i["version_id"] for i in tree["members"]])
        signed, = confirmed
        self.count(1)
        self.assertEqual(self.get()["owner"]["current"], signed)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(calls), 1)
        with self.index.project_observation(**self.address) as (db, *_):
            self.assertEqual([r[0] for r in db.execute("SELECT thread_id FROM project_chat_turn")], [anchor])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM delivery_confirmation_operation").fetchone()[0], 1)
        report = dict(story="11.3", finished_utc=datetime.now(timezone.utc).isoformat(), measurements=result,
                      real="Paired Edge, built Studio, loopback HTTP, SQLite, lost response and original chat",
                      controlled="Isolated project, local login, synthetic preflight and chat adapters",
                      excluded="Real creator decision, formal export, live models, remote account",
                      model_requests=0, new_dispatches=0, synthetic_decisions=1, exports=0,
                      snapshot_id=signed["snapshot_id"], member_digest=signed["members_sha256"])
        path = ROOT / "logs/local01/workflow-build/checks" / f"11.3-owner-edge-{uuid4().hex}.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
