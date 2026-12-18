"""ADR-0047: account for every structural block without promoting suggestions."""
from copy import deepcopy
from unittest import TestCase

from workbench.mechanics_coverage import coverage,hints
from workbench.tests.test_mechanics_feedback import fixture,project,TEXT
from workbench.tests.test_mechanics_patch import source


class Coverage(TestCase):
    def test_exact_lines_and_context_without_assumed_missing_rules(self):
        text = TEXT+"\n\n# Notes\n- Check order\n| Key | Value |\n| --- | --- |\n| X | Y |"
        doc = source(text)
        saved = project(fixture(),text)
        original = deepcopy(saved)
        facts = {f["id"]:f for group in saved["mechanisms"] for f in group["facts"]}
        meta = dict(id=doc.source_id,revision=doc.revision,sha256=doc.document.sha256)
        rows = coverage(meta,doc.document,facts)
        self.assertEqual([row["status"] for row in rows],
            ["partial","context","uncovered","context","context","uncovered"])
        self.assertEqual(rows[0]["pending"],[2])
        self.assertIn("Check order",rows[2]["excerpt"])
        self.assertEqual(len({row["id"] for row in rows}),len(rows))
        questions = hints(saved["mechanisms"])
        self.assertEqual(questions[1],dict(mechanism="energy",normal=["turn","fill"],
                                         boundary=[],persistent=["fill"]))
        self.assertEqual(saved,original)
        # Exact offsets cannot be credited to another physical line or revision.
        for row in facts.values():
            for ref in row["sources"]:
                ref["revision"] += 1
        self.assertEqual(coverage(meta,doc.document,facts)[0]["status"],"uncovered")

    def test_full_line_uses_unicode_offsets_and_excludes_blanks(self):
        text = "\r\n𠮷 Ready\r\n"
        doc = source(text)
        meta = dict(id=doc.source_id,revision=doc.revision,sha256=doc.document.sha256)
        ref = dict(source_id=doc.source_id,revision=doc.revision,sha256=doc.document.sha256,
                   line=2,start=2,end=9,excerpt="𠮷 Ready")
        facts = {"x":dict(sources=[ref])}
        row, = coverage(meta,doc.document,facts)
        self.assertEqual(row["status"],"cited")
        ref["line"] = 1
        self.assertEqual(coverage(meta,doc.document,facts)[0]["status"],"uncovered")
