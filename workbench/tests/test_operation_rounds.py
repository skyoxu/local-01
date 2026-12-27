"""Check reservation durability, expiry and ordering. ADR-0035."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from workbench.instance import Workspace
from workbench.operation_rounds import OperationRounds, LOCAL, RemotePage
from workbench.paths import ProjectError


GUEST = sha256(b"invited").hexdigest()
SECOND = sha256(b"second").hexdigest()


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
            users = list(threads.map(attempt, [GUEST, SECOND]))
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
        observer = restored.enter(epoch, SECOND)
        self.assertFalse(observer.check())
        renewed = restored.enter(epoch, GUEST)
        renewed.end()
        self.denied("round_ended", observer.check)
        self.denied("round_ended", renewed.end)
        self.denied("round_ended", lambda: restored.enter(epoch))
        fresh = OperationRounds(self.ws)
        self.assertTrue(fresh.enter(fresh.epoch).check())
        self.assertIsNone(fresh.operator)
        self.assertTrue(fresh.enter(fresh.epoch, GUEST).check())

    def test_local_access_never_reserves_or_displaces_a_remote_login(self):
        epoch = self.rounds.epoch
        local = self.rounds.enter(epoch)
        self.assertTrue(local.check(write=True))
        self.assertIsNone(self.rounds.operator)
        remote = self.rounds.enter(epoch, GUEST)
        self.assertTrue(remote.check(write=True))
        self.assertTrue(local.check(write=True))
        self.assertTrue(self.rounds.enter(epoch).check(write=True))
        self.assertFalse(self.rounds.enter(epoch, SECOND).check())
        self.assertEqual(OperationRounds(self.ws).operator, GUEST)
        remote.end()
        self.denied("round_ended", local.check)
        self.assertTrue(self.rounds.enter(self.rounds.epoch, SECOND).check())

    def test_legacy_local_slot_is_released_once_without_changing_epoch(self):
        epoch = self.rounds.epoch
        self.rounds._save(epoch, LOCAL)
        with patch("workbench.operation_rounds.os.replace", side_effect=OSError):
            self.denied("round_unavailable", lambda: OperationRounds(self.ws))
        restored = OperationRounds(self.ws)
        self.assertIsNone(restored.operator)
        self.assertEqual(restored.epoch, epoch)
        with patch("workbench.operation_rounds.os.replace", side_effect=AssertionError):
            self.assertIsNone(OperationRounds(self.ws).operator)
        self.assertTrue(restored.enter(epoch, GUEST).check())

    def test_only_live_remote_operator_renews_and_expired_pages_never_claim(self):
        rounds = self.rounds
        epoch = rounds.epoch
        with patch("workbench.operation_rounds.monotonic", return_value=1000) as clock:
            first, observer = RemotePage(), RemotePage()
            old = rounds.enter(epoch, GUEST, page=first)
            self.assertFalse(rounds.enter(epoch, SECOND, page=observer).check())
            clock.return_value += 165
            rounds.enter(epoch, GUEST, page=first)
            clock.return_value += 179
            self.assertTrue(rounds.enter(epoch).check(write=True))
            self.assertFalse(rounds.enter(epoch, SECOND, page=observer).check())
            self.assertTrue(old.check())
            self.denied("access_expired", lambda: rounds.enter(epoch, GUEST, lambda: False, first))
            clock.return_value += 1
            rounds.sweep()
            self.assertIsNone(rounds.operator)
            self.assertEqual(epoch, rounds.epoch)
            self.assertFalse(rounds.enter(epoch, SECOND, page=observer).check())
            self.denied("round_ended", lambda: rounds.enter(epoch, GUEST, page=first))
            self.assertIsNone(rounds.operator)
            self.assertTrue(rounds.enter(epoch, SECOND).check(write=True))
            self.denied("observer_only", lambda: rounds.enter(epoch, SECOND, page=observer).check(write=True))
            clock.return_value += 181
            self.assertTrue(rounds.enter(epoch, GUEST).check(write=True))
            self.denied("round_ended", lambda: old.check(write=True))

    def test_stale_legacy_reservation_and_storage_failure(self):
        epoch = self.rounds.epoch
        self.rounds.enter(epoch, GUEST)
        last = self.rounds.path.stat().st_mtime
        with patch("workbench.operation_rounds.time", return_value=last + 181):
            restored = OperationRounds(self.ws)
        self.assertEqual(epoch, restored.epoch)
        self.assertIsNone(restored.operator)
        restored.enter(epoch, SECOND)
        with patch("workbench.operation_rounds.monotonic", return_value=restored.last_seen + 180):
            with patch("workbench.operation_rounds.os.replace", side_effect=OSError):
                restored.sweep()
                self.assertEqual(restored.operator, SECOND)
                self.denied("round_unavailable", lambda: restored.enter(epoch, GUEST))
            restored.sweep()
            self.assertIsNone(restored.operator)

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

    def test_evidence_retry_does_not_hold_round_while_waiting_for_recovery(self):
        from contextlib import ExitStack
        from types import SimpleNamespace
        from workbench import operation_access as auth, evidence_runtime
        access = self.rounds.enter(self.rounds.epoch)
        with ThreadPoolExecutor(1) as pool, patch.object(auth, "participation", return_value=access), ExitStack() as stack:
            handler = SimpleNamespace(path=evidence_runtime.RETRY, boundaries=stack)
            auth.before_command(handler)
            def publish():
                with access.commit():
                    return True
            self.assertTrue(pool.submit(publish).result(timeout=2))
        remote = self.rounds.enter(self.rounds.epoch, GUEST, page=RemotePage())
        observer = self.rounds.enter(self.rounds.epoch, SECOND, page=RemotePage())
        with patch.object(auth, "participation", return_value=observer):
            self.denied("observer_only", lambda: auth.before_command(handler))
