"""ADR-0034/38. No provider request or user credentials."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import MagicMock, patch
import json
import unittest

from workbench import opencode_api as api, opencode_research as research, opencode_shared_auth
from workbench.opencode_native import NativeHTTPError, _available


class ApiRouting(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = root / "openai.local.json"
        self.enterContext(patch.object(api, "CONFIG", self.source))
        self.conn = self.enterContext(patch.object(api, "HTTPSConnection")).return_value
        self.response = self.conn.getresponse.return_value.__enter__.return_value
        self.response.status = 200
        self.response.read.return_value = json.dumps({"data":[research.CHATGPT_MODEL]}).encode()

    def write(self, base="https://example.invalid", key="sample-only"):
        self.source.write_text(json.dumps({"plugin":["ignored"],"provider":{"openai":{
            "options":{"baseURL":base,"apiKey":key}}}}), encoding="utf-8")

    def test_probe_and_in_memory_native_environment(self):
        self.write()
        endpoint = api.choose()
        self.assertEqual(endpoint.base, "https://example.invalid/v1")
        self.assertNotIn("sample-only",repr(endpoint))
        self.conn.request.assert_called_once_with("GET","/v1/models",
            headers={"Authorization":"Bearer sample-only","Accept":"application/json"})
        env = api.configure({opencode_shared_auth.STORE_ENV:"subscription"}, endpoint)
        self.assertNotIn(opencode_shared_auth.STORE_ENV, env)
        self.assertEqual(env["OPENAI_API_KEY"], "sample-only")
        self.assertEqual(json.loads(env["OPENCODE_CONFIG_CONTENT"]),
            {"providers":{"openai":{"settings":{"baseURL":endpoint.base}}}})
        self.write("https://example.invalid/custom/v1/")
        self.assertTrue(api.choose())
        self.assertEqual(self.conn.request.call_args.args[1],"/custom/v1/models")

    def test_missing_invalid_or_unavailable_uses_subscription_before_dispatch(self):
        self.assertIsNone(api.choose())
        self.write(key="")
        self.assertIsNone(api.choose())
        for url in ["http://example.invalid","https://user@example.invalid","https://example.invalid/?a=1"]:
            self.write(url)
            self.assertIsNone(api.choose())
        self.conn.request.assert_not_called()
        self.write()
        self.response.status=302
        self.assertIsNone(api.choose())
        self.conn.request.assert_called_once()
        self.response.status=200
        self.response.read.return_value=b'{"data":[]}'
        self.assertIsNone(api.choose())
        self.conn.request.side_effect=TimeoutError()
        self.assertIsNone(api.choose())

    def test_dispatch_chooses_before_start_and_never_retries_an_unknown_result(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from workbench import opencode_native as native
        from workbench.native import NativeOutcome
        self.write()
        job = SimpleNamespace(workflow=None,task={"role":"project-chat","session_id":"saved"},
                              stop=Event(),transition=MagicMock(),before_send=MagicMock(),check_stop=MagicMock(),
                              model_prompt="Synthetic",output_schema=None)
        for available in (True,False):
            self.response.status=200 if available else 401
            credential={"type":"env"} if available else {"type":"credential","method":"oauth"}
            client=MagicMock()
            client.request.side_effect=[{},{"id":"openai","connections":[credential]},
                [dict(research.CHATGPT_MODEL,status="active",enabled=True)],{"id":"saved","model":research.CHATGPT_MODEL},
                {"id":"unconfirmed"}]
            with patch.object(native,"_server",return_value=nullcontext(client)) as launch, patch.object(
                    native,"_native_session"), patch.object(native,"_ready_scope"), patch.object(
                    native,"_messages",return_value=[]), patch.object(native.opencode_receipts,"prepare"):
                with self.assertRaises(NativeOutcome) as exc:
                    native.run_opencode(job,Path("fixture"))
                self.assertEqual(exc.exception.diagnostic, "outcome_unknown")
                launch.assert_called_once()
                self.assertEqual(len(launch.call_args.args),4 if available else 3)
                self.assertEqual(sum(c.args[0]=="POST" for c in client.request.call_args_list),1)

    def test_native_binding_for_api_and_oauth(self):
        for use_api, connection in [(True,{"type":"env"}),(False,{"type":"credential","method":"oauth"})]:
            native = MagicMock()
            native.request.side_effect = [{},{"id":"openai","connections":[connection]},
                [dict(research.CHATGPT_MODEL,status="active",enabled=True)],
                {"id":"previous","model":research.CHATGPT_MODEL}]
            sid = research.select_chatgpt(native,"previous",Event(),_available,NativeHTTPError,
                                          research=True,existing=True,api_key=use_api)
            self.assertEqual(sid, "previous")
            self.assertTrue(all(c.args[0]=="GET" for c in native.request.call_args_list))
