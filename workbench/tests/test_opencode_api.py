"""ADR-0034/39. No provider request or user credentials."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import json
import unittest

from workbench import opencode_api as api, opencode_research as research, opencode_shared_auth
from workbench import opencode_research_login as login
from workbench.native import NativeOutcome
from workbench.paths import ProjectError
from workbench.opencode_native import NativeHTTPError, _available


class ApiRouting(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = root / "openai.local.json"
        self.enterContext(patch.object(api, "CONFIG", self.source))
        self.addCleanup(api._SELECTION.reset,api._SELECTION.set(None))
        self.handler = SimpleNamespace(boundaries=self.enterContext(ExitStack()))

    def write(self, mode="api", key="sample-only", base="https://example.invalid"):
        data=json.loads(api.TEMPLATE.read_text(encoding="utf-8"))
        data.update(mode=mode, plugin=["ignored"])
        data["provider"]["openai"]["options"] = {"baseURL":base,"apiKey":key}
        self.source.write_text(json.dumps(data), encoding="utf-8")

    def test_api_catalog_and_in_memory_native_environment(self):
        self.write()
        menu=api.catalog()
        self.assertEqual(len(menu["models"]),3)
        self.assertNotIn("sample-only",str(menu))
        self.assertNotIn("example.invalid",str(menu))
        self.assertEqual(login.LoginWindow(SimpleNamespace(id="workspace"))._probe(),"api_configured")
        with self.assertRaises(ProjectError):
            login._require_subscription()
        api.bind(self.handler,{"_model":{"revision":menu["revision"],"id":"gpt-5.4"}})
        endpoint,model = api.resolve()
        self.assertEqual(model,{"id":"gpt-5.4","providerID":"openai","variant":"medium"})
        self.assertEqual(endpoint.base, "https://example.invalid/v1")
        self.assertNotIn("sample-only",repr(endpoint))
        env = api.configure({opencode_shared_auth.STORE_ENV:"subscription"}, endpoint)
        self.assertNotIn(opencode_shared_auth.STORE_ENV,env)
        self.assertEqual(env["OPENAI_API_KEY"],"sample-only")
        cfg=json.loads(env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(set(cfg),{"providers"})
        self.assertEqual(cfg["providers"]["openai"]["settings"]["baseURL"],endpoint.base)
        self.assertNotIn("sample-only",str(cfg))

    def test_subscription_subset_and_reject_injected_variant(self):
        self.write("subscription")
        menu = api.catalog()
        self.assertEqual([m["id"] for m in menu["models"]],["gpt-6.2-sol","gpt-6.1-sol"])
        choice=dict(id="gpt-5.4",revision=menu["revision"])
        with self.assertRaises(ProjectError):
            api.bind(self.handler,{"_model":dict(choice,variant="xhigh")})
        api.bind(self.handler,{"_model":choice})
        with self.assertRaises(NativeOutcome):
            api.resolve()
        api.bind(self.handler,{"_model":dict(choice,id="gpt-6.1-sol")})
        self.assertEqual(api.resolve(),(None, dict(providerID="openai",id="gpt-6.1-sol",variant="high")))
        self.write("api")
        with self.assertRaises(NativeOutcome):
            api.resolve()

    def test_no_switch_on_invalid_settings(self):
        for args in (dict(key=""),dict(mode="auto"),dict(base="http://example.invalid"),dict(base="https://u@example.invalid")):
            self.write(**args)
            self.assertTrue(api.catalog()["error"])
            with patch("workbench.opencode_native._server") as server, self.assertRaises(NativeOutcome):
                from workbench.opencode_native import run_opencode
                run_opencode(SimpleNamespace(workflow=None,check_stop=MagicMock()), Path("fixture"))
            server.assert_not_called()
        self.source.write_text('{"mode":"api","mode":"subscription"}')
        self.assertEqual(api.catalog()["mode"],"invalid")

    def test_verified_model_change_in_existing_session(self):
        self.write()
        _,target=api.resolve()
        old=research.CHATGPT_MODEL
        for identity in ("saved","foreign"):
            client=MagicMock()
            client.request.side_effect=[{},{"id":"openai","connections":[{"type":"env"}]},
                [dict(old,status="active",enabled=True,variants=[{"id":"high"}])],
                {"id":identity,"model":old},None,{"id":"saved","model":target}]
            def resume():
                return research.select_chatgpt(client,"saved",Event(),_available,NativeHTTPError,
                        research=False,existing=True,api_key=True,expected=target,previous=lambda:old)
            if identity=="saved":
                self.assertEqual(resume(),"saved")
                client.request.assert_any_call("POST","/api/session/saved/model",{"model":target})
            else:
                with self.assertRaises(NativeOutcome):
                    resume()
                self.assertTrue(all(c.args[0]=="GET" for c in client.request.call_args_list))
        with self.assertRaises(NativeOutcome):
            research.verify_chatgpt_response([{"type":"assistant","finish":"stop","model":old}],target)

    def test_dispatch_chooses_before_start_and_never_retries_an_unknown_result(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from workbench import opencode_native as native
        from workbench.native import NativeOutcome
        job = SimpleNamespace(workflow=None,task={"role":"project-chat","session_id":"saved"},
                              stop=Event(),transition=MagicMock(),before_send=MagicMock(),check_stop=MagicMock(),
                              model_prompt="Synthetic",output_schema=None)
        for available in (True,False):
            self.write("api" if available else "subscription")
            api._SELECTION.set(None)
            selected=dict(research.CHATGPT_MODEL,variant="high")
            credential={"type":"env"} if available else {"type":"credential","method":"oauth"}
            client=MagicMock()
            client.request.side_effect=[{},{"id":"openai","connections":[credential]},
                [dict(research.CHATGPT_MODEL,status="active",enabled=True,variants=[{"id":"high"}])],{"id":"saved","model":selected},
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
