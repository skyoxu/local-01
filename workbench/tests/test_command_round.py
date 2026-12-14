"""Exercise the Local 01 CLI across a controlled handoff (ADR-0035, ADR-0034)."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
from http.client import HTTPConnection
from io import StringIO
import json
import os
import sys
from threading import Event
import unittest
from unittest.mock import patch

from workbench import __main__ as cli, operation_rounds as rounds, opencode_research_login as login, shared_tests
from workbench.instance import Instance, OPEN_ROUTE
from workbench.invited_tests import GatewayFixture
from workbench.paths import ProjectError
from workbench.service import WorkspaceHandler
from workbench.projects import DATABASE


class CommandRoundTests(GatewayFixture, unittest.TestCase):
    prepare = shared_tests.SharedTests.prepare

    def command(self, *args, expected=None):
        out, error = StringIO(), StringIO()
        with (patch.object(cli, "ensure_instance", return_value=self.desktop.instance),
              patch.object(sys, "argv", ["local01_cli.py", *args]), redirect_stderr(error), redirect_stdout(out)):
            code = cli.main()
        self.assertEqual(code, int(expected is not None), (out.getvalue(), error.getvalue()))
        if expected:
            self.assertEqual(json.loads(error.getvalue())["error"]["code"], expected)
        else:
            return json.loads(out.getvalue())

    def end(self):
        self.desktop.instance.request("POST", rounds.END, {"action": "end"})

    def test_command_cannot_acquire_next_round_between_open_and_write(self):
        self.command("create", "Harbor")
        database = self.workspace.path / "gdd-projects" / "Harbor" / DATABASE
        baseline = database.read_bytes()
        request = Instance.request

        def release(instance, method, route, *args, **kwargs):
            result = request(instance, method, route, *args, **kwargs)
            if route == OPEN_ROUTE:
                self.end()
            return result

        with patch.object(Instance, "request", release):
            for args in [("executor", "Harbor", "codex"), ("chat", "Harbor", "Input"),
                         ("options", "Harbor", "research", "skip")]:
                with self.subTest(command=args[0]):
                    self.command(*args, expected="round_ended")
                    self.assertIsNone(self.desktop.rounds.operator)
                    self.assertEqual(database.read_bytes(), baseline)
        self.assertEqual(self.command("executor", "Harbor")["executor"], "opencode")

    def test_late_post_body_receives_the_original_round_denial(self):
        # ADR-0035: Windows may abort an early response if the body is still in flight.
        client = self.desktop.instance.command()
        self.end()
        rejected = Event()
        enter = self.desktop.rounds.enter
        send = HTTPConnection.send

        def expired(*args, **kwargs):
            try:
                return enter(*args, **kwargs)
            finally:
                rejected.set()

        def split(connection, packet):
            if isinstance(packet, bytes) and packet.startswith(b"{"):
                self.assertTrue(rejected.wait(3))
            return send(connection, packet)

        with (patch.object(self.desktop.rounds, "enter", expired), patch.object(HTTPConnection, "send", split),
              patch.object(WorkspaceHandler, "_route", side_effect=AssertionError("Unexpected routing")),
              self.assertRaises(ProjectError) as failure):
            client.request("POST", OPEN_ROUTE, {"name": "Harbor"})
        self.assertEqual(failure.exception.code, "round_ended")
        self.assertIsNone(self.desktop.rounds.operator)

    def test_local_commands_keep_access_without_displacing_an_invited_operator(self):
        self.command("create", "Harbor")
        self.end()
        self.request(rounds.STATUS, **self.browser())
        subject = self.desktop.rounds.operator
        self.assertNotIn(subject, (None, rounds.LOCAL))
        self.command("create", "Second")
        for args in [("open", "Harbor"), ("list",), ("chat-history", "Harbor"), ("events", "Harbor", "--snapshot")]:
            result = self.command(*args)
            self.assertNotEqual(result.get("role"), "observer")
        self.assertEqual(self.desktop.instance.request("GET", rounds.STATUS)["role"], "operator")
        self.assertEqual(self.desktop.rounds.operator, subject)

    def test_native_probe_cannot_open_consent_after_release(self):
        def finish(*args):
            self.end()
            return False

        with (patch.object(login, "_installed_executable", return_value=nullcontext("fake.exe")),
              patch.object(login, "instance_directory", return_value=self.workspace.path),
              patch.object(login, "profile", return_value=nullcontext(self.workspace.path)),
              patch.object(login, "_environment", return_value={}),
              patch.object(login, "_has_login", side_effect=finish) as probe,
              patch.object(login.subprocess, "run") as native):
            self.command("opencode-login", expected="round_ended")
            probe.assert_called_once()
            native.assert_not_called()
            self.assertIsNone(self.desktop.rounds.operator)

    def test_waiting_status_and_consent_neither_block_handoff_nor_start_native_work(self):
        instance = self.desktop.instance
        window = self.desktop.execution.login
        for method, body in (("GET", None), ("POST", {})):
            waiting, resume = Event(), Event()

            @contextmanager
            def queue():
                waiting.set()
                if not resume.wait(5):
                    raise AssertionError("A queued login blocked release.")
                yield

            with (self.subTest(method=method), patch.object(window, "lock", queue()),
                  patch.object(login, "_installed_executable") as executable,
                  patch.object(login.subprocess, "Popen") as launch,
                  ThreadPoolExecutor(2) as threads):
                queued = threads.submit(instance.request, method, login.WORKSPACE_ROUTE, body)
                try:
                    self.assertTrue(waiting.wait(3))
                    threads.submit(self.end).result(timeout=3)
                finally:
                    resume.set()
                with self.assertRaises(ProjectError) as denied:
                    queued.result(timeout=3)
                self.assertEqual(denied.exception.code, "round_ended")
                executable.assert_not_called()
                launch.assert_not_called()
                self.assertIsNone(self.desktop.rounds.operator)

    def test_probe_rechecks_before_start_and_after_native_result(self):
        def finish(*args):
            self.end()
            return {}

        instance = self.desktop.instance
        with (patch.object(login, "_installed_executable", return_value=nullcontext("fake.exe")),
              patch.object(login, "instance_directory", return_value=self.workspace.path),
              patch.object(login, "profile", return_value=nullcontext(self.workspace.path)),
              patch.object(login, "_environment", side_effect=finish) as environment,
              patch.object(login, "_has_login") as probe):
            for target in ("browser", "cli"):
                with self.subTest(target=target):
                    if target == "cli":
                        self.command("opencode-login", expected="round_ended")
                    else:
                        with self.assertRaises(ProjectError) as denied:
                            instance.request("GET", login.WORKSPACE_ROUTE)
                        self.assertEqual(denied.exception.code, "round_ended")
                    probe.assert_not_called()
                    self.assertIsNone(self.desktop.rounds.operator)
            environment.side_effect = None
            environment.return_value = {}
            probe.side_effect = lambda *args: (self.end(), True)[1]
            with self.assertRaises(ProjectError) as denied:
                instance.request("GET", login.WORKSPACE_ROUTE)
            self.assertEqual(denied.exception.code, "round_ended")
            probe.assert_called_once()
            self.assertIsNone(self.desktop.rounds.operator)

    def test_delayed_browser_login_child_does_not_reenter(self):
        with patch.object(login.subprocess, "Popen") as child:
            self.desktop.instance.request("POST", login.WORKSPACE_ROUTE, {})
            environment = child.call_args.kwargs["env"]
            self.end()
            with patch.dict(os.environ, environment), patch.object(login, "open_workspace_login") as native:
                self.command("opencode-login", expected="round_ended")
                native.assert_not_called()
                self.assertIsNone(self.desktop.rounds.operator)
