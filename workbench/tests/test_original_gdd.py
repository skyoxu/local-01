"""AD-6/8, ADR-0031. Raw GDD analysis is never inferred from the file or borrowed from a sibling."""

from base64 import b64encode
import unittest

from workbench import original_gdd
from workbench.paths import ProjectError
from workbench.tests import test_project_chat as chat


class OriginalGDDTests(unittest.TestCase):
    fixture = chat.ProjectChatTests
    setUp, service, project, post, send, finished = (fixture.setUp, fixture.service, fixture.project,
                                                    fixture.post, fixture.send, fixture.finished)

    def test_only_an_explicit_same_thread_analysis_may_seed_a_brief(self):
        prompts = []

        def adapter(work, _):
            work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
            work.before_send(running=True)
            prompts.append(work.model_prompt)
            return {"text": "Only this turn owns its result."}

        with self.service(adapter) as api:
            a = self.project(api, "Aqua")
            b = self.project(api, "Other")
            file = dict(filename="notes.txt", content_base64=b64encode(original_gdd.COMMAND.encode()).decode())
            self.send(api, a, "normal", "Discuss", attachment=file, main=True)
            first = self.finished(api, a, "normal")
            self.assertNotIn("original_gdd", prompts[0])
            self.send(api, a, "explicit", original_gdd.COMMAND, attachment=file, main=True,
                      thread=first["thread_id"], previous_operation="normal")
            result = self.finished(api, a, "explicit")
            self.assertIn("original_gdd", prompts[1])
            self.assertTrue(result["reply"])
            for project, thread, source, text in (
                    (b, None, "explicit", "创建简报"), (a, None, "explicit", "创建简报"),
                    (a, first["thread_id"], "normal", "创建简报"), (a, first["thread_id"], "explicit", "生成 GDD")):
                with self.subTest(source=source, text=text), self.assertRaises(ProjectError) as caught:
                    self.send(api, project, "bad-binding", text, thread=thread, main=bool(thread), kind="design",
                              previous_operation="explicit" if thread else None, design_selection={"original_gdd":source})
                self.assertIn(caught.exception.code, {"artifact_unavailable", "design_target_required"})
            self.assertEqual(len(prompts), 2)
