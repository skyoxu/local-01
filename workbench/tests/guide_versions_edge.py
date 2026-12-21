"""Exercise the guide file picker against two real conversation-bound synthetic editions."""
import unittest
from pathlib import Path

from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_delivery_inheritance import EditionFixture
from workbench.tests.test_project_chat import ChatFixtureRegistry


class PairedGuide(EditionFixture, unittest.TestCase):
    def runTest(self):
        self.server.execution.gds = ChatFixtureRegistry()
        self.server.execution.login.status = lambda: {"workspace_id": self.instance.workspace_id, "status": "unknown"}
        self.seed()
        own = self.root_id
        fork = self.revise(self.current, "fork", "b"*32, confirm_new_version=True)
        result = harness(self.server, "guide-versions", self.root / "profile", lambda *_: None,
                         script=Path(__file__).with_suffix(".cjs"), root=own, foreign=fork["version_id"])
        self.assertEqual(result["calls"], [])
        print(result)


if __name__ == "__main__":
    unittest.main()
