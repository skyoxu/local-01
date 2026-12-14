"""Isolated 9.1 and 9.2 service and authenticated readback (AD-8/10, ADR-0031/35)."""

from workbench import save_evidence as ledger
from workbench.intake import IntakeContent, IntakeSubmission


class EvidenceService:
    def setUp(self):
        from collections import Counter
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from uuid import uuid4
        from workbench.instance import Workspace, PROJECTS_ROUTE
        from workbench.tests.resume_edge import ROOT, service
        root = Path(self.enterContext(TemporaryDirectory(dir=ROOT / "logs")))
        (root / "private").mkdir()
        self.workspace = Workspace(root, uuid4().hex, root / "private" / "service.json")
        self.counts = Counter()
        self.server = self.enterContext(service(self.workspace, self.counts))
        self.sent = []
        self.api = self.server.instance
        project = self.api.request("POST", PROJECTS_ROUTE, {"name":"Harbor"})["project"]
        self.scope = dict(name="Harbor", project_id=project["id"])
        self.server.execution.adapters = {"opencode": self.respond}

    def save(self, text, op="save", revision=0, parent=None):
        from workbench.intake import INTAKE_ROUTE
        body = IntakeSubmission(op, revision, IntakeContent.txt("Draft.txt", text.encode()), parent)
        return self.api.request("POST", INTAKE_ROUTE, body.payload(**self.scope))

    def rows(self):
        with self.server.project_index().project_observation(**self.scope) as (db, _, _, identity):
            return ledger.rows(db, (self.workspace.id, identity))

    def wait_for(self, predicate):
        from time import monotonic, sleep
        deadline = monotonic() + 6
        while monotonic() < deadline:
            rows = self.rows()
            if predicate(rows):
                return rows
            sleep(.03)
        self.fail(str([(r["kind"], r["state"], r["diagnostic"]) for r in self.rows()]) + str(self.counts))

    def retry(self, job):
        from workbench.evidence_runtime import RETRY
        return self.api.request("POST", RETRY, dict(self.scope, **{
            key:job[key] for key in ("source_id", "version_id", "event_id", "attempt")}))

    def report(self, job):
        from workbench.rule_checks import CHECK_VIEW_ROUTE
        return self.api.request("POST", CHECK_VIEW_ROUTE, dict(self.scope, source_id=job["source_id"],
                                source_revision=job["source_revision"]))
