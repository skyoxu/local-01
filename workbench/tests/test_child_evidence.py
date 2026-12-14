"""Check main questions against a real saved child, without forwarding drafts (AD-8, ADR-0031)."""

import json
import unittest

from workbench.child_evidence import select
from workbench.tests import test_artifact_chat_context as references


class QuestionTests(unittest.TestCase):
    fixture = references.ChildReferenceTests
    setUp, service, post, project = fixture.setUp, fixture.service, fixture.post, fixture.project
    send, finished, design = fixture.send, fixture.finished, fixture.design

    def adapter(self, work, directory):
        answer = self.fixture.adapter(self, work, directory)
        if work.workflow:
            data = json.loads(answer["text"])
            data["artifacts"][0]["markdown"] = (
                "# Tide clock\nUnrelated schedule.\n" + ("Harbor decoration. " * 240)
                + "\nThe lockout is 42 seconds. Secret adjacent note.\n"
                + "The lockout token=private.\n" + "\u6f6e\u6c50\u5468\u671f\u4e3a 19 \u79d2\u3002")
            return {"text": json.dumps(data)}
        return answer

    def test_specific_question_scans_past_the_prefix_and_does_not_guess(self):
        self.prompts = {}
        with self.service(self.adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            self.design("original", "main")
            previous = "original"
            for key, text, expected in (
                ("ask", "What is the lockout?", "The lockout is 42 seconds."),
                ("askzh", "\u7814\u7a76\u62a5\u544a\u4e2d\u7684\u6f6e\u6c50\u5468\u671f\u662f\u591a\u5c11\uff1f",
                 "\u6f6e\u6c50\u5468\u671f\u4e3a 19 \u79d2\u3002"),
                ("unrelated", "What is the altitude?", None),
                ("status", "What is the status?", None),
            ):
                self.send(self.api, self.owner, key, text, self.thread, main=True,
                          previous_operation=previous, skill_reference="original")
                self.assertEqual(self.finished(self.api, self.owner, key)["reply"], "Scoped reply.")
                previous = key
                evidence = self.prompts[key]["requested_child_context"]
                self.assertNotIn("title", evidence)
                self.assertNotIn("original tide clock", str(evidence))
                self.assertNotIn("private", str(evidence))
                self.assertNotIn("decoration", str(evidence))
                if expected:
                    self.assertEqual(evidence["artifacts"][0]["excerpt"], expected)
                else:
                    self.assertNotIn("artifacts", evidence)
                    self.assertTrue(evidence["status_only" if key == "status" else "evidence_missing"])

    def test_main_prompt_excludes_running_tool_metadata_and_unfinished_output(self):
        from workbench.chat_inputs import main_result
        private = dict(step="internal-step", tool_call="search", session_id="session", operation_id="op",
                       draft_excerpt="unfinished", artifacts=[{"id": "private", "excerpt": "not ready"}])
        self.assertEqual(main_result(dict(private, status="running", kind="research")),
                         {"status": "running", "kind": "research"})
        result = main_result(dict(private, status="completed", citations=["https://example.org/result"]))
        self.assertEqual(result, {"status": "completed", "artifacts": [{"excerpt": "not ready"}],
                                  "citations": ["https://example.org/result"]})

    def test_title_keywords_design_and_empty_queries_never_fall_back_to_the_first_sentence(self):
        rows = [{"candidate_id": "id", "artifact_name": "brief.md",
                 "markdown": "# Lockout\nIrrelevant schedule. Private lockout notes. Lockout lasts 13 seconds."}]
        for design in (False, True):
            for question in ("What is the lockout?", "Use the lockout."):
                evidence = select(rows, [], question, "Lockout", design=design)
                self.assertEqual(evidence["artifacts"][0]["excerpt"], "Lockout lasts 13 seconds.")
            for question in ("?", "What are the results?", "What is the altitude?", "Use the lockout altitude.",
                             "Summarize it.", "What is the lock?"):
                self.assertEqual(select(rows, [], question, "Lockout", design=design), {"evidence_missing": True})
            self.assertEqual(select(rows, [], "Lockout status?", "Lockout", design=design), {"status_only": True})

    def test_citations_and_other_files_are_scoped_to_the_match(self):
        urls = ["https://example.com/one", "https://example.com/two"]
        rows = [{"candidate_id": i, "artifact_name": "file-" + str(i), "markdown": name + " " + urls[i]}
                for i, name in enumerate(("Harbor", "Lockout"))]
        result = select(rows, urls, "What is the lockout?", "Tide clock")
        self.assertEqual(result["citations"], urls[1:])
        self.assertEqual([entry["id"] for entry in result["artifacts"]], [1])

    def test_citations_match_exact_markdown_destinations_and_bare_url_boundaries(self):
        short = "https://example.com/item/1"
        long = short + "0"
        punctuated = short + "."
        for body, expected in (("Harbor " + long + ".", long),
                               ("Harbor [source](" + long + ").", long),
                               ("Harbor [source](" + punctuated + ").", punctuated),
                               ("Harbor " + short + ", confirmed.", short)):
            row = {"candidate_id": "id", "artifact_name": "report.md", "markdown": body}
            result = select([row], [short, long, punctuated], "What is the harbor?", "Tide clock")
            self.assertEqual(result["citations"], [expected])
            self.assertEqual(result["artifacts"][0]["excerpt"], body)

    def test_legacy_long_chat_and_design_snapshots_require_original_evidence_and_project_only_the_match(self):
        from contextlib import closing
        import sqlite3
        from workbench import project_chat_context as context
        from workbench.projects import DATABASE

        self.prompts = {}
        with self.service(self.adapter) as self.api:
            self.owner = self.project(self.api, "Harbor")
            self.send(self.api, self.owner, "main", "A harbor", main=True)
            self.thread = self.finished(self.api, self.owner, "main")["thread_id"]
            _, child = self.design("private", "main")
            for op, prior, kind in (("question", "private", "chat"), ("forward", "question", "design")):
                self.send(self.api, self.owner, op, "What is the lockout?", self.thread, main=True,
                          previous_operation=prior, kind=kind, skill_reference="private")
                turn = self.finished(self.api, self.owner, op)
                self.assertEqual(turn["task"]["status"], "completed")
            parent = turn["task"]["task_id"]
            scope = self.workspace.id, self.owner["project_id"]
            path = self.root / "gdd-projects" / "Harbor" / DATABASE
        with closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            choice, = context._choices(db, scope, self.thread, "private", 1)
            legacy = context._reference_context(db, scope, choice)
            self.assertEqual(legacy["title"], "private tide clock")
            self.assertEqual(len(legacy["artifacts"][0]["excerpt"]), 3200)
            self.assertTrue(legacy["artifacts"][0]["truncated"])
            db.execute("UPDATE project_chat_reference SET snapshot=?", (json.dumps(legacy),))
            update = ("UPDATE project_chat_design_context SET context=json_set(context,"
                      "'$.creator_selected_child_context',json(?)) WHERE main_task_id=?")
            db.execute(update, (json.dumps(legacy), parent))
            db.commit()

            def read():
                return (context.saved_reference(db, scope, "question"),
                        context.read(db, scope, parent).get("creator_selected_child_context"))

            for evidence in read():
                self.assertEqual(evidence["artifacts"][0]["excerpt"], "The lockout is 42 seconds.")
                self.assertNotIn("private", str(evidence.get("title", "")))
                self.assertNotIn("decoration", str(evidence))
            for forged in ({**legacy, "title": "other"}, {**legacy, "citations": ["forged"]},
                           {**legacy, "artifacts": [{**legacy["artifacts"][0], "excerpt": "other"}]}):
                db.execute(update, (json.dumps(forged), parent))
                self.assertIsNone(read()[1])
                db.execute("UPDATE project_chat_reference SET snapshot=?", (json.dumps(forged),))
                self.assertEqual(read(), (None, None))
                db.rollback()
            db.execute("UPDATE executor_gds_candidate SET markdown='changed' WHERE task_id=?", (child,))
            self.assertEqual(read(), (None, None))


    def test_title_qualifying_a_fact_cannot_be_dropped_as_a_task_label(self):
        row = {"candidate_id": "id", "artifact_name": "brief.md",
               "markdown": "Harbor decoration. The altitude of the mountain is 2 km. Lockout lasts 13 seconds."}
        for design in (True, False):
            for query in ("What is the harbor altitude?", "Use harbor altitude."):
                self.assertEqual(select([row], [], query, "Harbor", design=design), {"evidence_missing": True})
                valid = {**row, "markdown": row["markdown"] + " Harbor altitude is 5 m."}
                evidence = select([valid], [], query, "Harbor", design=design)
                self.assertEqual(evidence["artifacts"][0]["excerpt"], "Harbor altitude is 5 m.")
            evidence = select([row], [], "In the Harbor report, what is the lockout?", "Harbor", design=design)
            self.assertEqual(evidence["artifacts"][0]["excerpt"], "Lockout lasts 13 seconds.")

    def test_partial_topic_match_is_not_evidence_and_game_state_is_not_task_progress(self):
        rows = [{"candidate_id": "id", "artifact_name": "brief.md", "markdown":
                 "Harbor decoration. The altitude of the mountain is 2 km. 角色中毒状态持续到清除。角色中毒状态持续 7 秒。"}]
        for design in (False, True):
            for question in ("What is the harbor altitude?", "Use harbor altitude."):
                self.assertEqual(select(rows, [], question, "Tide clock", design=design), {"evidence_missing": True})
            evidence = select(rows, [], "角色中毒状态持续多少秒？", "Tide clock", design=design)
            self.assertEqual(evidence["artifacts"][0]["excerpt"], "角色中毒状态持续 7 秒。")
            for question in ("任务的状态如何？", "研究进度？", "当前状态？", "What is the task status?"):
                self.assertEqual(select(rows, [], question, "Tide clock", design=design), {"status_only": True})

    def test_only_task_progress_suppresses_facts_about_game_states(self):
        fact = "中毒状态可用解毒剂解除。"
        row = {"candidate_id": "id", "artifact_name": "brief.md",
               "markdown": "任务已完成。睡眠状态可用闹钟解除。" + fact}
        for question in ("中毒状态如何解除？", "研究报告中的中毒状态如何解除？"):
            evidence = select([row], [], question, "Tide clock")
            self.assertEqual(evidence["artifacts"][0]["excerpt"], fact)
        self.assertEqual(select([row], [], "混乱状态如何解除？", "Tide clock"), {"evidence_missing": True})
        for question in ("Tide clock status?", "What is the current progress?", "研究任务的进度如何？", "完成了吗？"):
            self.assertEqual(select([row], [], question, "Tide clock"), {"status_only": True})

    def test_numbered_or_lettered_subjects_cannot_borrow_a_different_subjects_fact(self):
        row = {"candidate_id": "id", "artifact_name": "brief.md"}
        for question, wrong, right in (
            ("What is the Harbor 2 altitude?", "Harbor 1 altitude is 2 m.", "Harbor 2 altitude is 8 m."),
            ("What is the Harbor 1 altitude?", "Harbor 10 altitude is 1 m.", "Harbor 1 altitude is 9 m."),
            ("What is the Harbor B altitude?", "Harbor A altitude is B.", "Harbor B altitude is 9 m."),
            ("What is the Harbor A altitude?", "Harbor B altitude is a mystery.", "Harbor A altitude is 8 m."),
            ("狼的速度是多少？", "熊的速度是每秒三米。", "狼的速度是每秒五米。"),
            ("港口二的海拔是多少？", "港口二十的海拔为二米。", "港口二的海拔为八米。"),
            ("港口 二 的海拔是多少？", "港口 一 的海拔为二米。", "港口 二 的海拔为八米。"),
            ("港口A的海拔是多少？", "港口B的海拔为二米。", "港口A的海拔为八米。"),
            ("港口2的海拔是多少？", "港口1的海拔为2米。", "港口2的海拔为8米。"),
            ("港口 2 的海拔是多少？", "港口 1 的海拔为 2 米。", "港口 2 的海拔为 8 米。"),
        ):
            with self.subTest(question=question):
                self.assertEqual(select([{**row, "markdown": wrong}], [], question, "Harbor"), {"evidence_missing": True})
                answer = select([{**row, "markdown": wrong + " " + right}], [], question, "Harbor")
                self.assertEqual(answer["artifacts"][0]["excerpt"], right)
        for question in ("What is a harbor?", "A harbor?", "How do I design a harbor?"):
            evidence = select([{**row, "markdown": "Harbor details."}], [], question, "Tide clock")
            self.assertEqual(evidence["artifacts"][0]["excerpt"], "Harbor details.")
