"""11.1 Source and eligibility matrix through project publications (AD-11, ADR-0031/32/35)."""

import unittest
from unittest.mock import patch

from workbench import artifact_catalog, artifact_lineage, delivery_match as delivery, project_options
from workbench import artifact_mentions, delivery_selection as selection, mention_bindings, operation_access
from workbench.execution import ExecutionIntent
from workbench.gds_workflow import WorkflowRequest
from workbench.paths import ProjectError
from workbench.tests.gds_publication_fixture import link_brief, publish_brief, publish_draft
from workbench.tests.test_handoff_combination import DIRECTION, HandoffCombinationFixture, NAME


class DeliveryFixture(HandoffCombinationFixture):
    def setUp(self):
        super().setUp()
        self.store = self.store_for(self.opened)
        self.address = dict(name=NAME, project_id=self.opened["id"])
        self.root_id = self.catalog()[0]["version_id"]

    def catalog(self):
        return artifact_catalog.query(self.store, self.address, artifact_catalog.LIST_ROUTE)["artifacts"]

    def evaluate(self, pins=None, *, match=True, root=None):
        with self.index.project_observation(**self.address) as (db, project, path, _):
            return delivery.evaluate(db, self.store.scope, project, path, root or self.root_id, pins or {}, match=match)

    def ready(self):
        link_brief(self.store, self.source)
        self.selected("local01-check-gdd", "--operation-id", "rules")
        self.save_mechanics()
        self.save_pillars()

    def damage(self, group):
        with self.index.project_transaction(**self.address) as (db, _):
            self.assertEqual(1, db.execute("""DELETE FROM executor_gds_candidate
                WHERE task_id=(SELECT task_id FROM executor_parent_result WHERE result_id=?)
                AND artifact_name='EXPERIENCE.md'""", (group,)).rowcount)


