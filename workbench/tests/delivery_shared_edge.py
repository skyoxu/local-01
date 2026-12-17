"""E07/E11, ADR-0035. Isolated Edge observer sharing a signed-in local operator's project."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import unittest
from uuid import uuid4

from workbench.operation_rounds import LOCAL
from workbench.tests.artifact_catalog_edge import ROOT
from workbench.tests.delivery_gateway import session
from workbench.tests.test_delivery_owner import OwnerFixture


class GuestBrowser(OwnerFixture, unittest.TestCase):
    def runTest(self):
        self.selected_tree()
        self.assertEqual(self.run_review("first")["status"], "passed")
        old = self.submit(self.body(operation="local"))
        group = self.save_ux()
        self.change(2, "select", kind="ux", id=group)
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        self.assertEqual(self.run_review("second")["status"], "passed")
        before = self.get()
        self.assertIsNone(self.server.rounds.operator)
        self.server.rounds.enter(self.server.rounds.epoch, "b"*64)
        remote, guest = session(self, for_browser=True)
        token = remote.signed(email=guest, sub="fixture-guest")
        data = dict(url=f"http://127.0.0.1:{remote.port}/", assertion=token, name=self.store.name,
                    old=old["snapshot_id"], review=before["preflight"]["review_id"])
        command = ["node", str(Path(__file__).with_suffix(".cjs"))]
        proc = subprocess.run(command, input=json.dumps(data), cwd=ROOT, timeout=85, capture_output=True,
                              encoding="utf-8", errors="replace")
        if proc.returncode:
            self.fail(proc.stderr[-1600:].replace(token, "[fixture]"))
        result = json.loads(proc.stdout)
        current = self.get()
        self.assertEqual(self.server.rounds.operator, "b"*64)
        self.assertEqual(current["generation"], before["generation"])
        self.assertEqual(current["combination_id"], before["combination_id"])
        decision, prior = current["owner"]["history"]
        self.assertEqual(prior, old)
        self.assertNotEqual(decision["creator"], LOCAL)
        self.assertEqual(decision["review_id"], data["review"])
        self.assertEqual(decision["snapshot_id"], result["snapshot"])
        exports = current["owner"]["exports"]
        self.assertEqual(len(exports), 3)
        self.assertEqual(exports[0]["operation_id"], result["interrupted_export"])
        self.assertEqual(exports[0]["sha256"], result["downloads"][old["snapshot_id"]])
        self.assertEqual({row["snapshot_id"]: row["sha256"] for row in exports}, result["downloads"])
        self.assertEqual(set(result["downloads"]), {old["snapshot_id"], decision["snapshot_id"]})
        report = dict(finished_utc=datetime.now(timezone.utc).isoformat(), real="Edge, local gateway, SQLite, ZIP bytes",
                      controlled="Synthetic signed guest, temporary operator project and preflight adapters",
                      excluded="Live accounts, Cloudflare, human acceptance, real H1 or formal distribution",
                      operator_unchanged=True, selection_unchanged=True, original_signer_unchanged=True,
                      live_models=0, measurements=result)
        path = ROOT / "logs/local01/workflow-build/checks" / f"11-shared-edge-{uuid4().hex}.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


class EvidenceBrowser(OwnerFixture, unittest.TestCase):
    def runTest(self):
        from workbench.tests.test_delivery_evidence import reviewed_revision
        chosen, other = reviewed_revision(self)
        before = self.get()
        self.assertIsNone(self.server.rounds.operator)
        self.server.rounds.enter(self.server.rounds.epoch, "b"*64)
        remote, guest = session(self, for_browser=True)
        token = remote.signed(email=guest, sub="fixture-reader")
        data = dict(url=f"http://127.0.0.1:{remote.port}/", assertion=token, name=self.store.name,
                    review=before["preflight"]["review_id"], chosen=chosen["version_id"], other=other["version_id"])
        proc = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], input=json.dumps(data),
                              cwd=ROOT, timeout=65, capture_output=True, encoding="utf-8", errors="replace")
        if proc.returncode:
            self.fail(proc.stderr[-1600:].replace(token, "[fixture]"))
        self.assertEqual(self.get()["owner"]["seen"], before["owner"]["seen"])
        self.assertEqual(len(self.calls), 1)
        print(proc.stdout.strip())


if __name__ == "__main__":
    unittest.main()
