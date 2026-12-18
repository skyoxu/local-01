"""Verify native search policy independently from research reply display (AD-4, ADR-0040)."""

from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from workbench.codex_native import Transcript
from workbench.codex_skill_scope import cached_search_allowed
from workbench.execution_runtime import ExecutionRuntime
from workbench.gds_registry import GDSRegistry
from workbench.gds_research import RESEARCH_ID, cited_context_urls, reusable_sources, validate_stage_draft
from workbench.gds_stage_sequence import approved_transition, native_steps
from workbench.gds_workflow import WorkflowRequest, WorkflowRun, checkpoint
from workbench.native import NativeOutcome
from workbench.paths import ProjectError


class ResearchTests(unittest.TestCase):
    TECHNICAL = ("## Game Technical Trends and Innovation", "### Game Engine Landscape", "### Rendering and Graphics Technology",
                 "### AI in Game Development", "### Platform-Specific Technology", "### Online and Multiplayer Technology",
                 "### Future Outlook", "### Implementation Opportunities", "### Challenges and Risks", "## Recommendations",
                 "### Technology Adoption Strategy", "### Innovation Roadmap", "### Risk Mitigation")
    def test_native_observations_stay_separate_from_model_links(self):
        allowed = "https://example.com/puzzle"
        record = {"type": "item.completed", "item": {"type": "web_search", "results": [
            {"type": "text_result", "ref_id": "turn0search0", "url": allowed, "snippet": "Private raw detail"},
            {"type": "text_result", "ref_id": "turn0search1", "url": "http://example.com/unsafe"},
        ]}}
        transcript = Transcript(research_urls=set())
        transcript.consume(SimpleNamespace(), json.dumps(record))
        self.assertEqual(transcript.research_urls, {allowed})
        with self.assertRaises(NativeOutcome):
            Transcript().consume(SimpleNamespace(), json.dumps(record))
        with self.assertRaises(ProjectError):
            WorkflowRequest.parse("gds-domain-research", "create", "a" * 64)

    def test_percent_encoded_native_urls_keep_their_exact_spelling(self):
        encoded = "https://example.com/decisions/%40123/"
        decoded = "https://example.com/decisions/@123/"
        self.assertEqual(cited_context_urls({"research_urls": [encoded]}), [encoded])
        body = f"[Source]({decoded}) and [external](http://example.org/other)"
        data = {"citations": [decoded, encoded], "observed_citations": [encoded]}
        self.assertEqual(reusable_sources(data, body), [])
        self.assertEqual(reusable_sources(data, body + f" [Exact]({encoded})"), [encoded])

    def test_research_drafts_only_admit_the_pinned_section_shape(self):
        tech = "domain-steps/step-05-technical-trends.md"
        link = "https://example.com/engine"
        # Headings from the genuine historical mixed step-05 draft, with minimal test content.
        historical = "\n".join(("# Desktop Sokoban-style push-block puzzles — Synthesis draft",
                                 "## Conventions and public examples", "## Technical findings",
                                 "## Storefronts and market evidence", "## Ratings and release considerations",
                                 "## Development priorities", f"[Source]({link})"))
        structured = "\n".join(self.TECHNICAL) + f"\n[Source]({link})"
        validate_stage_draft(tech, structured)
        for draft in (historical, structured.replace("### Innovation Roadmap\n", ""),
                      structured + "\n## Regulatory Requirements\nInvalid top-level section"):
            with self.assertRaisesRegex(ValueError, "section headings"):
                validate_stage_draft(tech, draft)
        with self.assertRaisesRegex(ValueError, "section headings"):
            validate_stage_draft("domain-steps/step-02-domain-analysis.md", structured)

    def test_host_disabled_or_live_search_is_never_overridden(self):
        for mode, allowed, expected in ((None, None, True), ("cached", ["cached"], True),
                                        ("disabled", None, False), ("live", ["live"], False),
                                        ("cached", ["disabled"], False)):
            @contextmanager
            def server(*_):
                yield lambda method, _params: ({"config": {"web_search": mode}} if method == "config/read"
                                               else {"requirements": {"allowedWebSearchModes": allowed}})

            with self.subTest(mode=mode, allowed=allowed), patch("workbench.codex_skill_scope.codex_app_server", server):
                self.assertEqual(cached_search_allowed("codex", [], Path("task"), {}), expected)

    def test_native_search_results_are_retained_after_an_invalid_draft(self):
        before = "https://example.com/previous"
        urls = [f"https://example.com/result/{index}" for index in range(150)]
        transcript = Transcript(research_urls=set())
        event = {"type": "item.completed", "item": {"type": "web_search", "results": [
            {"type": "text_result", "ref_id": f"turn0search{index}", "url": url} for index, url in enumerate(urls)
        ]}}
        transcript.consume(SimpleNamespace(), json.dumps(event))
        self.assertEqual(transcript.research_urls, set(urls))
        saved = {"id": "original", "pending_reply": "C", "research_urls": [before]}
        work = SimpleNamespace(task={}, prompt="C", store=Mock(), workflow=SimpleNamespace(
            research_search=True, saved_checkpoint=saved,
            parse_result=Mock(side_effect=NativeOutcome("invalid_result", "invalid_gds_result")),
        ))
        native = {"research_urls": urls, "native_invocation": {"proof": "codex_native_rollout"}}
        ExecutionRuntime._finish_workflow(work, "invalid draft", native)
        work.store.save_checkpoint.assert_called_once_with({}, "invalid_result", "invalid_gds_result",
                                                           {**saved, "research_urls": [before, *urls],
                                                            "unaccepted_draft": "invalid draft"})
        raw = json.dumps({"stage_output": "Unexpected heading", "private": "hidden"})
        ExecutionRuntime._finish_workflow(work, raw, {"research_urls": urls})
        self.assertEqual(work.store.save_checkpoint.call_args.args[-1], {**saved, "unaccepted_draft": "Unexpected heading"})
        with self.assertRaises(NativeOutcome):
            ExecutionRuntime._finish_workflow(work, '{"incomplete":', {"research_urls": urls})
        from workbench.gds_preview import body
        self.assertEqual(body('{"artifacts":[{"markdown":"raw body"}]}'), "raw body")
        self.assertEqual(body("draft\x00"), "")

    def test_six_steps_keep_native_search_and_approval_at_the_correct_boundaries(self):
        steps = native_steps(RESEARCH_ID)
        self.assertEqual(len(steps), 6)
        files = {step: f"Pinned instructions at {step}".encode() for step in steps}
        files.update({"customize.toml": b"[workflow]\n", "research.template.md": b"# Template\n"})
        task = {"workspace_id": "workspace", "project_id": "project", "task_id": "task", "operation_id": "attempt",
                "base_revision": 1, "gds": {"source_id": None}}
        workflow = GDSRegistry.require(RESEARCH_ID)
        topic = "Public Sokoban conventions"
        # ADR-0050. Each approved section can steer only the following search.
        angles = ("core_play", "mechanics", "ratings", "prototyping", "playtesting")
        saved = checkpoint(task["task_id"], task["operation_id"], steps[0])
        for index, step in enumerate(steps):
            work = WorkflowRun(workflow, files, "create", topic, (), saved, index + 1)
            prompt = json.loads(work.prompt(task, "PRIVATE later input").rsplit("\n", 1)[1])
            self.assertEqual(prompt["public_topic" if index else "opening_message"], topic)
            self.assertNotIn("PRIVATE later input", str(prompt))
            self.assertEqual([name for name in prompt["workflow_files"] if name.startswith("domain-steps/")], [step])
            self.assertEqual(work.research_search, index > 0)
            if index:
                self.assertEqual(saved["search_focus"], angles[index-1])
                supplied = json.loads(work.research_prompt(task, public_sources=[]).rsplit("\n", 1)[1])
                self.assertEqual(supplied["search_focus"], angles[index-1])
            fields = work.schema("C")["properties"]
            if index < 5:
                self.assertIn(angles[index], fields["next_search_focus"]["enum"])
            else:
                self.assertNotIn("next_search_focus", fields)
            link = f"https://example.com/puzzle/{index}"
            headings = ("## Game Domain Research Scope Confirmation", "## Game Industry Analysis", "## Competitive Landscape",
                        "## Regulatory Requirements", "\n".join(self.TECHNICAL), "# Final synthesis")
            content = f"Step finding [source]({link})." if index else "Scope proposal, with no research yet."
            draft = headings[index] + "\n" + content
            if index == 4:
                draft += "\nTechnical analysis.\n" * 500
            if index == 5:
                draft += " Earlier [finding](https://example.com/puzzle/1)."
            choice = "Complete Research" if index == 5 else "C"
            response = {"state": "awaiting_answer", "step": step, "question": "Confirm this step?", "choices": [choice],
                        "stage_output": draft, "artifacts": [], "records": [], "citations": []}
            response["next_search_focus"] = angles[index] if index < 5 else "stale suggestion"
            if not index:
                response["proposed_topic"] = topic
                with self.assertRaises(NativeOutcome):
                    work.parse_result(task, "", json.dumps(response), [link])
            else:
                preview_key = "review_preview" if index == 5 else "ready_draft"
                for body in (draft, headings[index] + "\nNo links.",
                             headings[index] + "\n[Other](http://example.org/a%40b?x=1#f)"):
                    unlisted = dict(response, stage_output=body, citations=["other", "other"])
                    _, received, _ = work.parse_result(task, "C", json.dumps(unlisted), [])
                    self.assertEqual(received[preview_key], body)
                _, received, _ = work.parse_result(task, "C", json.dumps(response), ["https://example.org/other"])
                self.assertEqual(received[preview_key], draft)
            _, point, _ = work.parse_result(task, "C", json.dumps(response), [link] if index else [])
            self.assertEqual(len(point["research_urls"]), index)
            if index < 5:
                following, metadata = approved_transition(RESEARCH_ID, point, "C")
                self.assertEqual(following, steps[index + 1])
                saved = checkpoint(task["task_id"], task["operation_id"], following, metadata=metadata)

        self.assertIn("https://example.com/puzzle/1", point["research_urls"])
        finishing = WorkflowRun(workflow, files, "create", topic, (), point, 7)
        self.assertFalse(finishing.research_search)
        final = {**response, "state": "completed", "choices": [], "question": "", "stage_output": "",
                 "artifacts": [{"name": "domain-research.md",
                                "markdown": "---\nstepsCompleted: [1, 2, 3, 4, 5, 6]\n---\n\n" + draft}],
                 "citations": [link, "https://example.com/puzzle/1"]}
        with self.assertRaises(NativeOutcome):
            finishing.parse_result(task, "Complete Research", json.dumps(final))
        answered = {**point, "pending_reply": "Complete Research", "final_answered": True}
        finishing = WorkflowRun(workflow, files, "create", topic, (), answered, 7)
        prefix = "---\nstepsCompleted: [1, 2, 3, 4, 5, 6]\n---\n"
        for markdown in (draft, prefix + "\n" + draft, prefix.replace("3, 4, 5, 6", "9") + "\n" + draft,
                         "---\nstepsCompleted:\n  - 3\n---\n\n" + draft):
            final["artifacts"][0]["markdown"] = markdown
            _, completed, materials = finishing.parse_result(task, "Complete Research", json.dumps(final))
            self.assertEqual(completed["completed_steps"], list(steps))
            self.assertEqual(materials, (("domain-research.md", prefix + "\n" + draft),))
        for refs in ([], ["http://example.org/a", "http://example.org/a"], [link], None):
            variant = {**final, "citations": refs}
            if refs is None:
                variant.pop("citations")
            _, result, saved_files = finishing.parse_result(task, "Complete Research", json.dumps(variant))
            self.assertEqual(result["citations"], refs or [])
            self.assertEqual(saved_files, materials)
        bare = "# Synthesis without any URL\nOnly the author's narrative."
        accepted = {**answered, "reviewed_document": bare, "review_preview": bare, "research_urls": []}
        plain = WorkflowRun(workflow, files, "create", topic, (), accepted, 7)
        document = [{"name": "domain-research.md", "markdown": bare}]
        _, result, saved_files = plain.parse_result(task, "Complete Research",
                                                    json.dumps(dict(final, artifacts=document, citations=[])))
        self.assertEqual(saved_files[0][1], prefix + "\n" + bare)
        self.assertEqual(result["citations"], [])
        final["artifacts"][0]["markdown"] = prefix + "\n\n" + draft
        with self.assertRaises(NativeOutcome):
            finishing.parse_result(task, "Complete Research", json.dumps(final))
