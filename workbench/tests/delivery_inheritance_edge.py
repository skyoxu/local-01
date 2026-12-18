"""ADR-0052. Real paired Edge and synthetic isolated decisions for the current working draft."""

from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from uuid import uuid4
from zipfile import ZipFile

from workbench import handoff_reader
from workbench.tests.artifact_catalog_edge import ROOT
from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_delivery_inheritance import EditionFixture
from workbench.tests.test_delivery_preflight import answer
from workbench.tests.test_project_chat import ChatFixtureRegistry


class PairedInheritance(EditionFixture, unittest.TestCase):
    conflict = False

    def runTest(self):
        runtime = self.server.execution
        runtime.gds = ChatFixtureRegistry()
        runtime.login.status = lambda: {"workspace_id": self.instance.workspace_id, "status": "unknown"}
        self.seed()
        if self.conflict:
            self.gdd += "\nPlayers must leave without hearing the keeper.\n"
            self.current = self.revise(self.current, "conflicting", self.thread)
        self.check_current()
        active, source = self.root_id, self.source
        fork = self.revise(self.current, "fork", "b"*32, confirm_new_version=True)
        self.source, self.root_id = source, active
        foreign = self.evaluate(root=fork["version_id"])[0]
        self.assertNotIn("ux", foreign["pins"])
        self.assertNotIn("narrative", foreign["pins"])
        comparisons = []

        def compare(checks, payload):
            for check in checks:
                pair = payload["pairs"][check["pair"]]
                sources = {side: payload["sources"][pair[side]] for side in ("left", "right")}
                types = {s["type"] for s in sources.values()}
                if "gdd.md" in types:
                    comparisons.extend(types - {"gdd.md"})
                if self.conflict and types == {"gdd.md", "narrative-design.md"}:
                    for side, doc in sources.items():
                        check[side] = next(int(n) for n, text in doc["lines"].items()
                                           if isinstance(text, str) and "keeper" in text)
                    check.update(finding="conflict", needs_creator_decision=True, decision="Departure sequence",
                                 reason="The old story requires hearing the keeper; the new route forbids it.", action="Reconcile departure rules.")

        self.provider = lambda work: answer(work, change=compare)
        target = self.root / "edition.zip"
        result = harness(self.server, "working-edition", self.root / "profile", lambda *_: None,
                         script=Path(__file__).with_suffix(".cjs"), root=active, foreign=fork["version_id"],
                         origin=self.origin["version_id"], destination=str(target), conflict=self.conflict)
        expected = {"DESIGN.md", "EXPERIENCE.md", "epics.md", "decision-log.md", "narrative-design.md"}
        self.assertTrue(expected <= set(comparisons), comparisons)
        view = self.get()
        if self.conflict:
            self.assertEqual(view["preflight"]["status"], "conflict")
            self.assertFalse(view["owner"]["can_confirm"])
            self.assertFalse(target.exists())
            self.count()
        else:
            self.assertEqual(view["preflight"]["status"], "passed")
            read = handoff_reader.run(SimpleNamespace(path=target, member=None))
            self.assertEqual(read["decision"]["root_id"], active)
            self.assertNotIn(fork["version_id"], read["source_members"])
            self.assertNotIn(self.origin["version_id"], read["source_members"])
            self.assertTrue(expected <= {f["native_name"] for f in read["portfolio"]["files"]})
            with ZipFile(target) as packet:
                self.assertIn("同一工作稿沿用的材料", packet.read("README.md").decode())
                self.assertTrue(all("/" not in name for name in packet.namelist()))
        record = dict(result, compared=sorted(comparisons), finished_utc=datetime.now(timezone.utc).isoformat(),
                      controlled="Isolated synthetic owner, materials and preflight responses. No external model.",
                      real="Edge, paired Studio, HTTP, database, preflight and archive reader")
        path = ROOT / "logs/local01/workflow-build/checks" / f"delivery-inheritance-edge-{uuid4().hex}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(path.relative_to(ROOT))


class PairedConflict(PairedInheritance):
    conflict = True


if __name__ == "__main__":
    unittest.main()
