from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench.gds_sources import DesignInput
from workbench.rule_check_documents import inspect_structure


def gdd(text):
    return DesignInput("gdd.txt", text.encode("utf-8"), "utf-8", text)


class DocumentChecks(unittest.TestCase):
    def test_active_attachment_writer_blocks_capture_even_when_bytes_are_unchanged(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            attachment = project / "map.png"
            original = b"\x89PNG\x00\xff"
            attachment.write_bytes(original)
            inputs = (gdd("# Harbor\nFollow this [map](map.png).\n"),)
            before, _ = inspect_structure(project, "draft", inputs)
            self.assertEqual(before["status"], "pass")
            with attachment.open("r+b") as writer:
                writer.write(original)
                writer.flush()
                blocked, _ = inspect_structure(project, "draft", inputs)
            self.assertEqual(blocked["status"], "pending")
            finding, = blocked["findings"]
            self.assertEqual((finding["code"], finding["target"]), ("unreadable_file", "map.png"))
            self.assertEqual([item["name"] for item in blocked["documents"]], ["gdd.txt"])
            after, _ = inspect_structure(project, "draft", inputs)
            self.assertEqual(after, before)

    def test_checks_frozen_file_and_anchor_without_reading_outside_project(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "details.md").write_text("# 雾港\n正文\n", encoding="utf-8")
            text = "# 游戏\n剧情 [详情](details.md#雾港) [丢失](missing.txt) [越界](../outside.txt)\n"
            report, _ = inspect_structure(project, "draft", (gdd(text),))
            self.assertEqual("issue", report["status"])
            self.assertEqual({"resolved_reference", "missing_file", "outside_project"},
                             {item["code"] for item in report["findings"]})
            for finding in report["findings"]:
                ref = finding["sources"][0]
                self.assertEqual(ref["excerpt"], text[ref["start"]:ref["end"]])
                self.assertEqual(2, ref["line"])
            self.assertEqual("pass", inspect_structure(project, "draft", (gdd(
                "# 游戏\n剧情 [详情](details.md#雾港)\n"
            ),))[0]["status"])

    def test_balanced_local_link_destination_preserves_full_file_name_and_scope(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            filename = "rules(新版).md"
            (project / filename).write_text("# 原件\n规则内容。\n", encoding="utf-8")
            text = '[规则](rules(新版).md) [锚点](rules(新版).md#原件 "说明")\n'
            report, _ = inspect_structure(project, "draft", (gdd(text),))
            self.assertEqual("pass", report["status"])
            self.assertEqual([filename, filename + "#原件"], [item["target"] for item in report["findings"]])
            for item in report["findings"]:
                ref = item["sources"][0]
                self.assertEqual(item["target"], text[ref["start"]:ref["end"]])
            outside, _ = inspect_structure(project, "draft", (gdd("[越界](../rules(新版).md)\n"),))
            self.assertEqual("outside_project", outside["findings"][0]["code"])

    def test_markdown_parenthesis_escapes_preserve_literal_percent_encoded_anchor_data(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            rules = project / "rules.md"
            rules.write_text('<a id="note(v2)"></a>\n规则正文。\n', encoding="utf-8")
            document = (
                "[普通](rules.md#note(v2))\n"
                r"[锚点](rules.md#note\(v2\))" "\n"
                "[字面反斜线](rules.md#note%5C%28v2%5C%29)\n"
                r"[不存在的锚点](rules.md#missing\(v3\))" "\n"
                r"[不存在的文件](missing.md#note\(v2\))" "\n"
            )
            report, _ = inspect_structure(project, "draft", (gdd(document),))
            self.assertEqual(
                ["resolved_reference", "resolved_reference", "missing_anchor", "missing_anchor", "missing_file"],
                [item["code"] for item in report["findings"]],
            )
            quoted = report["findings"][1]["sources"][0]
            self.assertEqual(r"rules.md#note\(v2\)", document[quoted["start"]:quoted["end"]])

            rules.write_text('<a id="note(v2)"></a>\n' + r'<a id="note\(v2\)"></a>' + "\n", encoding="utf-8")
            encoded, _ = inspect_structure(project, "draft", (gdd("[字面反斜线](rules.md#note%5C%28v2%5C%29)\n"),))
            self.assertEqual("resolved_reference", encoded["findings"][0]["code"])

    def test_linked_textual_table_promise_requires_actual_referenced_table(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            attachment = project / "rewards.md"
            original = "奖励按[附表](rewards.md)结算。\n"
            attachment.write_text("# 附表\n只有普通正文。\n", encoding="utf-8")
            report, _ = inspect_structure(project, "draft", (gdd(original),))
            self.assertEqual("issue", report["status"])
            self.assertEqual(["missing_table"], [item["code"] for item in report["findings"]])
            self.assertEqual(original.strip(), report["findings"][0]["sources"][0]["excerpt"])
            attachment.write_text("# 附表\n项目 | 价格\n船票 | 2\n", encoding="utf-8")
            report, _ = inspect_structure(project, "draft", (gdd(original),))
            self.assertEqual("pass", report["status"])
            self.assertEqual("resolved_table", report["findings"][0]["code"])
            self.assertEqual("船票 | 2", report["findings"][0]["sources"][1]["excerpt"])

    def test_unknown_reference_pending_and_examples_ignored(self):
        checks, _ = inspect_structure(None, "draft", (gdd(
            "# GDD\n\x60\x60\x60md\n[Example](missing.md)\n\x60\x60\x60\nPlay [here][ref].\n"
        ),))
        self.assertEqual("pending", checks["status"])
        self.assertEqual(["undefined_reference"], [item["code"] for item in checks["findings"]])

    def test_plain_chinese_table_dependency_requires_table_not_same_named_heading(self):
        for incomplete in (
            "奖励按附表结算。\n",
            "奖励按附表结算。\n\n## 附表\n正文。\n",
            "奖励按附表结算。\n\n## 其他表\n| 项目 | 价格 |\n| --- | --- |\n| 船票 | 2 |\n",
            "奖励按附表结算。\n\n## 附表\n| 项目 | 价格 |\n| --- | --- |\n",
        ):
            with self.subTest(incomplete=incomplete):
                result, _ = inspect_structure(None, "draft", (gdd(incomplete),))
                self.assertEqual("issue", result["status"])
                entry = result["findings"][0]
                self.assertEqual("missing_table", entry["code"])
                self.assertEqual("奖励按附表结算。", entry["sources"][0]["excerpt"])
        complete = "奖励按附表结算。\n\n附表：\n项目 | 价格\n船票 | 2\n"
        result, _ = inspect_structure(None, "draft", (gdd(complete),))
        self.assertEqual("pass", result["status"])
        self.assertEqual(["奖励按附表结算。", "船票 | 2"], [ref["excerpt"] for ref in result["findings"][0]["sources"]])

    def test_code_delimited_table_name_is_required_but_code_example_is_not(self):
        text = "设计正文。\n必需表：\x60附表\x60\n\x60必需表：示例\x60\n\x60\x60\x60txt\n必需表：示例\n\x60\x60\x60\n"
        result, _ = inspect_structure(None, "draft", (gdd(text),))
        self.assertEqual([("missing_table", "附表")], [(item["code"], item["target"]) for item in result["findings"]])
        self.assertEqual("必需表：\x60附表\x60", result["findings"][0]["sources"][0]["excerpt"])

    def test_repeated_table_captions_list_each_candidate_and_anchor_selects_exact_one(self):
        text = (
            "必需表：\x60附表\x60\n# 附表\n| 奖励 | 金额 |\n| --- | --- |\n| 港口 | 2 |\n\n"
            "# 附表\n| 奖励 | 金额 |\n| --- | --- |\n| 港口 | 3 |\n"
        )
        report, _ = inspect_structure(None, "draft", (gdd(text),))
        self.assertEqual("pending", report["status"])
        item = report["findings"][0]
        self.assertEqual("ambiguous_table", item["code"])
        self.assertEqual([1, 5, 10], [ref["line"] for ref in item["sources"]])
        anchored = text.replace("\x60附表\x60", "#附表-1", 1)
        report, _ = inspect_structure(None, "draft", (gdd(anchored),))
        self.assertEqual("pass", report["status"])
        self.assertEqual([1, 10], [ref["line"] for ref in report["findings"][0]["sources"]])

    def test_explicit_table_anchor_must_target_its_exact_table(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            contents = "# Prize table\nOrdinary prose.\n# Other table\n| Prize | Amount |\n| --- | --- |\n| Ticket | 2 |\n"
            (project / "rewards.md").write_text(contents, encoding="utf-8")
            missing, _ = inspect_structure(project, "draft", (gdd("Required table: rewards.md#prize-table\n"),))
            self.assertEqual("missing_table", missing["findings"][0]["code"])
            proven, _ = inspect_structure(project, "draft", (gdd("Required table: rewards.md#other-table\n"),))
            self.assertEqual("resolved_table", proven["findings"][0]["code"])

    def test_required_csv_needs_a_real_row_inside_project(self):
        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "rewards.csv").write_text("item,amount\nharbor,2\n", encoding="utf-8")
            report, _ = inspect_structure(project, "draft", (gdd("Required table: rewards.csv\n"),))
            self.assertEqual("pass", report["status"])
            self.assertEqual("harbor,2", report["findings"][0]["sources"][1]["excerpt"])
            report, _ = inspect_structure(project, "draft", (gdd("Required table: ../rewards.csv\n"),))
            self.assertEqual("outside_project", report["findings"][0]["code"])

    def test_missing_source_pending(self):
        checks, _ = inspect_structure(None, None, ())
        self.assertEqual(("applicable", "pending"), (checks["applicability"], checks["status"]))
