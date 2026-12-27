"""Late native results cannot displace the edition accepted by the creator (ADR-0055)."""

import json

from workbench import brief_progress, project_chat
from workbench.paths import ProjectError
from workbench.tests import test_artifact_catalog as fixture, test_working_versions as versions
from workbench.tests.test_guide_brief import DATA, envelope


class GenerationHeads(fixture.CatalogFixture):
    def setUp(self):
        super().setUp()
        self.start(ready=True)

    seed = versions.WorkingVersions.seed
    source = versions.WorkingVersions.source
    version = versions.WorkingVersions.version
    create = versions.WorkingVersions.create
    edit = versions.WorkingVersions.edit

    def exercise(self, *, brief=False, existing=False, edit=None, generic=False):
        origin = self.seed(gdd=existing)
        thread = self.create("copy", self.source(origin))
        initial = self.source(thread)
        selected = {"replace_brief": initial["brief"]} if brief else {"brief": initial["brief"]}
        if existing:
            selected["replace_gdd"] = initial["gdd"]

        def send(selection):
            return self.request(project_chat.SEND_ROUTE, thread_id=thread, operation_id="regenerate",
                                base_revision=0, kind="design", **({} if generic else {"design_selection": selection}),
                                text="Design a puzzle game" if generic else "Create a game brief" if brief else "Create GDD")["turn"]

        if existing or brief:
            key = "replace_gdd" if existing else "replace_brief"
            with self.assertRaises(ProjectError):
                send({**selected, key: "0"*64})
            if existing:
                with self.assertRaises(ProjectError):
                    send({"brief": initial["brief"]})
            self.assertEqual(self.request(project_chat.HISTORY_ROUTE, thread_id=thread)["turns"], [])

        edited = []
        def respond(work, _):
            work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
            work.before_send(running=True)
            if work.design_flow:
                return {"text": json.dumps(dict(project_id=self.harbor["id"], base_revision=0,
                                                workflow_id=brief_progress.ID if brief else "gds-gdd",
                                                mode="create" if brief else "draft", source_id=""))}
            if brief and work.prompt != "accept":
                return {"text": envelope(brief_progress.REVIEW, DATA)}
            if edit:
                current = self.original({"version_id": initial[edit]})
                edited.append(self.edit(thread, current, "manual", current["markdown"]+"\nNew manual edit"))
            if brief:
                return {"text": envelope(brief_progress.REVIEW, DATA, "", state="completed", stage_output="")}
            return fixture.gds.native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)

        self.api.adapters = {"opencode": respond}
        self.wait(self.api, send(selected)["task"], "completed")
        child = send(selected)["activity"]
        if brief:
            pending = self.wait(self.api, child, "awaiting_answer")
            child = fixture.gds.GDSExecutionTests.resume(self, self.api, pending, "approve", "accept")
        self.wait(self.api, child, "completed")
        current = self.source(thread)
        published = next(row for row in self.items() if row["task_id"] == child["task_id"]
                         and row["native_name"] in ("brief.md", "gdd.md") and row["publication"] != "manual")
        if edit:
            self.assertEqual(current, {**initial, edit: edited[0]["version_id"]})
            self.assertEqual(published["publication"], "late")
        else:
            self.assertNotEqual(initial["gdd"], current["gdd"])
            self.assertEqual(published["version_id"], current["gdd"])
            if existing:
                from workbench.delivery_inheritance import prior
                items = {i["version_id"]: i for i in self.items()}
                previous = [i["version_id"] for i in prior(items, items[current["gdd"]])]
                self.assertIn(initial["gdd"], previous)
                self.assertNotIn(self.source(origin)["gdd"], previous)

    def test_edited_brief_is_not_locked_by_late_gdd(self):
        self.exercise(edit="brief")

    def test_model_routed_gdd_does_not_lock_a_later_brief(self):
        self.exercise(edit="brief", generic=True)

    def test_new_brief_does_not_replace_a_manual_edit(self):
        self.exercise(brief=True, edit="brief")

    def test_confirmed_regeneration_does_not_replace_a_manual_edit(self):
        self.exercise(existing=True, edit="gdd")

    def test_confirmed_regeneration_updates_the_unchanged_head(self):
        self.exercise(existing=True)
