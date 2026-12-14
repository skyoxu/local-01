"""AD-6/9/12, ADR-0031/35. Adopted notes are inputs only to their own narrative."""

import unittest

from workbench import artifact_mentions, artifact_revisions, project_options, mention_bindings
from workbench.tests import test_guided_grill as grill


class NarrativeRevision(unittest.TestCase):
    def test_adopted_text_is_bound_to_one_story_and_retains_original(self):
        case = grill.GuidedGrill("test_two_instances_accept_and_decline_each_stage")
        self.addCleanup(case.doCleanups)
        case.setUp()
        project_options.request(case.index, dict(case.scope(case.harbor), scope="narrative", generation=0,
                                                 action="reopen", operation_id="enable"))
        case.release("brief")
        first, = case.items()
        for name in ("left", "right"):
            case.release(name, "gds-gdd", brief_version=first["version_id"])
        roots = {i["operation_id"]: i for i in case.items() if i["native_name"] == "gdd.md"}
        source = roots["left"]["design_id"]
        case.story("story", source)
        plot = next(i for i in case.items() if i["native_name"] == "narrative-design.md")
        other = case.request(artifact_revisions.ROUTE, operation_id="manual", markdown="Unrelated.",
                             **artifact_revisions._ref(plot))["artifact"]
        state = case.ask(case.begin(plot["task_id"]))
        q = state["asked"][0]["id"]
        state = case.act(state, "answer", question_id=q, answer="Keep the gates locked.")
        cited = case.act(state, "adopt", question_id=q, version_id=plot["version_id"])["adoption"]["revision"]
        version = cited["version_id"]
        self.assertEqual(case.original(plot)["markdown"], "Choose a different ending.")
        self.assertEqual(next(i for i in case.items() if i["version_id"] == version)["status"], "draft")

        def options(name, text="创建叙事"):
            response = case.request(artifact_mentions.ROUTE, slot="design", thread_id="", text=text,
                                    pins={"draft": roots[name]["version_id"]}, child=None, checkpoint=None)
            return {i["version_id"] for i in response["artifacts"]}

        self.assertNotIn(other["version_id"], options("left"))
        self.assertNotIn(version, options("right"))
        self.assertNotIn(version, options("left", "创建交互设计"))
        self.assertIn(version, options("left"))
        with case.index.project_observation(**case.scope(case.harbor)) as (db, project, _, project_id):
            use = ("gds-create-narrative", source, None)
            data, = mention_bindings._read(db, (case.workspace.id, project_id), project, use,
                                           [dict(version_id=version, sha256=cited["sha256"])])
            self.assertIn("Keep the gates locked.", data["text"])
