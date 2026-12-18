"""AD-11, ADR-0031/35. Exact dependencies of the active delivery tree."""

import unittest

from workbench import artifact_lineage, project_options
from workbench.execution import ExecutionIntent
from workbench.tests.gds_publication_fixture import link_brief
from workbench.tests.test_delivery_match import DeliveryFixture


class DeliveryDependencies(DeliveryFixture, unittest.TestCase):
    def test_only_linked_report_is_required_and_rechecked(self):
        from workbench.design_projection import gds_evidence_result

        self.ready()
        project_options.request(self.index, dict(self.address, scope="research", action="start",
                                                 operation_id="start", generation=0))
        for op in ("used", "unused"):
            payload = dict(self.address, operation_id=op, base_revision=1, prompt="Public harbors",
                           workflow_id="gds-domain-research")
            task, _ = self.store.register(ExecutionIntent.from_payload(payload, resume=False))
            task = self.store.transition(task, "running", session_id="synthetic-" + op)
            link = "https://example.com/harbor/" + op
            result = {**gds_evidence_result(task, [], []), "citations": [link], "workflow_step": "final"}
            self.store.complete(task, result, (("domain-research.md", f"See [harbor]({link})."),))
        items = self.catalog()
        target = next(i for i in items if i["version_id"] == self.root_id)
        used = next(i for i in items if i["operation_id"] == "used")
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="use-report", verified=True,
            target=artifact_lineage.reference(target), source=artifact_lineage.reference(used)))
        view, _ = self.evaluate()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertEqual([f["version_id"] for f in view["files"] if f["native_name"] == "domain-research.md"],
                         [used["version_id"]])
        for op in ("unused", "used"):
            with self.index.project_transaction(**self.address) as (db, _):
                self.assertEqual(1, db.execute("UPDATE executor_gds_candidate SET markdown='bad' WHERE operation_id=?",
                                               (op,)).rowcount)
            result, _ = self.evaluate(view["pins"])
            if op == "unused":
                self.assertEqual(result["combination_id"], view["combination_id"])
            else:
                self.assertFalse(result["eligible"])
                self.assertEqual(result["gaps"][0]["actual"], "reuse_unverified")

    def test_published_narrative_is_bound_to_the_selected_root_and_option_window(self):
        from workbench.design_projection import gds_evidence_result, gds_evidence_sources
        from workbench.gds_sources import select_design_input

        self.ready()
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                 operation_id="enable", generation=0))
        store, task = self.start("story", "narrative", workflow_id="gds-create-narrative", prompt="Draft story")
        with self.index.project_observation(**self.address) as (db, *_):
            docs = select_design_input(db, store.project_id, self.source["revision"], self.source["id"], store.scope[0])
        evidence = gds_evidence_sources(task, docs, None)
        files = [{k: ref[k] for k in ("source_id", "name", "sha256")} for ref in evidence]
        result = {**gds_evidence_result(task, evidence, []), "workflow_step": "fixture",
                  "selected_source": {"id": self.source["id"], "files": files}}
        store.complete(task, result, (("narrative-design.md", "# A lighthouse keeper warns of the fog."),))
        view, _ = self.evaluate()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertEqual(view["pins"]["narrative"]["id"], result["result_id"])
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                 operation_id="next", generation=1))
        changed, _ = self.evaluate(view["pins"])
        self.assertFalse(changed["eligible"])
        self.assertEqual(changed["gaps"][0]["location"], "narrative")
        self.assertEqual(changed["options"]["narrative"], [])

    def test_imported_txt_requires_source_and_unchanged_rule_evidence(self):
        self.source = self.edit(self.gdd)
        original = next(i for i in self.catalog() if i.get("design_id") == self.source["id"])
        self.root_id = original["version_id"]
        self.assertEqual(original["workflow_id"], "intake")
        self.selected("local01-check-gdd", "--operation-id", "txt-rules")
        self.save_mechanics()
        self.save_pillars()
        pending, _ = self.evaluate()
        self.assertEqual([g["location"] for g in pending["gaps"]], ["brief"])
        link_brief(self.store, self.source)
        view, _ = self.evaluate()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertEqual(view["root"]["sha256"], original["sha256"])
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("UPDATE save_evidence SET state='failed' WHERE kind='pillars'")
        failed, _ = self.evaluate(view["pins"])
        self.assertFalse(failed["eligible"])
        self.assertEqual([g["location"] for g in failed["gaps"]], ["pillars"])
