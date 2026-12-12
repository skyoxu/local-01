"""Verify conversation action placement on the served Windows workbench (AD-2, AD-5)."""

from contextlib import closing
from html.parser import HTMLParser
from http.client import HTTPConnection
import unittest

from workbench.tests import test_project_chat as fixtures


class WorkbenchElements(HTMLParser):
    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
                 "track", "wbr"}

    def __init__(self):
        super().__init__()
        self.parents = []
        self.by_id = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        identity = attrs.get("id")
        if identity:
            if identity in self.by_id:
                raise AssertionError(f"Duplicate DOM control: {identity}")
            self.by_id[identity] = (tuple(parent for _, parent in self.parents if parent), attrs)
        if tag not in self.VOID_TAGS:
            self.parents.append((tag, identity))

    def handle_endtag(self, tag):
        if not self.parents or self.parents[-1][0] != tag:
            raise AssertionError(f"Unexpected closing tag: {tag}")
        self.parents.pop()


class ProjectChatPanelTests(unittest.TestCase):
    setUp = fixtures.ProjectChatTests.setUp
    service = fixtures.ProjectChatTests.service

    def test_project_actions_have_one_dom_owner_in_chat_and_keep_manual_h1(self):
        with self.service(None) as instance, closing(HTTPConnection("127.0.0.1", instance.port, timeout=5)) as http:
            http.request("GET", "/")
            response = http.getresponse()
            self.assertEqual(response.status, 200)
            parsed = WorkbenchElements()
            parsed.feed(response.read().decode("utf-8"))
            self.assertFalse(parsed.parents)
        groups = {
            "material": ("source-name", "design-preview", "intake-message", "txt-form", "text-source-form", "transcript"),
            "interview": ("interview-panel", "interview-reply", "interview-history"),
            "workflow": ("gds-workflow", "gds-source", "execution-form", "execution-note"),
            "checks": ("mechanics-form", "pillar-form", "design-portfolio", "rule-checks", "rule-check-output"),
            "handoff": ("handoff-review", "handoff-prepare", "handoff-confirm", "handoff-confirmation-receipt",
                        "handoff-return-form", "handoff-defer-form", "handoff-export", "handoff-export-status"),
            "tasks": ("execution-lookup", "execution-tasks", "execution-older", "execution-receipt"),
            "options": ("project-options", "executor-controls", "executor-choice"),
        }
        for group, controls in groups.items():
            for identity in controls:
                with self.subTest(control=identity):
                    parents, _ = parsed.by_id[identity]
                    self.assertIn("project-chat", parents)
                    self.assertIn("project-view", parents)
                    self.assertIn("project-chat-action-" + group, parents)
        self.assertNotIn("execution-form", parsed.by_id["gds-workflow"][0])
        self.assertNotIn("project-chat", parsed.by_id["initialize"][0])
        self.assertEqual(parsed.by_id["sidebar"][0], ("workspace",))
        self.assertEqual(parsed.by_id["project-chat-children"][0], ("workspace",))
        child_parents, child_input = parsed.by_id["project-chat-child-text"]
        self.assertIn("project-chat-children", child_parents)
        self.assertNotIn("project-chat", child_parents)
        self.assertNotIn("disabled", child_input)
        self.assertEqual(parsed.by_id["project-summary"][0], ("workspace", "sidebar"))
        self.assertEqual(parsed.by_id["summary"][0], ("workspace", "sidebar", "project-summary"))
        self.assertNotIn("hidden", parsed.by_id["summary"][1])
        order = list(parsed.by_id)
        self.assertLess(order.index("projects"), order.index("project-summary"))
        self.assertEqual(parsed.by_id["toggle-sidebar"][1]["aria-controls"], "project-navigation")
        _, confirmation = parsed.by_id["handoff-confirm"]
        self.assertEqual(confirmation["type"], "button")
        self.assertIn("disabled", confirmation)
        self.assertEqual(parsed.by_id["project-chat-recovery"][1]["href"], "#execution-tasks")
