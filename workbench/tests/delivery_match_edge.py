"""11.1 / OKR-5. Real paired Edge on synthetic, separately published roots (AD-11, ADR-0031/32/35)."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench import delivery_selection, project_chat
from workbench.execution import ExecutionIntent
from workbench.gds_workflow import WorkflowRequest
from workbench.tests.artifact_catalog_edge import ROOT, STAMP, until
from workbench.tests.gds_publication_fixture import publish_brief, publish_draft
from workbench.tests.resume_edge import monitor
from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_delivery_match import DeliveryFixture, DIRECTION, NAME
from workbench.tests.test_project_chat import ChatFixtureRegistry
from workbench.tests.test_prototype_gate import add_blocked_alternative


class PairedStudio(DeliveryFixture, unittest.TestCase):
    def publish(self, op, text, pairs, *, headings_only=False):
        with patch("workbench.execution._now", return_value=STAMP):
            task, _ = self.store.register(ExecutionIntent(op, "Design", 1, None, WorkflowRequest("gds-gdd", "draft", None)))
            task = self.store.transition(task, "running", session_id="fixture-" + op)
            epics = "# Epics" if headings_only else "# Epics\nPlayers must reach the harbor."
            decisions = "# Log" if headings_only else "# Log\nCampaign must work offline."
            publish_draft(self.store, task, (("gdd.md", text), ("epics.md", epics), ("decision-log.md", decisions)))
        root, = [i for i in self.catalog() if i["operation_id"] == op and i["native_name"] == "gdd.md"]
        self.source = dict(id=root["design_id"], revision=1)
        self.selected("local01-check-gdd", "--operation-id", op + "-checks")
        extraction = self.save_mechanics(op + "-mechanics")
        _, review = self.save_pillars(op + "-pillars")
        ux = [self.save_ux(op + "-ux-" + str(n)) for n in range(pairs)]
        # Independent oracle: only these exact publication operations and the shared brief.
        files = {i["version_id"]:i["native_name"] for i in self.catalog()
                 if i["operation_id"] in ("fixture-brief", op) or i["result_id"] in ux}
        return dict(root=root["version_id"], filename=root["filename"], files=files, ux=ux,
                    mechanics=extraction["result_id"], pillars=review["result_id"])

    def runTest(self):
        self.server.execution.gds = ChatFixtureRegistry()
        self.server.execution.login.status = lambda: {"workspace_id": self.instance.workspace_id, "status": "unknown"}
        self.index.set_executor(NAME, self.opened["id"], "codex")
        publish_brief(self.store, 1)
        a = self.publish("first", self.gdd, 1, headings_only=True)
        a["blocked"] = add_blocked_alternative(self)
        b = self.publish("second", self.gdd.removesuffix(DIRECTION), 2)
        c = self.publish("incomplete", self.gdd.removesuffix(DIRECTION), 1)
        self.damage(c["ux"][0])
        self.assertEqual(a["filename"], b["filename"])
        common, = set(a["files"]) & set(b["files"])
        self.assertEqual(a["files"][common], "brief.md")
        counts = Counter()

        def reply(work, _):
            work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
            work.before_send(running=True)
            counts["controlled_sends"] += 1
            return {"text": "Delivery discussion recorded"}

        self.index.set_executor(NAME, self.opened["id"], "opencode")
        self.server.execution.adapters = {"opencode": reply}
        anchor = self.instance.request("POST", project_chat.SEND_ROUTE, dict(self.address, main=True, thread_id=None,
            base_revision=1, operation_id="anchor", text="Anchor"))["turn"]["thread_id"]
        until(lambda: not self.server.execution.running)
        self.assertEqual(counts["controlled_sends"], 1)
        counts.clear()
        self.enterContext(monitor(self.server.execution, "_schedule", counts, "scheduled"))
        results = {}

        def tree():
            return self.instance.request("POST", delivery_selection.READ, self.address)

        def sync(expect, send):
            expect("before")
            first = tree()
            self.assertTrue(first["eligible"], first["gaps"])
            self.assertNotIn("ux", first["pins"])
            self.assertFalse(counts)
            send({})
            expect("sent")
            until(lambda: not self.server.execution.running)
            self.assertEqual(tree(), first)
            self.assertEqual(counts, {"scheduled": 1, "controlled_sends": 1})
            results["members_unchanged_after_reference"] = [m["version_id"] for m in first["members"]]
            send({})
            expect("damage")
            self.assertEqual(tree()["pins"]["ux"]["id"], a["ux"][0])
            self.damage(a["ux"][0])
            damaged = tree()
            self.assertFalse(damaged["eligible"])
            self.assertEqual(damaged["gaps"][0]["files"], ["EXPERIENCE.md"])
            send({})
            expect("cleared")
            cleared = tree()
            self.assertTrue(cleared["eligible"], cleared["gaps"])
            self.assertNotIn("ux", cleared["pins"])
            self.assertEqual(first["combination_id"], cleared["combination_id"])
            send({})
            expect("recover")
            def change(action, **fields):
                return self.instance.request("POST", delivery_selection.CHANGE, dict(self.address, action=action,
                    operation_id="restore-" + action, generation=tree()["generation"], **fields))
            change("root", version_id=c["root"])
            send(change("match"))

        result = harness(self.server, "delivery", self.root / "profile", sync,
                         script=Path(__file__).with_suffix(".cjs"), a=a, b=b, incomplete=dict(root=c['root'], group=c['ux'][0]), anchor=anchor)
        last = tree()
        self.assertEqual(last["root_id"], b["root"])
        self.assertEqual(last["pins"]["ux"]["id"], b["ux"][1])
        self.assertTrue(last["eligible"], last["gaps"])
        self.assertEqual(counts, {"scheduled": 1, "controlled_sends": 1})
        with self.index.project_observation(**self.address) as (db, *_):
            for table in ("handoff_preparation", "handoff_confirmation", "delivery_preflight"):
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (table,)).fetchone():
                    self.assertFalse(db.execute("SELECT 1 FROM " + table).fetchone())
            turns = list(db.execute("SELECT thread_id FROM project_chat_turn"))
            self.assertEqual([i[0] for i in turns], [anchor, anchor])
        report = dict(story="11.1", finished_utc=datetime.now(timezone.utc).isoformat(),
                      real="Paired Edge, Studio, authenticated loopback, project transactions, actual JS controls",
                      controlled="Synthetic publication inputs, UX loss, local adapter responses",
                      excluded="Launcher, external models, live identity, preflight, H1 and export",
                      approved=[a,b], measured=result, counts=dict(counts), extra_dispatches=0,
                      model_calls=0, physical_h1=0, preflight=0, **results)
        path = ROOT / "logs/local01/workflow-build/checks" / f"11.1-delivery-edge-{uuid4().hex}.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
