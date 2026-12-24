"""ADR-0055. Retain standalone imports without allowing Studio to adopt orphan files."""

from unittest.mock import patch

from workbench import artifact_revisions, operation_access, project_chat
from workbench.paths import ProjectError
from workbench.tests.test_artifact_catalog import CatalogFixture


class StandaloneInputs(CatalogFixture):
    def test_only_non_browser_legacy_project_reads_unassigned_inputs(self):
        self.start(ready=True)
        self.release("brief")
        self.release("draft", "gds-gdd")
        brief, = (i for i in self.items() if i["native_name"] == "brief.md")

        def guide(**fields):
            return self.request(project_chat.HISTORY_ROUTE, **fields)["guide_inputs"]

        initial = guide()
        self.assertEqual(len(initial["drafts"]), 1)
        self.assertTrue(initial["drafts"][0]["brief_verified"])
        self.assertEqual([i["version_id"] for i in initial["briefs"]], [brief["version_id"]])
        with patch.object(operation_access, "browser_action", return_value=True):
            self.assertEqual(guide()["briefs"], [])
            self.assertEqual(guide()["drafts"], [])
            with self.assertRaises(ProjectError) as rejected:
                self.request(project_chat.SEND_ROUTE, kind="design", operation_id="adopt",
                             text="Create GDD", base_revision=0, thread_id=None,
                             design_selection={"brief": brief["version_id"]})
            self.assertEqual(rejected.exception.code, "gdd_brief_changed")
        opened = self.request(artifact_revisions.ROUTE, operation_id="new", title="", action="create", source=None)
        for fields in ({}, {"thread_id": opened["thread_id"]}):
            self.assertEqual(guide(**fields)["drafts"], [])
            self.assertEqual(guide(**fields)["briefs"], [])
        self.assertEqual(len(self.calls), 2)
