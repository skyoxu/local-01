"""Explicit project reuse, exact replay and the authenticated route (AD-6, ADR-0031, ADR-0035)."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
from threading import Thread
from unittest.mock import patch

from workbench import artifact_catalog as catalog, artifact_lineage as lineage, artifact_revisions
from workbench.execution import EVENTS_ROUTE
from workbench.instance import Workspace
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.paths import ProjectError
from workbench.service import WorkspaceServer, _BROWSER_ROUTES
from workbench.tests.test_artifact_catalog import CatalogFixture


def request(target, source, operation):
    return {"operation_id": operation, "target": lineage.reference(target),
            "source": lineage.reference(source), "verified": True}


class ReuseTests(CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start()
        self.release("brief")
        self.release("left", "gds-gdd")
        self.release("right", "gds-gdd")
        self.brief, = [item for item in self.items() if item["native_name"] == "brief.md"]
        self.left, self.right = sorted(
            (item for item in self.items() if item["native_name"] == "gdd.md"), key=lambda item: item["operation_id"],
        )
        self.fields = request(self.left, self.brief, "first")

    def reuse(self, fields):
        return self.request(lineage.REUSE_ROUTE, **fields)["receipt"]

    def links(self, target):
        return self.original(target)["lineage"]["reuses"]

    def test_two_designs_share_a_brief_then_only_one_receives_the_verified_revision(self):
        inputs = self.request(EVENTS_ROUTE)["design_inputs"]
        self.assertEqual(self.links(self.left), [])
        self.assertEqual(self.links(self.right), [])
        left = self.reuse(self.fields)
        right = self.reuse(request(self.right, self.brief, "second"))
        edited = self.request(artifact_revisions.ROUTE, operation_id="new", new_filename="New brief.md",
                              markdown="New loop", **{k: self.brief[k] for k in ("version_id", "filename", "sha256")})["artifact"]
        self.assertEqual(self.original(edited)["status"], "draft")
        for target, original in ((self.left, left), (self.right, right)):
            self.assertEqual(self.links(target), [original])
            self.assertEqual(original["source"], lineage.reference(self.brief))
            self.assertEqual(self.original(target)["lineage"]["choices"], [edited["version_id"]])
        additional = self.reuse(request(self.left, edited, "third"))
        self.api.close()
        self.start()
        self.assertEqual(self.links(self.left), [left, additional])
        self.assertEqual(self.links(self.right), [right])
        self.assertEqual(self.links(edited), [])
        self.assertEqual(self.links(self.brief), [])
        self.assertEqual(additional["source"], lineage.reference(edited))
        self.assertEqual(self.original(edited)["status"], "draft")
        self.assertEqual(self.request(EVENTS_ROUTE)["design_inputs"], inputs)
        self.assertNotIn(self.right["version_id"], json.dumps(self.original(self.left)))
        self.assertNotIn(self.left["version_id"], json.dumps(self.original(self.right)))
        self.assertEqual(self.calls, [])

    def test_explicitly_supplemented_legacy_design_keeps_the_unknown_original_history(self):
        upload = IntakeContent.txt("Tide.txt", b"Preserved original")
        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission("legacy", 0, upload))
        old, = [item for item in self.items() if item["publication"] == "original"]
        before = self.original(old)
        self.assertEqual(before["origin_status"], "unverified")
        self.assertTrue(before["lineage"]["can_reuse"])
        added = self.reuse(request(old, self.brief, "later"))
        self.assertEqual(self.links(old), [added])
        self.assertEqual(self.original(old)["lineage"]["sources"], [])
        self.assertEqual(self.original(old)["origin_status"], "unverified")
        self.assertEqual(self.original(old)["original_base64"], before["original_base64"])
        self.assertEqual(self.links(self.left), [])

    def test_no_confirmation_ambiguous_wrong_material_and_cross_project_fail_closed(self):
        sidecar = next(item for item in self.items() if item["native_name"] == "epics.md")
        for fields, code in (
            ({"verified": False}, "artifact_confirmation_required"), ({"verified": 1}, "artifact_confirmation_required"),
            ({"source": {"filename": self.brief["filename"]}}, "artifact_target_required"),
            ({"target": self.fields["target"] | {"filename": "Wrong.md"}}, "artifact_changed"),
            ({"source": self.fields["source"] | {"sha256": "0" * 64}}, "artifact_changed"),
            ({"source": self.fields["source"] | {"artifact_id": self.right["artifact_id"]}}, "artifact_changed"),
            ({"source": lineage.reference(self.right)}, "artifact_link_denied"),
            ({"target": lineage.reference(sidecar)}, "artifact_link_denied"),
            ({"target": lineage.reference(self.brief)}, "artifact_link_denied"),
            ({"source": lineage.reference(sidecar)}, "artifact_link_denied"),
            ({"other": "ignored"}, "invalid_request"),
        ):
            with self.subTest(reason=code), self.assertRaises(ProjectError) as error:
                self.reuse(self.fields | fields)
            self.assertEqual(error.exception.code, code)
        with self.assertRaises(ProjectError) as error:
            self.request(lineage.REUSE_ROUTE, self.clock, **self.fields)
        self.assertEqual(error.exception.code, "artifact_changed")
        self.assertEqual(self.links(self.left), [])
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='artifact_reuse'").fetchone())

    def test_interrupted_save_replay_and_conflict_publish_one_verified_receipt(self):
        insert = lineage._insert

        def interrupted(*args):
            insert(*args)
            raise RuntimeError("Interrupted")

        with patch.object(lineage, "_insert", side_effect=interrupted):
            with self.assertRaisesRegex(RuntimeError, "Interrupted"):
                self.reuse(self.fields)
        self.assertEqual(self.links(self.left), [])
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(self.reuse, [self.fields] * 3))
        self.assertEqual(results, [results[0]] * 3)
        self.assertEqual(self.links(self.left), [results[0]])
        self.assertEqual(self.reuse(self.fields), results[0])
        with self.assertRaises(ProjectError) as error:
            self.reuse(request(self.right, self.brief, "first"))
        self.assertEqual(error.exception.code, "operation_conflict")
        with self.assertRaises(ProjectError) as error:
            self.reuse(self.fields | {"operation_id": "duplicate"})
        self.assertEqual(error.exception.code, "artifact_already_linked")
        self.assertEqual(self.links(self.right), [])
        self.assertEqual(self.links(self.left), [results[0]])

    def test_damaged_link_is_flagged_and_cannot_be_replayed_or_adopted(self):
        self.reuse(self.fields)
        self.change("UPDATE artifact_reuse SET receipt=json_set(receipt,'$.source.filename','Other.md')")
        projected = self.original(self.left)["lineage"]
        self.assertEqual(projected["unverified_count"], 1)
        self.assertEqual(projected["reuses"], [])
        self.assertEqual(projected["choices"], [])
        with self.assertRaises(ProjectError) as error:
            self.reuse(self.fields)
        self.assertEqual(error.exception.code, "artifact_link_unverified")
        self.assertEqual(self.links(self.right), [])
        self.assertEqual(self.original(self.brief)["status"], "candidate")

    def test_current_and_legacy_missing_evidence_cannot_become_verified_sources(self):
        self.release("other-brief")
        other, = [i for i in self.items() if i["operation_id"] == "other-brief"]
        self.release("other-gdd", "gds-gdd", brief_version=other["version_id"])
        target, = [i for i in self.items() if i["operation_id"] == "other-gdd" and i["native_name"] == "gdd.md"]
        self.change("DELETE FROM artifact_group WHERE result_id=?", (self.brief["result_id"],))
        for dependent in (self.left, self.right):
            with self.assertRaises(ProjectError):
                self.original(dependent)
        self.assertEqual(self.original(target)["lineage"]["choices"], [other["version_id"]])
        self.change("UPDATE executor_parent_result SET payload=json_remove(payload,'$.source_contract','$.lineage_version') "
                    "WHERE result_id=?", (self.brief["result_id"],))
        self.assertEqual(self.original(self.brief)["origin_status"], "unverified")
        self.assertEqual(self.original(target)["lineage"]["choices"], [other["version_id"]])
        with self.assertRaises(ProjectError) as error:
            self.reuse(request(target, self.brief, "old-brief"))
        self.assertEqual(error.exception.code, "artifact_link_denied")

    def test_research_drafts_are_checked_individually_against_the_original_verified_citations(self):
        from workbench.design_projection import gds_evidence_result
        from workbench.execution import ExecutionIntent, ExecutionStore

        self.change("UPDATE project SET options=json_set(options,'$.research','enabled')")
        store = ExecutionStore(self.index, "Harbor", self.harbor["id"], self.workspace.id,
                               self.workspace.record.parent, "fixture-worker")
        payload = {**self.scope(self.harbor), "operation_id": "report", "base_revision": 0,
                   "prompt": "Public harbors", "workflow_id": "gds-domain-research"}
        task, _ = store.register(ExecutionIntent.from_payload(payload, resume=False))
        task = store.transition(task, "running", session_id="synthetic-research")
        link = "https://example.com/harbor/%401"
        body = f"See [harbor]({link})."
        result = {**gds_evidence_result(task, [], []), "citations": [link], "workflow_step": "final"}
        store.complete(task, result, (("domain-research.md", body),))
        report, = (item for item in self.items() if item["task_id"] == task["task_id"])

        def edit(parent, operation, markdown):
            fields = {k: parent[k] for k in ("version_id", "filename", "sha256")}
            draft = self.request(artifact_revisions.ROUTE, operation_id=operation, markdown=markdown, **fields)["artifact"]
            observed = self.original(draft)
            self.assertEqual((observed["markdown"], observed["status"]), (markdown, "draft"))
            return draft

        valid = edit(report, "retained", "Edited. " + body)
        missing = edit(valid, "missing", "Harbor notes with no evidence.")
        changed = edit(missing, "replaced", body.replace("%401", "@1"))
        extra = edit(valid, "extra", body + " See https://example.com/other")
        repaired = edit(changed, "restored", "Corrected. " + body)
        brief = edit(self.brief, "unaffected", "Brief without citations.")
        choices = self.original(self.left)["lineage"]["choices"]
        self.assertCountEqual(choices, [i["version_id"] for i in (report, valid, repaired, self.brief, brief)])
        for draft in (missing, changed, extra):
            with self.assertRaises(ProjectError) as error:
                self.reuse(request(self.left, draft, "link-" + draft["operation_id"]))
            self.assertEqual(error.exception.code, "artifact_link_denied")

        # Recreate an exact pre-fix receipt for the draft that replaced the verified URL.
        old = lineage._receipt(store.scope, lineage.reference(self.left), lineage.reference(changed),
                               "old", "2026-12-13T00:00:00+00:00")
        with self.index.project_transaction("Harbor", self.harbor["id"]) as (db, _):
            lineage._insert(db, store.scope, old)
            before = [tuple(row) for row in db.execute("SELECT version_id,digest FROM artifact_publication")]
            saved = db.execute("SELECT receipt FROM artifact_reuse WHERE operation_id='old'").fetchone()[0]
        allowed = [self.reuse(request(self.left, item, "reuse-" + item["operation_id"])) for item in (valid, repaired)]
        self.api.close()
        self.start()
        observed = self.original(self.left)["lineage"]
        self.assertEqual((observed["reuses"], observed["unverified_count"]), (allowed, 1))
        self.assertEqual(self.original(report)["markdown"], body)
        self.assertEqual(self.links(self.right), [])
        with self.assertRaises(ProjectError):
            self.reuse(request(self.left, changed, "old"))
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            self.assertEqual(db.execute("SELECT receipt FROM artifact_reuse WHERE operation_id='old'").fetchone()[0], saved)
            self.assertEqual([tuple(row) for row in db.execute("SELECT version_id,digest FROM artifact_publication")], before)

    def test_hidden_project_cannot_be_linked(self):
        record = next(p for p in self.index.scan(visible_only=True) if p["name"] == "Harbor")
        self.index.remove_from_workbench("Harbor", record["directory_id"])
        with self.assertRaises(ProjectError) as error:
            self.reuse(self.fields)
        self.assertEqual(error.exception.code, "project_removed")

    def test_local_service_requires_auth_and_rejects_duplicate_nested_fields(self):
        route = lineage.REUSE_ROUTE
        self.assertIn(("POST", route), _BROWSER_ROUTES)
        self.assertNotIn(("GET", route), _BROWSER_ROUTES)
        workspace = Workspace(self.index.workspace.parent, self.workspace.id, self.workspace.record)
        with WorkspaceServer(workspace, 0) as server, patch.object(server, "project_index", return_value=self.index):
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                body = self.scope(self.harbor) | self.fields
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=4)) as http:
                    http.request("POST", route, json.dumps(body), {"Content-Type": "application/json"})
                    with http.getresponse() as response:
                        self.assertEqual(response.status, 401)
                        self.assertEqual(json.load(response)["error"]["code"], "not_authenticated")
                raw = json.dumps(body).replace('"target": {', '"target": {"filename":"Wrong",')
                headers = {"Content-Type": "application/json", "Authorization": f"Bearer {server.instance.token}"}
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=4)) as http:
                    http.request("POST", route, raw, headers)
                    with http.getresponse() as response:
                        self.assertEqual(response.status, 400)
                        self.assertEqual(json.load(response)["error"]["code"], "invalid_request")
                self.assertEqual(self.links(self.left), [])
                saved = server.instance.request("POST", route, body)["receipt"]
                detail = server.instance.request("POST", catalog.READ_ROUTE, {
                    **self.scope(self.harbor), "version_id": self.left["version_id"],
                })
                self.assertEqual(detail["artifact"]["lineage"]["reuses"], [saved])
            finally:
                server.shutdown()
                worker.join(5)
                self.assertFalse(worker.is_alive())
