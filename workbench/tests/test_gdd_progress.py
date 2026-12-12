"""Verify conservative continuation of durable GDD checkpoints (AD-3)."""

import unittest

from workbench import gdd_progress as progress
from workbench.paths import ProjectError


class GDDProgressTests(unittest.TestCase):
    def test_legacy_steps_do_not_get_counted_as_reviewed_facilitation(self):
        legacy = {"step": "finalize", "choices": [], "question": "Finish now?"}
        self.assertEqual(progress.questions(legacy), ("discovery",))
        self.assertIsNone(progress.completion(legacy))
        self.assertEqual(progress.metadata(legacy, "discovery"), {})
        self.assertEqual(progress.select_mode(legacy, "Express"), legacy)

    def test_an_actual_legacy_working_mode_choice_can_still_be_resumed(self):
        legacy = {"step": "discovery", "question": "Choose a working mode.",
                  "choices": ["Express — Draft now", "Facilitative — Walk each section"]}
        explicit = progress.select_mode(legacy, legacy["choices"][0])
        self.assertEqual(progress.completion(explicit), "finalize")
        guided = progress.select_mode(legacy, legacy["choices"][1])
        self.assertEqual(progress.questions(guided), ("pillars",))
        self.assertIsNone(progress.completion(guided))
        with self.assertRaisesRegex(ProjectError, "cannot be changed"):
            progress.select_mode(guided, legacy["choices"][0])
