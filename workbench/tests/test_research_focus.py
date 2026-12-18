"""ADR-0050. Identical offline search fixtures for both selection paths."""

from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from workbench import research_focus as focus
from workbench.gds_research import RESEARCH_ID
from workbench.gds_stage_sequence import native_steps
from workbench.opencode_native import NativeHTTPError
from workbench.opencode_research import collect_public_sources


class FocusTests(unittest.TestCase):
    def collect(self, results, angle, topic="推箱子", stage=1, seen=()):
        api, boundary = Mock(), Mock()
        api.request.side_effect = [[{"id": "tinyfish"}], {"providerID": "tinyfish", "results": results}]
        flow = SimpleNamespace(steps=[native_steps(RESEARCH_ID)[stage]], initial_prompt="Private notes",
                               saved_checkpoint=dict(confirmed_topic=topic, search_focus=angle, research_urls=seen))
        items = collect_public_sources(api, flow, Event(), NativeHTTPError, before_search=boundary)
        boundary.assert_called_once_with(running=True)
        self.assertEqual(api.request.call_count, 2)
        self.assertEqual(api.request.call_args.args[:2], ("POST", "/api/websearch"))
        return items, api.request.call_args.args[2]["query"]

    def test_each_step_accepts_only_its_own_angles(self):
        phases = native_steps(RESEARCH_ID)
        for index, current in enumerate(phases[:-1], 1):
            phase = focus.for_next(current)
            self.assertEqual(phase, phases[index].split("/")[-1])
            for angle, goal in focus.ANGLES[phase].items():
                self.assertIn(angle, focus.instructions(current))
                _, query = self.collect([dict(url="https://example.com/public")], angle, "Tide", index)
                self.assertIn(goal, query)
                self.assertIn("Tide", query)
                self.assertNotIn("Private", query)
        self.assertEqual(focus.instructions(phases[-1]), "")
        for value in ("ratings", "private notes", {}, None):
            self.assertEqual(focus.select(focus.for_next(phases[0]), value), "")

    def test_same_batch_preserves_leaders_and_recovers_relevant_tail(self):
        for topic in ("推箱子", "Tide puzzle"):
            batch = [dict(url=f"https://example.com/{i}", title="Generic listings") for i in range(12)]
            batch += [dict(url="http://localhost/private", title=topic), batch[0]]
            batch += [dict(url=f"https://source{i}.example.org/article", title=topic + " core loop",
                           content="player decisions " + "x"*2000) for i in range(4)]
            baseline, _ = self.collect(batch, None, topic)
            improved, _ = self.collect(batch, "core_play", topic)
            self.assertEqual(len(improved), 12)
            self.assertEqual(len({r["url"] for r in improved}), 12)
            self.assertEqual(improved[:6], baseline[:6])
            self.assertEqual(sum(topic in item["title"] for item in baseline), 0)
            self.assertEqual(sum(topic in item["title"] for item in improved), 4)
            self.assertEqual(len(improved[6]["excerpt"]), 1800)
            self.assertNotIn("localhost", str(improved))

    def test_diversity_and_source_order_are_tie_breakers_only(self):
        batch = [dict(url=f"https://example.com/{i}") for i in range(12)]
        batch += [dict(url="https://another.example.org/old"), dict(url="https://another.example.org/new")]
        small, _ = self.collect(batch[:12], "genre")
        self.assertEqual([item["url"] for item in small], [item["url"] for item in batch[:12]])
        chosen, _ = self.collect(batch, "genre", seen=[batch[-2]["url"]])
        self.assertEqual(chosen[6]["url"], batch[-1]["url"])
        self.assertEqual(chosen[7]["url"], batch[6]["url"])
