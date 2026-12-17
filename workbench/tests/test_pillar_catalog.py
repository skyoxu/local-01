"""ADR-0044. Project identity is separate from the original citation and revision."""
import unittest

from workbench.pillar_catalog import catalog
from workbench import save_evidence as ledger


class CatalogTests(unittest.TestCase):
    def test_project_and_revision_identity(self):
        before = "## 设计支柱\n- **预知代价**：先知道风险。\n  - 观察：能否解释失败？\n- 探索：保留线索。"
        after = "# New\n## 2. 核心设计支柱\n- 探索：保留线索。\n- **预知代价**：行动前公布代价。"
        a, b = catalog("one", before), catalog("one", after)
        self.assertEqual(a["pillar:2"]["title"], "预知代价")
        self.assertEqual(a["pillar:2"]["pillar_id"], b["pillar:4"]["pillar_id"])
        self.assertEqual(a["pillar:4"]["pillar_id"], b["pillar:3"]["pillar_id"])
        self.assertNotEqual(a["pillar:2"]["content_hash"], b["pillar:4"]["content_hash"])
        self.assertNotEqual(a["pillar:2"]["pillar_id"], catalog("two", before)["pillar:2"]["pillar_id"])
        self.assertEqual(catalog("one", "## 核心体验\n- 风险"), {})

    def test_duplicate_titles(self):
        original = "## 设计支柱\n- 文本：甲\n- 文本：乙\n- 文本：乙"
        rows = catalog("one", original)
        self.assertEqual(len({x["pillar_id"] for x in rows.values()}), 3)
        self.assertEqual(rows, catalog("one", original))

    def test_previous_reviews_read_only(self):
        job = dict(kind="pillars", rule_hash=ledger.digest(ledger.PREVIOUS_PILLAR_RULES), state="completed")
        self.assertNotEqual(job["rule_hash"], ledger.rules("pillars"))
        self.assertTrue(ledger.readable_rules(job))
        self.assertFalse(ledger.readable_rules(dict(job, state="pending")))
        self.assertFalse(ledger.readable_rules(dict(job, rule_hash="unknown")))
