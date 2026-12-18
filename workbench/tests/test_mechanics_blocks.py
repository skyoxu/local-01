"""ADR-0047: structural ownership and the hard, shared request limit."""
import json
from types import SimpleNamespace
from unittest import TestCase

from workbench import mechanics_blocks as blocks, mechanics_correction
from workbench.paths import ProjectError
from workbench.tests.test_mechanics_patch import source

TEXT = "# Title\n## Rules\nA\nB\n- One\n- Two\n| Name | Value |\n| -- | -- |\n| C | 4 |\n~~~js\n# literal\n\n- literal\n~~~"


class Structure(TestCase):
    def test_each_primary_block_once_and_context_is_local(self):
        lines = list(source(TEXT).lines())
        data = blocks.batch_plan(lines,range(1,len(lines)+1),target=12)
        self.assertEqual([r[1] for r in data["blocks"]],
            ["heading","heading","paragraph","list","list","table","table","table","code"])
        self.assertEqual(data["blocks"][-1][2:], [10,14])
        owners = []
        for start,end,left,right in data["batches"]:
            owners.extend(range(start,end+1))
            self.assertEqual(left,start-1 or None)
            self.assertEqual(right,end+1 if end<len(data["blocks"]) else None)
        self.assertEqual(owners,list(range(1,len(data["blocks"])+1)))
        self.assertEqual([r[2:] for r in blocks.batch_plan(lines,[3,4,6])["blocks"]],[[3,4],[6,6]])
        data = json.loads(source(TEXT).prompt("").split("\n",1)[1])
        moved = json.loads(source(TEXT.replace("- One","- New\n- One")).prompt("").split("\n",1)[1])
        self.assertEqual(data["blocks"][4][0],moved["blocks"][5][0])
        self.assertTrue(data["batches"])

    def test_index_never_displaces_correction_or_last_line(self):
        doc = source("alpha;beta\n"*650+"x"*208072+"\nfinal")
        prompt = doc.prompt("")
        self.assertIn("fragments",json.loads(prompt.split("\n",1)[1]))
        context = dict(errors=["bad row"],candidate="y"*22000)
        fixed = mechanics_correction.prompt(SimpleNamespace(mechanics=doc,mechanics_feedback=context,prompt=""))
        self.assertLessEqual(len(fixed.encode()),256*1024)
        self.assertIn("final",fixed)
        self.assertIn(context["candidate"],fixed)
        self.assertNotIn('"fragments":',fixed)
        with self.assertRaisesRegex(ProjectError,"256 KiB"):
            source("x"*262144).prompt("")


class Revision(TestCase):
    def rebase(self, text):
        from dataclasses import replace
        from workbench.mechanics_anchors import AnchorMap
        from workbench.mechanics_revisions import _rebase
        from workbench.tests.test_mechanics import TASK
        from workbench.tests.test_mechanics_feedback import fact
        old = source("## Rules\n- gain\n- spend\n- announce\n- independent")
        new = replace(source(text),revision=old.revision+1,source_id="9"*64)
        raw = dict(mechanisms=[dict(id="m",title="Rules",facts=[
            fact("gain","trigger",2,"gain"),fact("spend","result",3,"spend","gain"),
            fact("announce","feedback",4,"announce","spend"),fact("other","condition",5,"independent")
        ])],quantities=[])
        result = _rebase(old.project(TASK,json.dumps(raw)),AnchorMap(old,new))
        return result["mechanisms"][0]["facts"], result["review_lines"]

    def test_changed_list_element_and_its_consumers_only(self):
        rows, lines = self.rebase("## Rules\n- new\n- gain\n- changed\n- announce\n- independent")
        self.assertEqual(rows[0]["sources"][0]["line"],3)
        self.assertEqual(rows[0]["sources"][0]["source_id"],"9"*64)
        self.assertEqual(rows[1]["review_reason"],"anchor_changed")
        self.assertEqual(rows[2]["review_dependency"],"spend")
        self.assertNotIn("review_reason",rows[3])
        self.assertIn(5,lines)
        self.assertNotIn(6,lines)

    def test_duplicated_deleted_or_recontextualized_evidence_never_rebinds(self):
        rows,lines = self.rebase("## Rules\n- gain\n- gain\n- announce\n- independent")
        self.assertEqual(rows[0]["review_reason"],"anchor_ambiguous")
        self.assertTrue({2,3}.issubset(lines))
        self.assertFalse(rows[1]["sources"])
        rows,lines = self.rebase("## Other\n- gain\n- spend\n- announce\n- independent")
        self.assertTrue(all(not row["sources"] for row in rows))
        self.assertIn(5,lines)