class DeliveryTests(DeliveryFixture, unittest.TestCase):
    def test_only_complete_body_and_verified_process_not_pillar_adoption(self):
        self.ready()
        with patch.object(self.server.execution, "dispatch", side_effect=AssertionError):
            initial, _ = self.evaluate(match=False)
            self.assertFalse(initial["eligible"])
            view, snapshot = self.evaluate()
            self.assertTrue(view["eligible"], view["gaps"])
            self.assertEqual(set(view["pins"]), {"brief", "mechanics", "pillars"})
            self.assertEqual(snapshot["report"]["combination"]["pillars"]["dispositions"], [])
            self.assertEqual(view, self.evaluate(view["pins"], match=False)[0])
            (self.project / "assets/map.png").write_bytes(b"changed")
            stale, composition = self.evaluate(view["pins"])
            self.assertIsNone(composition)
            self.assertIn(("G1", "stale"), [(g["location"], g["actual"]) for g in stale["gaps"]])
            with self.assertRaises(ProjectError):
                delivery.require_eligible((stale, composition))

    def test_unselected_missing_pair_selected_damage_and_explicit_removal(self):
        self.ready()
        first = self.save_ux()
        second = self.save_ux("other-ux")
        view, _ = self.evaluate()
        self.assertTrue(view["eligible"], view["gaps"])
        self.assertNotIn("ux", view["pins"])
        choice = next(i for i in view["options"]["ux"] if i["id"] == first)
        pins = dict(view["pins"], ux=choice)
        self.assertTrue(self.evaluate(pins)[0]["eligible"])
        self.damage(first)
        broken, _ = self.evaluate(pins)
        self.assertFalse(broken["eligible"])
        self.assertEqual(broken["pins"], pins)
        self.assertEqual([i["id"] for i in broken["options"]["ux"]], [second])
        self.assertEqual(broken["gaps"][0]["files"], ["EXPERIENCE.md"])
        self.assertTrue(self.evaluate(view["pins"], match=False)[0]["eligible"])
        wrong = dict(choice, id=second)
        self.assertFalse(self.evaluate(dict(pins, ux=wrong))[0]["eligible"])

    def test_missing_direction_unique_then_ambiguous_and_pinned_pair(self):
        self.source = self.edit(self.gdd.removesuffix(DIRECTION))
        self.root_id = next(i["version_id"] for i in self.catalog() if i.get("design_id") == self.source["id"])
        self.ready()
        missing, _ = self.evaluate()
        self.assertFalse(missing["eligible"])
        self.assertEqual(set(missing["direction"].values()), {False})
        first = self.save_ux()
        chosen, _ = self.evaluate()
        self.assertTrue(chosen["eligible"], chosen["gaps"])
        self.assertEqual(chosen["pins"]["ux"]["id"], first)
        self.save_ux("more")
        multiple, _ = self.evaluate()
        self.assertIn(("ux", "ambiguous"), [(g["location"], g["actual"]) for g in multiple["gaps"]])
        stable, _ = self.evaluate(chosen["pins"])
        self.assertEqual(stable["combination_id"], chosen["combination_id"])

    def test_old_original_checks_do_not_supply_brief_and_enabled_story_or_missing_mechanics(self):
        self.selected("local01-check-gdd", "--operation-id", "legacy")
        self.save_mechanics()
        self.save_pillars()
        view, _ = self.evaluate()
        self.assertEqual([g["location"] for g in view["gaps"]], ["brief"])
        link_brief(self.store, self.source)
        view, _ = self.evaluate()
        self.assertTrue(view["eligible"], view["gaps"])
        project_options.request(self.index, dict(self.address, scope="narrative", action="reopen",
                                                 operation_id="enable", generation=0))
        story, _ = self.evaluate(view["pins"])
        self.assertEqual([g["location"] for g in story["gaps"]], ["narrative"])
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("DELETE FROM executor_mechanics")
        blocked, _ = self.evaluate(view["pins"])
        self.assertEqual({g["location"] for g in blocked["gaps"]}, {"narrative", "mechanics", "pillars"})
        self.assertEqual(blocked["pins"], view["pins"])

    def test_exact_reuse_and_no_sibling_descendants(self):
        self.ready()
        first = self.save_ux()
        self.index.set_executor(NAME, self.opened["id"], "codex")
        with patch("workbench.execution._now", return_value="2026-12-13T00:00:00+00:00"):
            for op in ("sibling-a", "sibling-b"):
                store = self.store
                req = WorkflowRequest("gds-gdd", "draft", None)
                task, _ = store.register(ExecutionIntent(op, "Create", self.source["revision"], None, req))
                task = store.transition(task, "running", session_id="fixture-" + op)
                publish_draft(store, task, (("gdd.md", self.gdd), ("epics.md", "# Epics"), ("decision-log.md", "# Log")))
        catalog = self.catalog()
        siblings = [i for i in catalog if i["native_name"] == "gdd.md" and i["publication"] == "current"]
        self.assertEqual(len(siblings), 2)
        self.assertEqual(siblings[0]["filename"], siblings[1]["filename"])
        for root in siblings:
            view, _ = self.evaluate(root=root["version_id"])
            self.assertEqual({i["version_id"] for i in view["files"]},
                             {i["version_id"] for i in catalog if i["result_id"] == root["result_id"]
                              or i["native_name"] == "brief.md"})
            self.assertNotIn(first, [i["id"] for i in view["options"]["ux"]])
            self.assertFalse(view["eligible"])
        self.assertEqual(self.evaluate(root="0"*64)[0]["files"], [])

    def test_later_parent_reuse_never_rewrites_manual_draft_inputs(self):
        from workbench import artifact_revisions

        self.ready()
        task, _ = self.store.register(ExecutionIntent("parent", "Create", self.source["revision"], None,
                                                       WorkflowRequest("gds-gdd", "draft", None)))
        task = self.store.transition(task, "running", session_id="fixture-parent")
        publish_draft(self.store, task, (("gdd.md", self.gdd), ("epics.md", "# Epics"), ("decision-log.md", "# Log")))
        root = next(i for i in self.catalog() if i["operation_id"] == "parent" and i["native_name"] == "gdd.md")
        child = artifact_revisions.save(self.store, dict(self.address, operation_id="edit-parent",
            markdown=self.gdd + "Updated", **artifact_revisions._ref(root)))["artifact"]["version_id"]
        first, _ = self.evaluate(root=child)
        self.assertEqual(len(first["options"]["brief"]), 1)
        publish_brief(self.store, self.source["revision"], "extra")
        extra = next(i for i in self.catalog() if i["operation_id"] == "extra")
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="reuse-after-edit", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(extra)))
        self.assertEqual(len(self.evaluate(root=root["version_id"])[0]["options"]["brief"]), 2)
        self.assertEqual(self.evaluate(root=child)[0], first)

    def test_ambiguous_briefs_do_not_displace_a_valid_choice(self):
        self.ready()
        view, _ = self.evaluate()
        publish_brief(self.store, self.source["revision"], "second")
        items = self.catalog()
        other = next(i for i in items if i["operation_id"] == "second")
        root = next(i for i in items if i["version_id"] == self.root_id)
        artifact_lineage.reuse(self.store, dict(self.address, operation_id="confirm-second", verified=True,
            target=artifact_lineage.reference(root), source=artifact_lineage.reference(other)))
        fresh, _ = self.evaluate()
        self.assertEqual(fresh["gaps"][0]["actual"], "ambiguous")
        self.assertEqual(self.evaluate(view["pins"])[0]["combination_id"], view["combination_id"])
        alternate = next(i for i in fresh["options"]["brief"] if i["id"] == other["version_id"])
        for statement in ("UPDATE artifact_reuse SET receipt='{}' WHERE source_id=?",
                          "DELETE FROM executor_gds_candidate WHERE candidate_id=?"):
            with self.index.project_transaction(**self.address) as (db, _):
                self.assertEqual(db.execute(statement, (alternate["id"],)).rowcount, 1)
            stable, _ = self.evaluate(view["pins"])
            self.assertEqual(stable["combination_id"], view["combination_id"])
            self.assertEqual(stable["options"]["brief"], [view["pins"]["brief"]])
            invalid, _ = self.evaluate(dict(view["pins"], brief=alternate))
            self.assertFalse(invalid["eligible"])
            self.assertEqual(invalid["pins"]["brief"], alternate)
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("UPDATE artifact_reuse SET receipt='{}' WHERE source_id=?", (view["pins"]["brief"]["id"],))
        broken, _ = self.evaluate(view["pins"])
        self.assertFalse(broken["eligible"])
        self.assertEqual(broken["pins"], view["pins"])


