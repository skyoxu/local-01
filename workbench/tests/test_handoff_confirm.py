"""Exercise H1 transaction guards using only isolated Windows projects and fixture receipts."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
from io import StringIO
import json
from sqlite3 import IntegrityError
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from workbench import handoff_cli, handoff_confirm, handoff_frozen, handoff_snapshot
from workbench.tests.gds_publication_fixture import publish_draft
from workbench.design_projection import _result_id
from workbench.execution import EXECUTION_ROUTES
from workbench.paths import ProjectError
from workbench.projects import DATABASE
from workbench.tests.test_handoff_combination import UX, HandoffCombinationFixture
from workbench.tests.test_handoff_prepare import PreparedReviewFixture
from workbench.tests.test_handoff_review import NAME


class TerminalOutput(StringIO):
    def isatty(self):
        return True


class HandoffConfirmationTests(PreparedReviewFixture, unittest.TestCase):
    gdd = HandoffCombinationFixture.gdd + "\r\n[Notes](assets/notes.txt)\r\n"

    def setUp(self):
        super().setUp()
        # ADR-0035. Only this controlled fixture supplies separate owner proof.
        self.enterContext(patch("workbench.operation_access.verified_owner", return_value="fixture-owner"))

    def request_body(self, prepared, operation):
        return {"name": NAME, "project_id": self.opened["id"], "preparation_id": prepared["preparation_id"],
                "review_id": prepared["review_id"], "base_revision": prepared["project_revision"],
                "operation_id": operation, "confirmed": True}

    def sign_fixture(self, prepared, operation="fixture-h1"):
        return self.instance.request("POST", handoff_confirm.ROUTE, self.request_body(prepared, operation))

    def reject(self, body, code):
        with self.assertRaises(ProjectError) as failure:
            self.instance.request("POST", handoff_confirm.ROUTE, body)
        self.assertEqual(failure.exception.code, code)
        return failure.exception.details

    def receipt_arguments(self, operation, name=NAME, project_id=None):
        return ("confirmation-receipt", name, operation, "--project-id", project_id or self.opened["id"])

    def confirmed_rows(self):
        if not self.table_exists("handoff_confirmation"):
            return []
        with self.index.project_observation(NAME) as (db, *_):
            return [dict(row) for row in db.execute("SELECT * FROM handoff_confirmation ORDER BY sequence")]

    def test_explicit_creator_only_and_interactive_cli(self):
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        request = self.request_body(prepared, "fixture-cli")
        self.assertNotIn(handoff_confirm.ROUTE, EXECUTION_ROUTES)
        paired = self.pair()
        for body, headers, expected in (
            (request, {"Content-Type": "application/json"}, (401, "not_authenticated")),
            (request, {**paired, "Origin": "https://example.test"}, (403, "invalid_origin")),
            (request, {key: value for key, value in paired.items() if key != "Origin"}, (403, "invalid_origin")),
            ({key: value for key, value in request.items() if key != "confirmed"}, paired, (400, "confirmation_required")),
            ({**request, "confirmed": 1}, paired, (400, "confirmation_required")),
            ({**request, "creator": "Untrusted supplied identity"}, paired, (400, "invalid_request")),
            ({**request, "review_id": "f" * 64}, paired, (400, "review_mismatch")),
        ):
            with self.subTest(expected=expected):
                payload = json.dumps(body) if expected[0] == 400 else None
                status, raw = self.send(handoff_confirm.ROUTE, payload, headers=headers)
                self.assertEqual((status, json.loads(raw)["error"]["code"]), expected)

        args = ("confirm-review", NAME, prepared["preparation_id"], "--project-id", prepared["project_id"],
                "--review-id", prepared["review_id"], "--base-revision", str(prepared["project_revision"]),
                "--operation-id", request["operation_id"])
        for flags in ((), ("--confirm",)):
            failure = self.cli(*args, *flags, expected_exit=1)
            self.assertEqual(failure["error"]["code"], "confirmation_required")

        parser = ArgumentParser()
        handoff_cli.add_commands(parser.add_subparsers(dest="command"))
        parsed = parser.parse_args([*args, "--confirm"])
        pending = {}
        with patch("sys.stdin", SimpleNamespace(isatty=lambda: True)), patch("sys.stderr", TerminalOutput()), \
                patch("builtins.input", return_value="yes"), self.assertRaises(ProjectError) as failure:
            handoff_cli.run(self.instance, parsed, pending)
        self.assertEqual(failure.exception.code, "confirmation_cancelled")
        self.assertEqual((pending, self.confirmed_rows()), ({}, []))

        terminal = TerminalOutput()
        with patch("sys.stdin", SimpleNamespace(isatty=lambda: True)), patch("sys.stderr", terminal), \
                patch("builtins.input", return_value=f"CONFIRM {review['review_id']}"), \
                patch.object(self.server.execution, "dispatch", side_effect=AssertionError("Unexpected dispatch")):
            receipt = handoff_cli.run(self.instance, parsed, pending)
        self.assertIn(f"CONFIRM {review['review_id']}", terminal.getvalue())
        self.assertEqual((receipt["creator"], receipt["status"], receipt["snapshot_id"]),
                         ("fixture-owner", "confirmed", review["review_id"]))
        self.assertEqual(datetime.fromisoformat(receipt["confirmed_utc"]).utcoffset(), timedelta(0))
        self.assertEqual(receipt["project_revision"], review["project_revision"])
        self.assertEqual(len(self.confirmed_rows()), 1)

    def test_scoped_originals_never_read_the_later_draft(self):
        ux_id = self.save_ux("fixture-ux")
        review, options = self.seen_review(ux=ux_id)
        prepared = self.prepare_cli(review, *options)
        status, raw = self.send(handoff_confirm.ROUTE, json.dumps(self.request_body(prepared, "fixture-pair")),
                                headers=self.pair())
        self.assertEqual(status, 200, raw)
        receipt = json.loads(raw)
        self.assertEqual(self.selected("review", *options)["comparison"]["baseline"]["confirmation_id"],
                         receipt["confirmation_id"])
        self.source = self.edit(self.gdd + "\r\nA later independent draft.\r\n")
        (self.project / "gdd.md").write_bytes(b"An unrelated current design file.")
        (self.project / "assets" / "map.png").write_bytes(b"An unrelated current attachment.")
        replay = self.sign_fixture(prepared, "fixture-pair")
        self.assertEqual(replay, receipt)
        with self.index.project_observation(NAME) as (db, *_):
            row, = self.confirmed_rows()
            scope = (self.instance.workspace_id, self.opened["id"])
            frozen_portfolio = handoff_snapshot.parse_portfolio(row["portfolio"], scope, receipt["review_id"])
            originals = handoff_frozen.read(db, scope, receipt["confirmation_id"], frozen_portfolio)
        self.assertEqual(frozen_portfolio, prepared["portfolio"])
        contents = {(entry["kind"], entry["name"]): entry["original"] for entry in originals}
        self.assertEqual(contents, {
            ("gdd", "gdd.md"): self.originals["gdd.md"], ("attachment", "assets/notes.txt"): self.originals["assets/notes.txt"],
            ("attachment", "assets/map.png"): self.originals["assets/map.png"],
            **{("native_ux", name): markdown.encode("utf-8") for name, markdown in UX},
        })
        for entry in originals:
            self.assertEqual(sha256(entry["original"]).hexdigest(), entry["sha256"])

    def test_stale_material_and_same_revision_evidence_report_actual_differences(self):
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        self.selected("local01-check-gdd", "--operation-id", "same-head-new-check")
        changed = self.reject(self.request_body(prepared, "fixture-old-check"), "review_changed")
        self.assertEqual(changed["status"], "review_required")
        self.assertEqual(set(changed["changes"]["sections"]), {"rule_evidence"})
        self.assertEqual(changed["changes"]["sections"]["rule_evidence"]["after"]["receipt"]["operation_id"],
                         "same-head-new-check")
        current = self.selected("review", *options)
        current_preparation = self.prepare_cli(current, *options)
        (self.project / "assets" / "map.png").unlink()
        changed = self.reject(self.request_body(current_preparation, "fixture-missing-map"), "review_changed")
        item, = changed["changes"]["documents"]
        self.assertEqual((item["name"], item["after"]), ("assets/map.png", None))
        self.assertFalse(changed["changes"]["sections"]["readiness"]["after"]["ready_for_review"])
        self.assertEqual(self.confirmed_rows(), [])

    def test_return_after_preparation_prevents_confirmation(self):
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        document = next(item for item in review["review_items"] if item["kind"] == "gdd")
        returned = self.selected(
            "return-review-item", document["item_id"], "Fixture review asks for a clearer design commitment.",
            "--project-id", review["project_id"], "--review-id", review["review_id"], "--base-revision",
            str(review["project_revision"]), "--operation-id", "fixture-return", *options,
        )
        changed = self.reject(self.request_body(prepared, "fixture-after-return"), "review_changed")
        self.assertEqual(changed["changes"]["sections"]["decisions"]["after"], [returned])
        blockers = changed["changes"]["sections"]["readiness"]["after"]["blockers"]
        self.assertIn(("review_item_returned", document["item_id"]),
                      [(item["code"], item.get("item_id")) for item in blockers])
        self.assertEqual(self.confirmed_rows(), [])

    def test_stale_source_and_unavailable_ux_request_new_selection(self):
        ux_id = self.save_ux("fixture-ux")
        review, options = self.seen_review(ux=ux_id)
        prepared = self.prepare_cli(review, *options)
        with self.index.project_transaction(NAME, self.opened["id"]) as (db, _):
            db.execute("DELETE FROM executor_gds_candidate")
        changed = self.reject(self.request_body(prepared, "fixture-unavailable-ux"), "review_changed")
        self.assertEqual(changed["unavailable"], {"ux_result_id": ux_id})
        self.assertIsNone(changed["changes"]["sections"]["selection"]["after"]["ux_result_id"])
        self.assertEqual(changed["evidence_choices"]["ux"], [])

        later_source = self.edit(self.gdd + "\r\nA later draft changed the source.\r\n")
        map_bytes = b"Later map in the fixture."
        (self.project / "assets" / "map.png").write_bytes(map_bytes)
        changed = self.reject(self.request_body(prepared, "fixture-old-source"), "review_changed")
        self.assertEqual(changed["unavailable"]["source"], {"id": self.source["id"], "revision": self.source["revision"]})
        self.assertEqual(changed["comparison_status"], "accepted_successor_preview")
        self.assertIsNone(changed["current_review_id"])
        self.assertIn(later_source, changed["source_choices"])
        preview_source = changed["preview_source"]
        self.assertEqual(preview_source["id"], later_source["id"])
        self.assertEqual(changed["changes"]["sections"]["source"], {"before": review["source"], "after": preview_source})
        self.assertNotIn("readiness", changed["changes"]["sections"])
        files = {item["name"]: item for item in changed["changes"]["documents"]}
        self.assertNotIn("assets/notes.txt", files)
        self.assertEqual([item["name"] for item in changed["changes"]["locator_rebinds"]], ["assets/notes.txt"])
        self.assertEqual(files["assets/map.png"]["after"]["sha256"], sha256(map_bytes).hexdigest())
        self.assertEqual(self.confirmed_rows(), [])

    def test_obsolete_candidate_without_verified_successor_waits_for_source_selection(self):
        store, task = self.start("fixture-gdd-candidate", "gdd", workflow_id="gds-gdd", prompt="Fixture GDD variant.")
        materials = (("gdd.md", self.gdd), ("epics.md", "# Candidate epics\n"), ("decision-log.md", "# Decisions\n"))
        publish_draft(store, task, materials)
        self.source = next(item for item in self.index.open(NAME)["project"]["design_inputs"] if item["kind"] == "generated")
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        path = self.root / "different-draft.txt"
        path.write_text(self.gdd + "\nThe creator edits the independently recovered design.", encoding="utf-8")
        self.cli("import-txt", NAME, str(path))
        changed = self.reject(self.request_body(prepared, "fixture-obsolete-candidate"), "review_changed")
        self.assertEqual(changed["comparison_status"], "source_selection_required")
        self.assertIsNone(changed["current_review_id"])
        self.assertIsNone(changed["changes"])
        self.assertNotIn("preview_source", changed)
        self.assertEqual([choice["filename"] for choice in changed["source_choices"]], [path.name])
        self.assertEqual(self.confirmed_rows(), [])

    def test_competing_clients_replay_once_and_old_unconfirmed_baseline_cannot_win(self):
        first, first_options = self.seen_review("flip")
        alternate_options = (*first_options, "--mechanic-id", "clue")
        alternate = self.selected("review", *alternate_options)
        self.assertTrue(alternate["combination"]["ready_for_review"])
        stale = self.prepare_cli(first, *first_options)
        chosen = self.prepare_cli(alternate, *alternate_options)
        barrier = Barrier(2)

        def send(operation):
            barrier.wait(timeout=5)
            return self.sign_fixture(chosen, operation)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(send, f"fixture-concurrent-{sequence}") for sequence in range(2)]
            receipts = [job.result(timeout=15) for job in jobs]
        winner, duplicate = receipts
        self.assertEqual(winner, duplicate)
        self.assertEqual(len(self.confirmed_rows()), 1)
        self.assertEqual(self.sign_fixture(chosen, "fixture-later-replay"), winner)
        changed = self.reject(self.request_body(stale, "fixture-outdated-baseline"), "review_changed")
        self.assertEqual(changed["previous_review_id"], changed["current_review_id"])
        self.assertEqual(changed["current_confirmation"]["confirmation_id"], winner["confirmation_id"])
        self.assertEqual(changed["changes"], {"documents": [], "locator_rebinds": [], "sections": {}})
        self.assertEqual(len(self.confirmed_rows()), 1)

        other = self.cli("create", "Other")["project"]["id"]
        self.reject({**self.request_body(chosen, "fixture-wrong-project"), "project_id": other}, "project_changed")
        self.reject({**self.request_body(chosen, "fixture-wrong-project"), "name": "Other", "project_id": other},
                    "unknown_prepared_review")
        current_review = self.selected("review", *first_options)
        current = self.prepare_cli(current_review, *first_options)
        self.assertNotEqual(stale["preparation_id"], current["preparation_id"])
        self.reject(self.request_body(current, "fixture-concurrent-0"), "operation_conflict")
        latest = self.sign_fixture(current, "fixture-reviewed-again")
        self.assertNotEqual(latest["confirmation_id"], winner["confirmation_id"])
        self.assertEqual(self.sign_fixture(chosen, "fixture-concurrent-1"), winner)
        self.assertEqual(len(self.confirmed_rows()), 2)
        self.assertEqual(self.selected("review", *first_options)["comparison"]["baseline"]["confirmation_id"],
                         latest["confirmation_id"])

    def test_attachment_excludes_editor_writes_through_commit_and_then_releases(self):
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        attachment = self.project / "assets" / "map.png"
        replacement = b"An editor attempted to replace the checked map."
        transaction = self.index.project_transaction
        attempts = []

        with ThreadPoolExecutor(max_workers=1) as editor:
            def observe_editor():
                try:
                    editor.submit(attachment.write_bytes, replacement).result(timeout=5)
                except PermissionError:
                    return "blocked"
                return "written"

            @contextmanager
            def observed_transaction(*args, **kwargs):
                with transaction(*args, **kwargs) as state:
                    yield state
                    attempts.append(observe_editor())
                attempts.append(observe_editor())

            with patch.object(self.index, "project_transaction", observed_transaction):
                receipt = handoff_confirm.request(self.index, self.request_body(prepared, "fixture-editor-race"))
            self.assertEqual(attempts, ["blocked", "blocked"])
            self.assertEqual(attachment.read_bytes(), self.originals["assets/map.png"])
            self.assertEqual(observe_editor(), "written")
        self.assertEqual(attachment.read_bytes(), replacement)
        with self.index.project_observation(NAME, self.opened["id"]) as (connection, *_):
            originals = handoff_frozen.read(connection, (self.instance.workspace_id, self.opened["id"]),
                                            receipt["confirmation_id"], prepared["portfolio"])
        frozen_map = next(member["original"] for member in originals if member["name"] == "assets/map.png")
        self.assertEqual(frozen_map, self.originals["assets/map.png"])

    def test_interrupted_confirmation_uses_read_only_scoped_receipt_recovery(self):
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        parser = ArgumentParser()
        handoff_cli.add_commands(parser.add_subparsers(dest="command"))
        request = self.instance.request
        receipt = None

        for operation, committed in (("fixture-before-delivery", False), ("fixture-interrupted-reply", True)):
            with self.subTest(committed=committed):
                args = parser.parse_args([
                    "confirm-review", NAME, prepared["preparation_id"], "--project-id", prepared["project_id"],
                    "--review-id", prepared["review_id"], "--base-revision", str(prepared["project_revision"]),
                    "--operation-id", operation, "--confirm",
                ])

                def interrupted(method, route, body):
                    nonlocal receipt
                    if route != handoff_confirm.ROUTE:
                        return request(method, route, body)
                    if not committed:
                        raise TimeoutError("Fixture request was not delivered.")
                    receipt = request(method, route, body)
                    raise KeyboardInterrupt

                with patch("sys.stdin", SimpleNamespace(isatty=lambda: True)), patch("sys.stderr", TerminalOutput()), \
                        patch("builtins.input", return_value=f"CONFIRM {review['review_id']}"), \
                        patch.object(type(self.instance), "request", side_effect=interrupted), \
                        self.assertRaises(ProjectError) as interrupted_error:
                    handoff_cli.run(self.instance, args, {})
                error = interrupted_error.exception
                self.assertEqual(error.code, "outcome_unknown")
                self.assertIn("confirmation-receipt", str(error))
                self.assertEqual(error.details["operation_id"], operation)
                lookup = self.receipt_arguments(operation)
                self.assertEqual(tuple(error.details["receipt_arguments"]), lookup)
                database = self.project / DATABASE
                before = database.read_bytes()
                result = self.cli(*lookup)
                self.assertEqual(result["status"], "confirmed" if committed else "not_registered")
                self.assertEqual(result["receipt"], receipt)
                self.assertEqual(database.read_bytes(), before)
                self.assertEqual(len(self.confirmed_rows()), int(committed))
                self.assertEqual(self.table_exists("handoff_confirmation_operation"), committed)

        lookup_body = {"name": NAME, "project_id": self.opened["id"], "operation_id": receipt["operation_id"]}
        status, raw = self.send(handoff_confirm.RECEIPT_ROUTE, headers={"Content-Type": "application/json"})
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (401, "not_authenticated"))
        paired = self.pair()
        status, raw = self.send(handoff_confirm.RECEIPT_ROUTE, json.dumps(lookup_body), headers=paired)
        self.assertEqual((status, json.loads(raw)["receipt"]), (200, receipt))
        other = self.cli("create", "Other")["project"]["id"]
        status, raw = self.send(handoff_confirm.RECEIPT_ROUTE, json.dumps({**lookup_body, "project_id": other}), headers=paired)
        self.assertEqual((status, json.loads(raw)["error"]["code"]), (409, "project_changed"))
        foreign = self.cli(*self.receipt_arguments(receipt["operation_id"], "Other", other))
        self.assertEqual((foreign["status"], foreign["receipt"]), ("not_registered", None))

        alias = "fixture-recovery-alias"
        self.assertEqual(self.sign_fixture(prepared, alias), receipt)
        replay = self.cli(*self.receipt_arguments(alias))
        self.assertEqual((replay["operation_id"], replay["receipt"]), (alias, receipt))

    def test_failed_write_rolls_back_confirmation_originals_and_receipt(self):
        review, options = self.seen_review()
        prepared = self.prepare_cli(review, *options)
        operation = "fixture-commit-fault"
        before = (self.project / DATABASE).read_bytes()
        with patch("workbench.tests.historical_handoff._bind_operation", side_effect=IntegrityError("Fixture write failure.")):
            self.reject(self.request_body(prepared, operation), "project_io")
        self.assertEqual((self.project / DATABASE).read_bytes(), before)
        for table in ("handoff_confirmation", "handoff_confirmation_original", "handoff_confirmation_receipt",
                      "handoff_confirmation_operation"):
            self.assertFalse(self.table_exists(table))
        self.assertEqual(self.sign_fixture(prepared, operation)["operation_id"], operation)
