"""AD-7/12, ADR-0035. Only the current accepted combination is readable via the H1 panel."""

import json
import unittest

from workbench import artifact_catalog, artifact_lineage, artifact_revisions, delivery_selection
from workbench.tests.delivery_gateway import session
from workbench.tests.test_delivery_preflight import answer
from workbench.tests.test_delivery_owner import OwnerFixture


def reviewed_revision(case):
    case.selected_tree()
    root = next(i for i in case.catalog() if i["version_id"] == case.root_id)
    brief = next(i for i in case.catalog() if i["native_name"] == "brief.md")

    def draft(operation):
        return artifact_revisions.save(case.store, dict(case.address, operation_id=operation,
            markdown="New campaign: offline. " + operation, **artifact_revisions._ref(brief)))["artifact"]

    other, chosen = draft("unselected"), draft("approved")
    artifact_lineage.reuse(case.store, dict(case.address, operation_id="link", verified=True,
        target=artifact_lineage.reference(root), source=artifact_lineage.reference(chosen)))
    case.change(2, "select", kind="brief", id=chosen["version_id"])
    case.provider = lambda work: answer(work, "conflict")
    result = case.run_review("compare")
    issue = next(i for i in result["findings"] if i["finding"] == "conflict")
    case.run_review("document", action="exclude", id=issue["id"], side="left",
                    quote=issue["left"]["excerpt"], reason="Optional mode only")
    case.assertEqual(case.run_review("reviewed", budget=False)["status"], "passed")
    return chosen, other


class EvidenceTests(OwnerFixture, unittest.TestCase):
    def test_exact_member_only_and_stale_selection(self):
        chosen, other = reviewed_revision(self)
        remote, guest = session(self)
        remote.token = remote.signed(email=guest, sub="reader")
        headers = remote.browser()

        def read(body, expected=200, route=delivery_selection.READ):
            return json.loads(remote.request(route, expected, body=body, **headers))

        owner = read(self.address)["owner"]
        self.assertTrue(owner["can_confirm"])
        direct = self.get()["owner"]
        def query(item, seen):
            return dict(self.address, seen=seen, version_id=item["version_id"], sha256=item["sha256"])

        request = query(chosen, owner["seen"])
        self.assertEqual(read(request)["markdown"], "New campaign: offline. approved")
        self.assertEqual(self.terminal.request("POST", delivery_selection.READ,
                         query(chosen, direct["seen"]))["markdown"], "New campaign: offline. approved")
        for item in (other, chosen):
            read(dict(self.address, version_id=item["version_id"]), 400, artifact_catalog.READ_ROUTE)
        for invalid in (query(other, owner["seen"]), dict(request, sha256="0"*64), query(chosen, direct["seen"])):
            read(invalid, 400)
        self.change(3, "directory")
        read(request, 400)
        self.assertEqual(len(self.calls), 1)
