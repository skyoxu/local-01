"""Paired Edge, real HTTP and SQLite, entirely synthetic content and providers. AD-11, ADR-0031/32/35."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench.native import NativeOutcome
from workbench import delivery_preflight, delivery_selection, project_chat
from workbench.tests.artifact_catalog_edge import ROOT, until
from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_delivery_match import DeliveryFixture
from workbench.tests.test_delivery_preflight import answer
from workbench.tests.test_project_chat import ChatFixtureRegistry


class PairedPreflight(DeliveryFixture, unittest.TestCase):
    model_answers = True
    gdd = DeliveryFixture.gdd + "Demo route. " * 56 + "Online demo only: mandatory two-player online matching.\r\n"

    def runTest(self):
        service = self.server.execution
        service.gds = ChatFixtureRegistry()
        service.login.status = lambda: {"workspace_id": self.instance.workspace_id, "status": "unknown"}
        with patch("workbench.tests.gds_publication_fixture.DRAFT_BODY", "Solo route. " * 56 + "Campaign: single-player offline only.\n"):
            self.ready()
        from workbench import artifact_lineage, artifact_revisions
        root = next(i for i in self.catalog() if i["version_id"] == self.root_id)
        first = next(i for i in self.catalog() if i["native_name"] == "brief.md")
        empty = artifact_revisions.save(self.store, dict(self.address, operation_id="no-prose",
            markdown="<!-- No design content -->", **artifact_revisions._ref(first)))["artifact"]
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="link-empty", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(empty)))
        self.index.set_executor(self.store.name, self.store.project_id, "opencode")
        counts = Counter()
        attempts = []
        self.enterContext(patch("workbench.opencode_receipts.lookup", return_value=None))

        def dispute(checks, payload):
            self.assertEqual(len(checks), 3)
            self.assertEqual(len(payload["sources"]), 3)
            target, = [i for i in checks if payload["pairs"][i["pair"]]["focus"] == "brief/gdd"]
            pair = payload["pairs"][target["pair"]]
            for side in ("left", "right"):
                lines = payload["sources"][pair[side]]["lines"]
                target[side], = [int(n) for n, text in lines.items() if "player" in text]
            target.update(finding="conflict", needs_creator_decision=True, decision="Player count", reason="Solo versus mandatory matching.",
                          action="Check whether campaign and demo refer to the same mode.")

        finish_review = Event()

        def reply(work, _):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            if work.interview:
                attempts.append((work.task["task_id"], work.task["run"]["generation"]))
                if len(attempts) == 1:
                    raise NativeOutcome("paused", "interview_not_dispatched")
            work.before_send(running=True)
            counts[work.task["role"]] += 1
            if work.interview:
                if len(attempts) == 2:
                    raise NativeOutcome("paused", "outcome_unknown")
                question, = work.interview["candidates"]
                self.assertEqual(len(question["sources"]), 2)
                from workbench.tests.dialogue_fixture import response
                answers = ["只保留单人战役。", "战役保留单人，在线演示采用双人。"] if self.model_answers else ["Solo", "Separate modes"]
                return response(work, question="战役与演示的人数是否相同？", answers=answers,
                                recommended=2, finish=bool(work.interview["decisions"]))
            if work.task["role"] == delivery_preflight.ROLE:
                self.assertTrue(finish_review.wait(40))
                return answer(work, change=dispute)
            return {"text": "Synthetic anchor"}

        service.adapters = {"opencode": reply}
        anchor = self.instance.request("POST", project_chat.SEND_ROUTE, dict(self.address, main=True, thread_id=None,
            base_revision=self.index.open(self.store.name)["project"]["revision"], operation_id="anchor", text="Start"))["turn"]["thread_id"]
        until(lambda: not service.running)
        counts.clear()
        snapshots = []

        def sync(expect, send):
            for state, calls in [("ready", 0), ("conflict", 1), ("passed", 4)]:
                expect(state)
                tree = self.instance.request("POST", delivery_selection.READ, self.address)
                report = tree["preflight"]
                self.assertEqual(report["status"], state)
                self.assertEqual(sum(counts.values()), calls)
                if state == "passed":
                    self.assertEqual((report["requested"], report["reused"]), (0, 3))
                    issue, = [i for i in report["findings"] if "exclusion" in i]
                    saved = issue["exclusion"]
                    ref = issue[saved["side"]]
                    self.assertEqual(saved["offset"], 409)
                    self.assertEqual(saved["quote"], ref["excerpt"][409:709])
                    for key in ("version_id", "sha256", "line"):
                        self.assertEqual(saved[key], ref[key])
                snapshots.append(dict(status=state, generation=tree["generation"], combination=tree["combination_id"],
                                      requested=report.get("requested", 0), reused=report.get("reused", 0),
                                      covered=report["covered"], pairs=report["pairs"], calls=dict(counts)))
                send({})
                if state == "ready":
                    try:
                        expect("running")
                        active = self.instance.request("POST", delivery_selection.READ, self.address)
                        self.assertEqual(active["preflight"]["status"], "running")
                    finally:
                        finish_review.set()
                    send({})

        result = harness(self.server, "preflight", self.root / "profile", sync,
                         script=Path(__file__).with_suffix(".cjs"), root=self.root_id, anchor=anchor,
                         empty=empty["version_id"], brief=first["version_id"], modelAnswers=self.model_answers)
        self.assertEqual(len({s["combination"] for s in snapshots}), 1)
        with self.index.project_observation(**self.address) as (db, *_):
            self.assertEqual(db.execute("SELECT COUNT(*) FROM delivery_preflight").fetchone()[0], 3)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM executor_task WHERE role=?",
                                        (delivery_preflight.ROLE,)).fetchone()[0], 1)
            for table in ("handoff_preparation", "handoff_confirmation"):
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (table,)).fetchone():
                    self.assertFalse(db.execute("SELECT 1 FROM " + table).fetchone())
            self.assertEqual([r[0] for r in db.execute("SELECT thread_id FROM project_chat_turn")], [anchor])
        self.assertEqual(sum(counts.values()), 4)
        original, retry, fresh, finished = attempts
        self.assertNotEqual(fresh[0], finished[0])
        self.assertEqual(retry, (original[0], 1))
        self.assertNotEqual(fresh[0], original[0])
        report = dict(story="11.2", finished_utc=datetime.now(timezone.utc).isoformat(), states=snapshots,
                      real="Paired Edge, built Studio, loopback HTTP, SQLite, checkpoints and original chat",
                      controlled="Synthetic project, local participant, budget, OpenCode adapter and grill recommendation",
                      excluded="External models, real creator identity or allowance, launcher, H1, export",
                      model_requests=0, confirmations=0, measurements=result)
        path = ROOT / "logs/local01/workflow-build/checks" / f"11.2-preflight-edge-{uuid4().hex}.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


class LegacyPreflight(PairedPreflight):
    model_answers = False


if __name__ == "__main__":
    unittest.main()
