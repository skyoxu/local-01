"""11.3 Paired HTTP, invited gateway and interactive CLI over one synthetic project. ADR-0032/35."""

from argparse import ArgumentParser
from io import StringIO
import json
from unittest.mock import patch
import unittest

from workbench import delivery_owner, delivery_preflight, delivery_selection, handoff_cli, operation_rounds
from workbench.paths import ProjectError
from workbench.tests.artifact_catalog_edge import until
from workbench.tests.test_delivery_owner import OwnerFixture
from workbench.tests.test_owner_identity import OWNER


class Terminal(StringIO):
    def isatty(self):
        return True


class EntranceTests(OwnerFixture, unittest.TestCase):
    def console(self, tree, answer=None):
        parser = ArgumentParser()
        handoff_cli.add_commands(parser.add_subparsers(dest="command"))
        args = parser.parse_args(["confirm-delivery", self.store.name, "--project-id", self.store.project_id,
                                  "--review-id", tree["preflight"]["review_id"], "--confirm", "--operation-id", "cli"])
        output = Terminal()
        text = answer if answer is not None else "CONFIRM " + args.review_id
        with patch("sys.stdin", Terminal(text+"\n")), patch("sys.stderr", output):
            result = handoff_cli.run(self.instance.command(), args, {})
        self.assertIn(OWNER, output.getvalue())
        for member in result["members"]:
            self.assertIn(member["sha256"], output.getvalue())
        return result

    def test_commands_share_login_but_cannot_submit_another_sessions_seen_token(self):
        from dataclasses import replace
        self.selected_tree()
        self.run_review("review")
        first, second = self.instance.command(), self.instance.command()
        self.assertEqual(first.epoch, second.epoch)
        self.assertNotEqual(first.session, second.session)
        self.assertNotIn(first.session, repr(first))
        tree = first.request("POST", delivery_selection.READ, self.address)
        body = self.body(tree)
        self.assertTrue(second.request("GET", operation_rounds.STATUS)["can_confirm"])
        for client, code in ((second, "review_changed"), (self.instance, "owner_unverified"),
                             (replace(second, session="a"*128), "access_expired")):
            with self.assertRaises(ProjectError) as error:
                client.request("POST", delivery_owner.CONFIRM, body)
            self.assertEqual(error.exception.code, code)
        self.count()
        self.assertEqual(first.request("POST", delivery_owner.CONFIRM, body)["creator"], OWNER)
        self.count(1)

    def test_cli_cancel_noninteractive_and_interrupted_response(self):
        from workbench.instance import CommandInstance
        self.selected_tree()
        approved = self.run_review("review")
        args = [self.store.name, "--project-id", self.store.project_id]
        tree = self.cli("delivery-status", *args)
        rejected = self.cli("confirm-delivery", *args, "--review-id", approved["review_id"], "--confirm", expected_exit=1)
        self.assertEqual(rejected["error"]["code"], "confirmation_required")
        with self.assertRaises(ProjectError) as failure:
            self.console(tree, "continue")
        self.assertEqual(failure.exception.code, "confirmation_cancelled")
        self.count()
        original = CommandInstance.request
        def interrupt(instance, method, path, *args, **kwargs):
            result = original(instance, method, path, *args, **kwargs)
            if path == delivery_owner.CONFIRM:
                raise ConnectionResetError
            return result
        with patch.object(CommandInstance, "request", interrupt), self.assertRaises(ProjectError) as lost:
            self.console(tree)
        self.assertEqual(lost.exception.code, "outcome_unknown")
        receipt = self.cli("delivery-receipt", *args, lost.exception.details["operation_id"])["receipt"]
        self.assertEqual(self.console(tree), receipt)
        self.assertEqual(self.cli("delivery-status", *args)["owner"]["history"], [receipt])
        self.assertEqual(self.calls[0].task["operation_id"], "review")
        self.count(1)

    def test_guest_and_observer_share_h1_and_export_without_transferring_operation(self):
        self.selected_tree()
        from workbench.tests.delivery_gateway import session
        remote, guest = session(self)
        owner_token = remote.token
        self.instance.request("POST", operation_rounds.END, {"action":"end"})
        remote.token = remote.signed(email=guest, sub="tester")
        tester = remote.browser()
        def post(path, body, who, expected=200):
            return json.loads(remote.request(path, expected, body=body, **who))
        tree = post(delivery_selection.READ, self.address, tester)
        self.assertEqual(tree["owner"]["reason"], "delivery_preflight_required")
        post(delivery_preflight.ROUTE, dict(self.address, operation_id="guest", action="review", interview="skip",
             budget=True, generation=2, combination_id=tree["combination_id"]), tester)
        until(lambda: not self.server.execution.running)
        passed = post(delivery_selection.READ, self.address, tester)
        self.assertEqual(passed["preflight"]["status"], "passed")
        body = self.body(passed)
        from workbench import invited, handoff_export
        original = invited.exchange
        def missing(instance, method, path, headers, body=None):
            headers.pop(invited.PROOF, None)
            return original(instance, method, path, headers, body)
        with patch.object(invited, "exchange", missing):
            self.assertEqual(post(delivery_owner.CONFIRM, body, tester, 401)["error"]["code"], "access_expired")
        remote.token = owner_token
        observer = remote.browser()
        viewed = post(delivery_selection.READ, self.address, observer)
        self.assertTrue(viewed["observing"])
        self.assertNotIn("options", viewed)
        self.assertNotEqual(viewed["owner"]["signer_id"], passed["owner"]["signer_id"])
        self.assertEqual(post(delivery_owner.CONFIRM, body, observer, 409)["error"]["code"], "review_changed")
        self.assertEqual(post(delivery_preflight.ROUTE, body, observer, 403)["error"]["code"], "observer_only")
        self.assertEqual(post(delivery_selection.CHANGE, body, observer, 403)["error"]["code"], "observer_only")
        self.count()
        signed = post(delivery_owner.CONFIRM, self.body(viewed), observer)
        self.assertEqual(signed["creator"], viewed["owner"]["signer_id"])
        self.count(1)
        self.assertEqual(post(delivery_owner.RECEIPT, dict(self.address, operation_id="decision"), observer)["receipt"], signed)
        bundle = dict(self.address, snapshot_id=signed["snapshot_id"], generation=2, operation_id="zip", export=True)
        packet = remote.request(delivery_owner.EXPORT, body=bundle, **observer)
        self.assertEqual(packet[:2], b"PK")
        remote.token = remote.signed(email=guest, sub="tester")
        self.assertTrue(post(delivery_selection.READ, self.address, tester)["owner"]["can_export"])
        self.assertEqual(remote.request(delivery_owner.EXPORT, body=bundle, **tester), packet)
        self.assertEqual(post(handoff_export.ROUTE, dict(self.address, confirmation_id="a"*32), tester, 404)["error"]["code"],
                         "unknown_confirmation")
        local = self.cli("delivery-status", self.store.name, "--project-id", self.store.project_id)
        self.assertEqual(local["owner"]["current"], signed)
        self.assertEqual(local["owner"]["signer_id"], OWNER)
        cli = self.instance.command(observe=True)
        self.assertEqual(cli.download("POST", delivery_owner.EXPORT, bundle, "application/zip")[0], packet)
        self.assertEqual(self.server.rounds.operator, passed["owner"]["signer_id"])
        post(operation_rounds.END, {"action":"end"}, tester)
        remote.token = owner_token
        self.assertEqual(post(delivery_owner.EXPORT, bundle, observer, 401)["error"]["code"], "round_ended")
        self.assertEqual(self.run_review("local", budget=False)["requested"], 0)
        self.assertEqual(self.get()["owner"]["current"], signed)
        self.assertTrue(self.get()["owner"]["can_export"])
        self.assertEqual(len(self.calls), 1)
