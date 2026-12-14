"""Check reservation durability, expiry and ordering. ADR-0035."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from workbench.instance import Workspace
from workbench.operation_rounds import OperationRounds, LOCAL
from workbench.paths import ProjectError


GUEST = sha256(b"invited").hexdigest()


class OperationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.ws = Workspace(root, "test", root / "instance.json")
        self.rounds = OperationRounds(self.ws)

    def denied(self, reason, action):
        with self.assertRaises(ProjectError) as failure:
            action()
        self.assertEqual(failure.exception.code, reason)

    def test_two_simultaneous_entrances_and_failed_writes(self):
        start = Barrier(2)
        writes = []

        def attempt(identity):
            start.wait()
            access = self.rounds.enter(self.rounds.epoch, identity)
            try:
                with access.commit():
                    writes.append(identity)
            except ProjectError as error:
                self.assertEqual(error.code, "observer_only")
            return access

        with ThreadPoolExecutor(2) as threads:
            users = list(threads.map(attempt, [GUEST, LOCAL]))
        self.assertEqual(sum(user.check() for user in users), 1)
        self.assertEqual(writes, [self.rounds.operator])
        observer = next(user for user in users if not user.check())
        self.denied("observer_only", observer.end)

    def test_expiry_reauthentication_restart_and_explicit_release(self):
        epoch = self.rounds.epoch
        live = False
        self.denied("access_expired", lambda: self.rounds.enter(epoch, GUEST, lambda: live))
        self.assertIsNone(self.rounds.operator)
        live = True
        original = self.rounds.enter(epoch, GUEST, lambda: live)
        live = False
        self.denied("access_expired", original.end)
        restored = OperationRounds(self.ws)
        observer = restored.enter(epoch)
        self.assertFalse(observer.check())
        renewed = restored.enter(epoch, GUEST)
        renewed.end()
        self.denied("round_ended", observer.check)
        self.denied("round_ended", renewed.end)
        self.denied("round_ended", lambda: restored.enter(epoch))
        fresh = OperationRounds(self.ws)
        self.assertTrue(fresh.enter(fresh.epoch).check())
        self.assertFalse(fresh.enter(fresh.epoch, GUEST).check())

    def test_release_before_commit_and_after_commit(self):
        access = self.rounds.enter(self.rounds.epoch)
        writes = []

        def change():
            with access.commit():
                writes.append(access.epoch)

        change()
        access.end()
        self.rounds.enter(self.rounds.epoch)
        self.denied("round_ended", change)
        self.assertEqual(writes, [access.epoch])

    def test_state_failure_does_not_grant_or_release(self):
        access = self.rounds.enter(self.rounds.epoch, GUEST)
        with patch("workbench.operation_rounds.os.replace", side_effect=OSError):
            self.denied("round_unavailable", access.end)
        self.assertTrue(access.check())
        self.assertEqual(OperationRounds(self.ws).operator, GUEST)
        self.rounds.path.write_text("{}", encoding="utf-8")
        self.denied("round_unavailable", lambda: OperationRounds(self.ws))
