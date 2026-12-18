"""11.4 Real paired Edge and offline CLI, controlled owner, isolated synthetic originals. AD-12, ADR-0032/35."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest
from uuid import uuid4
from zipfile import ZipFile

from workbench import delivery_frozen, project_chat
from workbench.tests.artifact_catalog_edge import ROOT, until
from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_delivery_owner import OwnerFixture
from workbench.tests.test_project_chat import ChatFixtureRegistry


class PairedExport(OwnerFixture, unittest.TestCase):
    gdd = OwnerFixture.gdd.replace("assets/map.png", "assets/海图.png")

    def offline(self, path, snapshot, raw):
        # A new CLI process in a different directory, without --workspace or an instance.
        process = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "local01_cli.py"),
                                  "inspect-handoff", path.name], cwd=path.parent, env=self.environment,
                                 capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["decision"], {k:v for k,v in snapshot["receipt"].items() if k != "seen"})
        self.assertEqual(result["portfolio"], {k:v for k,v in snapshot.items() if k != "receipt"})
        self.assertEqual(result["relative_links"][0]["target"], "assets/海图.png")
        with ZipFile(path) as archive:
            self.assertEqual(archive.namelist()[-1], "manifest.json")
            self.assertTrue(all(not f.is_dir() and "/" not in f.filename for f in archive.infolist()))
            self.assertEqual(json.loads(archive.read("manifest.json"))["version"], 3)
            self.assertIn("海图.png", archive.read("README.md").decode())
            for name in ("mechanics.md", "pillars.md", "verification.md"):
                self.assertTrue(archive.read(name).decode().startswith("# "))
            for key, original in raw.items():
                member = result["source_members"][key]
                self.assertEqual(archive.read(member), original)
                self.assertEqual(result["members"][member]["sha256"], sha256(original).hexdigest())
        return sha256(path.read_bytes()).hexdigest()

    def runTest(self):
        runtime = self.server.execution
        runtime.gds = ChatFixtureRegistry()
        runtime.login.status = lambda: {"workspace_id":self.instance.workspace_id, "status":"unknown"}
        attachment = self.project / "assets/海图.png"
        attachment.write_bytes(self.originals["assets/map.png"])
        self.edit(self.gdd + "\r\nRevision two.")
        self.source = self.edit(self.gdd + "\r\nRevision three.")
        self.assertEqual(self.source["revision"], 3)
        self.root_id = next(i["version_id"] for i in self.catalog() if i.get("design_id") == self.source["id"])
        self.selected_tree()
        self.defer()
        self.assertEqual(self.run_review("review")["status"], "passed")
        signed = self.submit(self.body())
        self.assertEqual(signed["revision"], 3)
        key = signed["snapshot_id"]
        with self.index.project_observation(**self.address) as (db, *_):
            original = delivery_frozen.read(db, self.store.scope, key)
        calls = []
        def reply(work, directory):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            calls.append(work.task["role"])
            return {"text":"Synthetic discussion"}
        runtime.adapters = {"opencode":reply}
        anchor = self.instance.request("POST", project_chat.SEND_ROUTE, dict(self.address, main=True, thread_id=None,
            base_revision=3, operation_id="anchor", text="Start"))["turn"]["thread_id"]
        until(lambda: not runtime.running)
        self.assertEqual(len(calls), 1)
        destination = self.root / "离线核验"
        destination.mkdir()
        packets = [destination / "first.zip", destination / "repeat.zip"]
        counts, digests = [], []

        def check(n):
            rows = self.get()["owner"]["exports"]
            counts.append(len(rows))
            self.assertEqual(len(rows), n)
            for row in rows:
                self.assertEqual((row["snapshot_id"], row["root_id"], row["members_sha256"]),
                                 (key, self.root_id, signed["members_sha256"]))
            if n:
                digests.append(self.offline(packets[n-1], *original))
                self.assertEqual(rows[0]["sha256"], digests[-1])
            with self.index.project_observation(**self.address) as (db, *_):
                self.assertEqual(delivery_frozen.read(db, self.store.scope, key), original)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM delivery_confirmation").fetchone()[0], 1)
                self.assertEqual({r[0] for r in db.execute("SELECT thread_id FROM project_chat_turn")}, {anchor})

        def sync(expect, send):
            expect("guided")
            check(0)
            send({})
            expect("first")
            check(1)
            self.assertEqual(self.edit(self.gdd + "\r\nUnapproved fourth version.")["revision"], 4)
            attachment.write_bytes(b"Changed after confirmation")
            send({})
            expect("reopened")
            self.assertEqual(len(self.get()["owner"]["exports"]), 1)
            send({})
            expect("verified")
            check(2)
            send({})
        measurements = harness(self.server, "export", self.root / "profile", sync,
                               script=Path(__file__).with_suffix(".cjs"), anchor=anchor, snapshot=key,
                               paths=list(map(str, packets)), confirmation=signed["confirmation_id"])
        rows = self.get()["owner"]["exports"]
        counts.append(len(rows))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["operation_id"], measurements["interrupted_export"])
        self.assertEqual((rows[0]["snapshot_id"], rows[0]["sha256"]), (key, digests[-1]))
        self.assertEqual(packets[0].read_bytes(), packets[1].read_bytes())
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(calls), 1 + measurements["manual_discussions"])
        self.assertEqual(attachment.read_bytes(), b"Changed after confirmation")
        report = dict(story="11.4", finished_utc=datetime.now(timezone.utc).isoformat(), measurements=measurements,
                      real="Paired Edge, built Studio, loopback HTTP, SQLite, ZIP downloads and two offline CLI reads",
                      controlled="Synthetic owner and decision, isolated project, preflight and chat adapters",
                      excluded="Real owner mapping, creator confirmation, formal export, live models, remote account",
                      live_model_requests=0, automatic_dispatches=0, synthetic_decisions=1, generated_counts=counts,
                      snapshot_id=key, signed_revision=3, later_unsigned_revision=4, member_digest=signed["members_sha256"],
                      originals_checked=len(original[1]), verified_zip_sha256=digests,
                      compared=["original bytes","relative links","sources","mechanics","rules","decisions","deferral"])
        path = ROOT / "logs/local01/workflow-build/checks" / f"11.4-export-edge-{uuid4().hex}.json"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