class DeliveryServiceTests(DeliveryFixture, unittest.TestCase):
    def get(self):
        return self.instance.request("POST", selection.READ, self.address)

    def change(self, generation, action, **fields):
        body = dict(self.address, generation=generation, action=action, operation_id="edit-" + str(generation), **fields)
        return self.instance.request("POST", selection.CHANGE, body)

    def test_preparation_pins_only_ready_branch_once_without_review(self):
        self.assertEqual(self.get()["roots"][0]["pending_stage"], "brief")
        link_brief(self.store, self.source)
        self.assertEqual(self.get()["roots"][0]["pending_stage"], "mechanics")
        with self.assertRaises(ProjectError):
            self.change(0, "prepare", version_id=self.root_id)
        self.selected("local01-check-gdd", "--operation-id", "rules")
        self.save_mechanics()
        self.save_pillars()
        with patch.object(self.server.execution, "_schedule", side_effect=AssertionError):
            start = self.get()
            self.assertEqual(start["generation"], 0)
            self.assertIsNone(start["roots"][0]["pending_stage"])
            prepared = self.change(0, "prepare", version_id=self.root_id)
            self.assertTrue(prepared["eligible"], prepared["gaps"])
            self.assertEqual(set(prepared["pins"]), {"brief", "mechanics", "pillars"})
            self.assertEqual(prepared["generation"], 1)
            self.assertFalse(prepared["preflight"].get("review_id"))
            self.assertFalse(prepared["owner"]["can_confirm"])
            self.assertEqual(prepared, self.change(0, "prepare", version_id=self.root_id))

    def test_replay_stale_window_recovery_and_no_legacy_clearance(self):
        self.ready()
        project = self.cli("create", "Tower")["project"]
        start = self.get()
        self.assertEqual(start["generation"], 0)
        self.assertEqual(start["roots"][0]["version_id"], self.root_id)
        first = self.change(0, "root", version_id=self.root_id)
        self.assertEqual(first["roots"], [])
        self.assertFalse(first["eligible"])
        complete = self.change(1, "match")
        self.assertTrue(complete["eligible"], complete["gaps"])
        self.assertEqual(complete, self.change(1, "match"))
        with self.index.project_observation(**self.address) as (db, row, path, _):
            self.assertTrue(selection.require_current(db, self.store.scope, row, path, 2, complete["combination_id"]))
        request = dict(self.address, generation=1, action="match", operation_id="late")
        for body, reason in ((request, "delivery_changed"), (dict(request, generation=2, members=[]), "invalid_request"),
                             (dict(request, generation=2, operation_id="edit-1"), "operation_conflict"),
                             (dict(request, generation=2, project_id=project["id"]), "project_changed")):
            with self.assertRaises(ProjectError) as caught:
                self.instance.request("POST", selection.CHANGE, body)
            self.assertEqual(caught.exception.code, reason)
        left = self.change(2, "directory")
        self.assertIsNone(left["root_id"])
        replay = self.change(1, "match")
        self.assertEqual((replay["root_id"], replay["generation"], replay["applied_generation"]), (None, 3, 2))
        reopened = self.change(3, "root", version_id=self.root_id)
        self.assertEqual(reopened["combination_id"], complete["combination_id"])
        with self.index.project_observation(**self.address) as (db, row, path, _):
            with self.assertRaises(ProjectError) as old:
                selection.require_current(db, self.store.scope, row, path, 2, complete["combination_id"])
            self.assertEqual(old.exception.code, "delivery_changed")
        pins = reopened["pins"]
        report = self.selected("review", "--mechanics-result-id", pins["mechanics"]["id"],
                               "--pillar-result-id", pins["pillars"]["id"], "--mechanic-id", "flip")
        self.assertTrue(report["combination"]["ready_for_review"])
        result = self.selected("prepare-review", "--project-id", self.opened["id"], "--review-id", report["review_id"],
                               "--base-revision", str(report["project_revision"]),
                               "--mechanics-result-id", pins["mechanics"]["id"],
                               "--pillar-result-id", pins["pillars"]["id"], "--mechanic-id", "flip", expected_exit=1)
        self.assertEqual(result["error"]["code"], "delivery_preflight_required")

    def test_observer_and_invalid_choice_cannot_write_and_missing_selection_is_retained(self):
        self.ready()
        group = self.save_ux()
        self.change(0, "root", version_id=self.root_id)
        self.change(1, "match")
        with self.assertRaises(ProjectError) as caught:
            self.change(2, "select", kind="ux", id="0"*64)
        self.assertEqual(caught.exception.code, "delivery_changed")
        accepted = self.change(2, "select", kind="ux", id=group)
        self.damage(group)
        stale = self.change(3, "match")
        self.assertFalse(stale["eligible"])
        self.assertEqual(stale["pins"], accepted["pins"])
        self.server.rounds.enter(self.server.rounds.epoch, "b"*64)
        observer = self.server.rounds.enter(self.server.rounds.epoch, "f"*64)
        token = operation_access._current.set(observer)
        try:
            with self.assertRaises(ProjectError) as blocked:
                selection.request(self.store, selection.CHANGE, dict(self.address, generation=4, action="clear",
                                                                     kind="ux", operation_id="blocked"))
            self.assertEqual(blocked.exception.code, "observer_only")
            with self.index.project_observation(**self.address) as (db, row, path, _):
                view = selection.observed(db, self.store.scope, row, path)
                self.assertNotIn("options", view)
                self.assertNotIn("pins", view)
                self.assertFalse(view["eligible"])
        finally:
            operation_access._current.reset(token)
        self.assertEqual(self.get()["generation"], 4)
        self.assertTrue(self.change(4, "clear", kind="ux")["eligible"])

    def test_second_window_leaving_delivery_cannot_widen_an_old_menu_or_send(self):
        self.ready()
        self.change(0, "root", version_id=self.root_id)
        original = self.change(1, "match")
        self.change(2, "directory")
        menu = dict(self.address, thread_id="", child=None, checkpoint=None, text="", slot="chat", pins={},
                    delivery_generation=original["generation"])
        with self.assertRaises(ProjectError) as changed:
            self.instance.request("POST", artifact_mentions.ROUTE, menu)
        self.assertEqual(changed.exception.code, "artifact_changed")
        pin = {k: original["root"][k] for k in ("version_id", "sha256")}
        with self.index.project_transaction(**self.address) as (db, _):
            with self.assertRaises(ProjectError) as refused:
                mention_bindings.bind(db, self.store.scope, dict(mentions=[pin], delivery_generation=2),
                                      dict(versions=[pin["version_id"]]), "old-tab", "chat", "Discuss")
            self.assertEqual(refused.exception.code, "artifact_changed")
            self.assertFalse(mention_bindings.receipt(db, self.store.scope, "old-tab"))
        self.assertIsNone(self.get()["root_id"])

    def test_mentions_recheck_server_scope_and_cannot_adopt(self):
        self.ready()
        self.save_ux()
        publish_brief(self.store, self.source["revision"], "unused")
        unused = next(i for i in self.catalog() if i["operation_id"] == "unused")
        self.change(0, "root", version_id=self.root_id)
        self.change(1, "match")
        before = self.get()
        options = self.instance.request("POST", artifact_mentions.ROUTE,
            dict(self.address, thread_id="", child=None, checkpoint=None, text="", slot="chat", pins={}))
        self.assertEqual({i["version_id"] for i in options["artifacts"]}, {i["version_id"] for i in before["files"]})
        chosen = next(i for i in before["files"] if i["native_name"] == "EXPERIENCE.md")
        def bind(db, reference):
            draft = dict(versions=[reference["version_id"]])
            guard = dict(mentions=[{k: reference[k] for k in ("version_id", "sha256")}])
            mention_bindings.bind(db, self.store.scope, guard, draft, "quoted", "chat", "Please discuss")
        with self.index.project_transaction(**self.address) as (db, _):
            with self.assertRaises(ProjectError) as blocked:
                bind(db, unused)
            self.assertEqual(blocked.exception.code, "artifact_changed")
            bind(db, chosen)
        self.assertEqual(before, self.get())
        self.change(2, "directory")
        with self.index.project_observation(**self.address) as (db, row, *_):
            with self.assertRaises(ProjectError):
                mention_bindings.content(db, self.store.scope, row, "quoted")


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
