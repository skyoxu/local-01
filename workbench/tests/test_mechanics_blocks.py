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
        doc = source("alpha;beta\n"*650+"x"*77000+"\nfinal")
        prompt = doc.prompt("")
        self.assertIn("fragments",json.loads(prompt.split("\n",1)[1]))
        context = dict(errors=["bad row"],candidate="y"*22000)
        fixed = mechanics_correction.prompt(SimpleNamespace(mechanics=doc,mechanics_feedback=context,prompt=""))
        self.assertLessEqual(len(fixed.encode()),128*1024)
        self.assertIn("final",fixed)
        self.assertIn(context["candidate"],fixed)
        self.assertNotIn('"fragments":',fixed)
        with self.assertRaisesRegex(ProjectError,"128 KiB"):
            source("x"*131072).prompt("")
