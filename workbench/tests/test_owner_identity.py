"""ADR-0035. Delivery eligibility follows a live login, never a self-asserted person."""

from dataclasses import replace
import json
import unittest
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor

from workbench import operation_access, operation_rounds as rounds
from workbench.paths import ProjectError
from workbench.tests import test_handoff_browser as browser
from workbench.tests.test_handoff_review import HandoffReviewFixture


OWNER = rounds.LOCAL


class IdentityTests(HandoffReviewFixture, unittest.TestCase):
    pair = browser.HandoffBrowserTests.pair
    send = browser.HandoffBrowserTests.send

    def status(self, headers):
        status, data = self.send(rounds.STATUS, method="GET", headers=headers)
        self.assertEqual(status, 200)
        return json.loads(data)

    def test_signed_in_browser_and_command_do_not_need_owner_enrollment(self):
        first, second = self.pair(), self.pair()
        command = self.instance.command()
        for result in (self.status(first), self.status(second), command.request("GET", rounds.STATUS)):
            self.assertTrue(result["can_confirm"])
            self.assertEqual(result["signer_id"], OWNER)
            self.assertNotIn(command.session, str(result))
        self.assertFalse(self.instance.request("GET", rounds.STATUS)["can_confirm"])
        with self.assertRaises(ProjectError) as failure:
            replace(command, session="a"*128).request("GET", rounds.STATUS)
        self.assertEqual(failure.exception.code, "access_expired")
        self.instance.request("POST", rounds.END, {"action": "end"})
        with self.assertRaises(ProjectError) as failure:
            command.request("GET", rounds.STATUS)
        self.assertEqual(failure.exception.code, "round_ended")
        self.assertEqual(self.send(rounds.STATUS, method="GET", headers=first)[0], 401)
        self.server.rounds.enter(self.server.rounds.epoch, "a"*64)
        desktop = self.status(self.pair())
        self.assertEqual(desktop["role"], "operator")
        self.assertTrue(desktop["local"])
        self.assertTrue(desktop["can_confirm"])
        self.assertIn("storage_id", desktop)
        self.assertEqual(self.server.rounds.operator, "a"*64)

    def test_worker_context_and_missing_entrance_cannot_confirm(self):
        access = self.server.rounds.enter(self.server.rounds.epoch)
        token = operation_access._current.set(access)
        try:
            with self.assertRaises(ProjectError):
                operation_access.verified_owner()
            with ThreadPoolExecutor(1) as pool, self.assertRaises(ProjectError):
                pool.submit(copy_context().run, operation_access.verified_owner).result()
        finally:
            operation_access._current.reset(token)
