"""ADR-0035/55. The three edition actions use the same protected write route."""
import json
import unittest

from workbench import artifact_catalog, artifact_revisions
from workbench.invited_tests import GatewayFixture
from workbench.tests import test_conversation_state as views


class VersionObserver(GatewayFixture, unittest.TestCase):
    prepare = views.ConversationStateTests.prepare
    seed = views.ConversationStateTests.seed

    def test_observer_cannot_create_edit_or_restore(self):
        self.seed()
        directory = self.instance.request("POST", artifact_catalog.LIST_ROUTE, self.scope)
        before = list(self.calls)
        for action in ("create", "edit", "restore"):
            body = dict(self.scope, operation_id="observer-" + action, action=action)
            if action == "create":
                body.update(title="Blank", source=None)
            else:
                body.update(thread_id=self.threads["A"], version_id="a"*64, filename="brief.md", sha256="b"*64)
                body.update({"markdown":"New text"} if action == "edit" else {"restore_id":"c"*64})
            response = json.loads(self.request(artifact_revisions.ROUTE, 403, body, **self.remote))
            self.assertEqual(response["error"]["code"], "observer_only")
        self.assertEqual(self.calls, before)
        self.assertEqual(self.instance.request("POST", artifact_catalog.LIST_ROUTE, self.scope), directory)
