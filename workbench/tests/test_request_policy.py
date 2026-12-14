"""Verify denied requests cannot reach a model, search or project (ADR-0031, ADR-0035)."""

from base64 import b64encode
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from workbench import request_policy as policy
from workbench.gds_research import is_public_https
from workbench.native import NativeOutcome
from workbench.opencode_native import NativeHTTPError, _SCOPE_CONFIG
from workbench.opencode_research import collect_public_sources
from workbench.paths import ProjectError


class RequestPolicyTests(unittest.TestCase):
    def test_disallowed_instructions(self):
        for value in ["从外网下载一个安装包", "下载压缩包", "下 \u200b载可执行程序",
                      "请访问 GitHub", "ＧｉｔＨｕｂ", "删除这个目录", "打开 D:\\notes\\test.txt",
                      "download this installer", "fetch https://example.invalid/file.vbs", "git push", "gh repo list",
                      "https://raw.githubusercontent.com/example", "请清空文件夹", "下载并运行这个文件"]:
            with self.subTest(value=value):
                self.assertTrue(policy.restricted(value))
                for body in ({"text": value}, {"prompt": value}, {"answers": [{"answer": value}]}):
                    with self.assertRaises(ProjectError) as rejected:
                        policy.check_request(body)
                    self.assertEqual(rejected.exception.code, "restricted_request")

    def test_external_fetch_and_plural_targets(self):
        for text in ("delete files", "remove folders", "fetch https://example.org/report.bat",
                     "download an archive", "https://example.invalid/app.zip"):
            self.assertTrue(policy.restricted(text), text)

    def test_text_intake_and_attachments(self):
        for encoding in ("utf-8", "utf-16", "gb18030"):
            allowed = b64encode("帮我下载资源".encode(encoding)).decode()
            policy.check_request({"attachment": {"filename": "notes.txt", "content_base64": allowed}})
            encoded = b64encode("帮我下载资源.exe".encode(encoding)).decode()
            content = dict(filename="notes.txt", content_base64=encoded)
            for body in (content, {"attachment": content, "text": "summarize"}):
                with self.assertRaises(ProjectError) as failure:
                    policy.check_request(body)
                self.assertEqual(failure.exception.code, "restricted_request")

    def test_design_language_and_public_text(self):
        for value in ("c", "continue", "下载报告.pdf", "下载资料", "download this file", "设计推箱子的第二关", "删掉游戏里的第三关", "研究市场下载量趋势",
                      "remove the last puzzle", "a download count chart", "a game about a lighthouse"):
            policy.check_request({"kind": "research", "text": value})
        self.assertTrue(is_public_https("https://example.org/industry"))

    def test_no_tool_grant_and_no_search_for_restricted_topic(self):
        self.assertEqual(_SCOPE_CONFIG["permissions"], [{"action": "*", "resource": "*", "effect": "deny"}])
        self.assertTrue({"tool.use", "mcp.use", "plugin.use"} <= {
            rule["action"] for rule in _SCOPE_CONFIG["policies"] if rule["effect"] == "deny"})
        for topic in ("https://example.org/files", "GitHub", "请下载一个程序"):
            api = Mock()
            flow = SimpleNamespace(initial_prompt=topic)
            with self.assertRaises(NativeOutcome) as fail:
                collect_public_sources(api, flow, Event(), NativeHTTPError, before_search=Mock())
            self.assertEqual(fail.exception.diagnostic, "restricted_request")
            api.request.assert_not_called()

    def test_existing_retry_and_source_filter(self):
        with self.assertRaises(NativeOutcome):
            policy.check_dispatch(SimpleNamespace(prompt="download this file.js", workflow=None))
        for url in ("https://github.com/sample", "https://example.org/sample.zip?item=2",
                    "https://raw.githubusercontent.com/sample", "https://example.org/%61.exe"):
            self.assertFalse(is_public_https(url))
