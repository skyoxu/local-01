"""ADR-0031/34. Simulated native wait clock, no model or real delays."""
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch, call

from workbench.native import NativeOutcome
from workbench.opencode_reply import wait_for_completion


class MechanismWait(TestCase):
    def run_clock(self, elapsed, answer, *, extraction=True, stop=False):
        self.time = 0
        task = SimpleNamespace(stop=Event(), mechanics=object() if extraction else None)
        self.api, self.read = Mock(), Mock(return_value=answer)

        def wait(*_):
            self.time += elapsed
            if stop:
                task.stop.set()
            if self.time <= elapsed:
                raise TimeoutError

        self.api.request.side_effect = wait
        with patch("workbench.opencode_reply.monotonic", side_effect=lambda: self.time):
            return wait_for_completion(self.api, task, "original", self.read)

    def test_slow_mechanics_finishes_without_sending_again(self):
        self.assertEqual(self.run_clock(182, "verified"), "verified")
        self.assertEqual(self.api.request.call_args_list,
                         [call("POST", "/api/experimental/session/original/wait")] * 2)
        self.read.assert_called_once()

    def test_deadline_is_finite_and_last_receipt_is_checked(self):
        for extraction, seconds in ((False, 181), (True, 901)):
            with self.subTest(extraction=extraction), self.assertRaises(NativeOutcome) as error:
                self.run_clock(seconds, None, extraction=extraction)
            self.assertEqual(error.exception.diagnostic, "outcome_unknown")
            self.read.assert_called_once()
            self.api.request.assert_called_once()
        self.assertEqual(self.run_clock(901, "completed"), "completed")

    def test_stop_interrupts_long_wait(self):
        with self.assertRaises(NativeOutcome):
            self.run_clock(200, "late", stop=True)
        self.read.assert_not_called()
        self.api.request.assert_called_once()
