"""ADR-0055. Stage invitations bind a specific publication, not its inherited task ID."""

from workbench import interviews
from workbench.paths import ProjectError
from workbench.tests import test_working_versions as editions


class EditionInterviews(editions.CatalogFixture):
    create = editions.WorkingVersions.create
    edit = editions.WorkingVersions.edit
    seed = editions.WorkingVersions.seed
    source = editions.WorkingVersions.source
    version = editions.WorkingVersions.version

    def setUp(self):
        super().setUp()
        self.index.workspace_id = self.workspace.id
        self.start(ready=True)

    def stage(self, task, **fields):
        return interviews.request(self.index, dict(self.scope(self.harbor), stage_task=task, **fields))

    def test_brief_publication(self):
        self.check_edition("brief")

    def test_gdd_publication(self):
        self.check_edition("gdd")

    def test_active_thread_can_generate_a_question_on_the_verified_publication(self):
        from workbench.tests.dialogue_fixture import response

        owner = self.seed()
        initial = self.original({"version_id": self.source(owner)["gdd"]})
        task = initial["task_id"]
        offer = self.stage(task, thread_id=owner)
        active = self.stage(task, thread_id=owner, action="accept", version_id=initial["version_id"],
                            interview_id=offer["id"], revision=offer["project_revision"], version=0,
                            operation_id="accept")

        def synthetic(work, _):
            self.calls.append(work.task["task_id"])
            work.transition("running", session_id="synthetic-" + work.task["task_id"])
            return response(work)

        self.api.adapters["opencode"] = synthetic
        queued = self.request(interviews.NEXT_ROUTE, thread_id=owner, operation_id="ask",
                              interview_id=active["id"], base_revision=active["project_revision"],
                              version=active["version"])
        self.wait(self.api, queued, "completed")
        current = self.stage(task, thread_id=owner)
        self.assertEqual(current["source"]["version_id"], initial["version_id"])
        self.assertEqual(len(current["asked"]), 1)
        self.assertEqual(len(self.calls), 3)

    def check_edition(self, kind):
        owner = self.seed(gdd=kind == "gdd")
        source = self.source(owner)
        other = self.create("copy", source)
        initial = self.original({"version_id": source[kind]})
        task = initial["task_id"]
        offer = self.stage(task, thread_id=owner)
        self.assertEqual(offer["offer"]["materials"][0]["version_id"], initial["version_id"])
        fields = dict(version_id=initial["version_id"], interview_id=offer["id"], action="accept",
                      operation_id="accept", version=0, revision=offer["project_revision"])
        calls = list(self.calls)
        for invalid in ({}, {"thread_id": None}, {"thread_id": other}):
            with self.assertRaises(ProjectError):
                self.stage(task, **invalid, **fields)
        accepted = self.stage(task, thread_id=owner, **fields)
        self.assertEqual(accepted["status"], "active")
        self.assertEqual(accepted, self.stage(task, thread_id=owner, **fields))
        with self.assertRaises(ProjectError):
            self.stage(task, thread_id=other, **fields)
        follow = dict(interview_id=offer["id"], base_revision=offer["project_revision"], version=accepted["version"])
        for invalid in ({}, {"thread_id": other}):
            with self.assertRaises(ProjectError):
                self.request(interviews.NEXT_ROUTE, operation_id="wrong", **invalid, **follow)
        updated = self.edit(owner, initial, "edit", initial["markdown"] + " New rule.")
        self.assertEqual(updated["task_id"], task)
        self.assertNotEqual(updated["version_id"], initial["version_id"])
        with self.assertRaises(ProjectError):
            self.stage(task, thread_id=owner)
        with self.assertRaises(ProjectError) as stale:
            self.stage(task, thread_id=owner, action="pause", operation_id="old", interview_id=accepted["id"],
                       version=accepted["version"], revision=accepted["project_revision"])
        self.assertEqual(stale.exception.code, "interview_source_changed")
        with self.assertRaises(ProjectError) as next_question:
            self.request(interviews.NEXT_ROUTE, operation_id="stale", thread_id=owner, **follow)
        self.assertEqual(next_question.exception.code, "interview_source_changed")
        self.assertEqual(self.calls, calls)