class BudgetFallback(TestCase):
    def test_many_small_rows_remain_one_request_even_with_long_feedback(self):
        text = "".join(f"- run {i}, if x=4 move north.\n" for i in range(1800))
        doc = source(text)
        prompt = doc.prompt("", budget=128*1024)
        data = json.loads(prompt.split("\n",1)[1])
        self.assertLessEqual(len(prompt.encode()),256*1024)
        self.assertNotIn("blocks",data)
        self.assertEqual([n for a,b,_,_ in data["line_batches"] for n in range(a,b+1)],list(range(1,1801)))
        self.assertEqual([row[1] for row in data["lines"]],text.splitlines())
        context = dict(errors=["wrong location"],candidate="x"*24500)
        fixed = mechanics_correction.prompt(SimpleNamespace(mechanics=doc,mechanics_feedback=context,prompt=""))
        self.assertIn(context["candidate"],fixed)
        self.assertEqual(json.loads(fixed.split("\n")[1])["lines"],data["lines"])
        self.assertLessEqual(len(fixed.encode()),256*1024)

    def test_last_legacy_byte_remains_usable(self):
        from workbench.mechanics import _example,_INSTRUCTIONS,playable_model
        def size(doc):
            data = dict(example=_example(),selection=doc.metadata,focus=None,input_scope={"kind":"complete_gdd"},
                        lines=[[1,doc.document.text]])
            return len((_INSTRUCTIONS+playable_model.PROMPT+"\n"+json.dumps(
                data,ensure_ascii=False,separators=(",",":"))).encode())
        doc = source("x"*(256*1024-size(source(""))))
        self.assertEqual(len(doc.prompt("").encode()),256*1024)
        with self.assertRaisesRegex(ProjectError,"256 KiB"):
            source(doc.document.text+"!").prompt("")


class NestedList(TestCase):
    def test_parent_change_invalidates_descendants_only(self):
        from workbench.mechanics_anchors import AnchorMap
        text = "- 白天\n  - 恢复能量\n    - heal\n  - nearby\n- other\n  - unchanged"
        old = source(text)
        anchors = AnchorMap(old,source(text.replace("白天","夜晚")))
        for line in (2,3,4):
            self.assertEqual(anchors._number(line),(None,"anchor_changed"))
        self.assertEqual(anchors._number(6),(6,None))
        renamed = AnchorMap(old,source(text.replace("恢复能量","消耗能量")))
        self.assertEqual(renamed._number(3),(None,"anchor_changed"))
        self.assertEqual(renamed._number(4),(4,None))
        duplicate = AnchorMap(old,source(text.replace("unchanged","恢复能量")))
        self.assertEqual(duplicate._number(2),(2,None))

    def test_nested_intro_ends_on_dedent_and_preserves_outer_scope(self):
        from workbench.mechanics_anchors import AnchorMap
        text = "战斗：\n- 白天：\n\n  我方回合：\n  - 恢复能量\n  - 抽牌\n- 夜间休息\n探索：\n- 地图"
        for old, new, changed in (("白天", "正午", {2,4,5,6}), ("我方", "敌方", {4,5,6}),
                                  ("战斗", "决斗", {1,2,4,5,6,7})):
            anchors = AnchorMap(source(text), source(text.replace(old,new)))
            affected = {n for n in anchors.old.keys if anchors._number(n)[1]}
            self.assertEqual(affected, changed)

    def test_prose_intro_is_scoped_to_its_list(self):
        from workbench.mechanics_anchors import AnchorMap
        for lead in ("Day:", "白天：", "**白天：**"):
            before = lead+"\n\n1. grant\n  - extra\n2. draw\n\n## Menu\n- help"
            anchors = AnchorMap(source(before),source(before.replace(lead,"Night:")))
            for number in (3,4,5):
                self.assertEqual(anchors._number(number), (None,"anchor_changed"))
            self.assertEqual(anchors._number(8),(8,None))
        before = "Note.\n- keep"
        self.assertEqual(AnchorMap(source(before),source("Other.\n- keep"))._number(2),(2,None))
