"""Verify public-topic discovery with synthetic model turns and no network (ADR-0033)."""

import json
from threading import Event
import unittest
from unittest.mock import Mock

from workbench.gds_research import RESEARCH_ID
from workbench.opencode_native import NativeHTTPError
from workbench.opencode_research import collect_public_sources
from workbench.paths import ProjectError
from workbench.research_discovery import SCOPE
from workbench.tests import test_gds_execution as fixtures


def scope(topic="", question="Which game and objective?"):
    return dict(state="awaiting_answer", step=SCOPE, proposed_topic=topic, question=question,
                choices=["C"] if topic else [], artifacts=[], records=[], citations=[],
                stage_output="## Game Domain Research Scope Confirmation\nPublic scope." if topic else "")


class DiscoveryTests(unittest.TestCase):
    fixture = fixtures.GDSExecutionTests
    runtime, launch, wait = fixture.runtime, fixture.launch, fixture.wait
    status, resume, scope = fixture.status, fixture.resume, staticmethod(fixture.scope)

    def setUp(self):
        self.fixture.setUp(self)
        self.turns = []
        self.queries = []
        self.responses = []
        self.engine = self.runtime(self.adapter)

    def adapter(self, work, _directory):
        run = work.workflow
        run.files.update({run.steps[0]: b"fixture", "customize.toml": b"fixture", "research.template.md": b"fixture"})
        work.transition("session_ready", session_id=work.task["session_id"] or "discovery-session")
        work.before_send(running=True)
        # ADR-0033. English names and menu choices must not switch the creator-facing language.
        prompt, payload = work.model_prompt.rsplit("\n", 1)
        self.assertIn("Default to Simplified Chinese", prompt)
        self.assertIn("unless the creator explicitly requests another language", prompt)
        self.turns.append(json.loads(payload))
        data = self.responses.pop(0)
        sources = []
        if run.research_search:
            api = Mock()
            url = "https://example.com/game/" + str(len(self.queries))
            api.request.side_effect = [[{"id": "tinyfish"}], {"providerID": "tinyfish", "results": [{"url": url}]}]
            collect_public_sources(api, run, Event(), NativeHTTPError, before_search=Mock())
            self.queries.append(api.request.call_args.args[2]["query"])
            sources = [url]
            data = dict(state="awaiting_answer", step=run.steps[0], question="Continue?", choices=["C"],
                        artifacts=[], records=[], citations=[],
                        stage_output=f"## Game Industry Analysis\n[Verified]({url})")
        return {"text": json.dumps(data), "research_urls": sources}

    def start(self, first, result):
        self.responses.append(result)
        task = self.launch(self.engine, RESEARCH_ID, "open", prompt=first)
        return self.wait(self.engine, task, "awaiting_answer")

    def reply(self, task, text, result, target="awaiting_answer"):
        self.responses.append(result)
        new = self.resume(self.engine, task, "reply-" + str(len(self.turns)), text)
        return self.wait(self.engine, new, target)

    def test_questions_revisions_and_explicit_consent(self):
        first = self.start("Who are you?", scope())
        self.assertNotIn("public_topic", self.turns[0])
        with self.assertRaisesRegex(ProjectError, "before confirming"):
            self.resume(self.engine, first, "early", "continue")
        second = self.reply(first, "Slay the Spire", scope(question="Which aspect?"))
        third = self.reply(second, "Deck building", scope("Slay the Spire deck building"))
        self.assertIn("Slay the Spire", str(self.turns[-1]["recent_dialogue"]))
        self.assertEqual(self.turns[-1]["latest_reply"], "Deck building")
        topic = "Slay the Spire card rewards"
        fourth = self.reply(third, "Instead, focus on card rewards", scope(topic))
        self.assertEqual(self.queries, [])
        self.assertEqual(fourth["gds"]["checkpoint"]["topic_proposal"], topic)
        self.assertNotIn("scope_dialogue", fourth["gds"]["checkpoint"])
        with self.assertRaises(ProjectError):
            self.resume(self.engine, third, "stale", "C")
        done = self.reply(fourth, "continue", None)
        self.assertEqual(done["session_id"], first["session_id"])
        self.assertEqual(done["gds"]["checkpoint"]["confirmed_topic"], topic)
        self.assertEqual(self.turns[-1]["public_topic"], topic)
        self.assertNotIn("Who are you?", str(self.turns[-1]))
        self.assertEqual(self.queries, [topic + " game industry and market analysis"])

    def test_invalid_proposal_does_not_dispatch(self):
        first = self.start("Which game?", scope())
        bad = self.reply(first, "Investigate conventions", scope("https://example.com/private"), "invalid_result")
        self.assertNotIn("topic_proposal", bad["gds"]["checkpoint"])
        self.assertEqual(self.queries, [])

    def test_aside_preserves_preview_and_retarget_needs_fresh_consent(self):
        old = "Public tide puzzle"
        first = self.start(old, scope(old))
        review = self.reply(first, "C", None)
        self.assertEqual(len(self.queries), 1)
        question = dict(state="awaiting_answer", step=review["gds"]["checkpoint"]["step"],
                        question="You are reviewing the first analysis.", choices=[],
                        stage_output="", citations=[], artifacts=[], records=[])
        aside = self.reply(review, "How can I change topics?", question)
        self.assertEqual(aside["gds"]["stage_draft"], review["gds"]["stage_draft"])
        self.assertEqual(aside["gds"]["checkpoint"]["question"], question["question"])
        self.assertEqual(aside["gds"]["checkpoint"]["confirmed_topic"], old)
        reopened = self.reply(aside, "改题：Slay the Spire", scope(question="What should we examine?"))
        self.assertEqual(reopened["gds"]["checkpoint"]["step"], SCOPE)
        self.assertNotIn("confirmed_topic", reopened["gds"]["checkpoint"])
        self.assertEqual(reopened["gds"]["checkpoint"]["completed_steps"], [])
        # ADR-0035. A reloaded history retains the old section once without feeding it to the new search.
        previous = self.status(self.engine, reopened)["replies"]
        self.assertEqual(sum(review["gds"]["stage_draft"] in entry.get("prior_response", "")
                             for entry in previous), 1)
        self.assertIn(question["question"], previous[-1]["prior_response"])
        self.assertNotIn(old, str(self.turns[-1]))
        self.assertNotIn("example.com/game/0", str(self.turns[-1]))
        with self.assertRaises(ProjectError):
            self.resume(self.engine, reopened, "stale-confirm", "C")
        topic = "Slay the Spire draft choices"
        proposal = self.reply(reopened, "Card choices", scope(topic))
        self.assertIn("Slay the Spire", self.turns[-1]["opening_message"])
        self.assertEqual(len(self.queries), 1)
        self.assertEqual(proposal["gds"]["checkpoint"]["topic_proposal"], topic)
        confirmed = self.reply(proposal, "c", None)
        self.assertEqual(confirmed["task_id"], first["task_id"])
        self.assertEqual(confirmed["session_id"], first["session_id"])
        self.assertEqual(confirmed["gds"]["checkpoint"]["confirmed_topic"], topic)
        self.assertEqual(self.turns[-1]["observed_url_count"], 0)
        self.assertEqual(self.queries, [x + " game industry and market analysis" for x in (old, topic)])

    def test_topic_change_intent_excludes_ordinary_questions(self):
        from workbench.research_discovery import restart
        for message in ("改题：Tide", "换个主题", "请把研究主题换成纸牌", "Change topic to tides"):
            self.assertTrue(restart(message, "awaiting_answer"), message)
            self.assertFalse(restart(message, "retryable"))
        for message in ("怎么改题？", "改题会怎么样？", "不要改题", "改题是什么意思？", "What is a topic?"):
            self.assertFalse(restart(message, "awaiting_answer"), message)

    # ADR-0050. Suggested angles have no authority to dispatch and never introduce model text.
    def test_next_angle_waits_for_consent_and_tracks_the_approved_revision(self):
        proposal = self.start("Private notes", dict(scope("Tide game"), next_search_focus="genre"))
        final = self.reply(proposal, "Change emphasis", dict(scope("Tide game"), next_search_focus="core_play"))
        self.assertNotIn("next_search_focus", final["gds"]["checkpoint"])
        self.assertEqual(self.queries, [])
        self.reply(final, "C", None)
        self.assertEqual(self.queries, ["Tide game gameplay core loop player decisions design analysis"])

    def test_unknown_angle_cannot_become_query_text_or_block_publication(self):
        first = self.start("Private notes", dict(scope("Tide game"), next_search_focus="private free text"))
        self.reply(first, "C", None)
        self.assertEqual(self.queries, ["Tide game game industry and market analysis"])
