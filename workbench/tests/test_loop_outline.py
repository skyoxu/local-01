from unittest import TestCase

from workbench.loop_outline import outline


class LoopOutlineTests(TestCase):
    def test_ordered_section_only(self):
        text = "# GDD\n### 核心玩法循环（Core Gameplay Loop）\n\n1. 进入战斗\n2. 转入下一场\n## 结束\n3. 不在本节"
        self.assertEqual(outline(text), [dict(line=4, text="进入战斗"), dict(line=5, text="转入下一场")])
        for bad in [text.replace("2.", "3."), text.replace("核心玩法循环", "机制"),
                    "\x60\x60\x60\n"+text+"\n\x60\x60\x60", text.replace("2.", "如果失败则退出\n2.")]:
            self.assertEqual(outline(bad), [])

    def test_no_truncation_or_splicing(self):
        header = "## Core loop\n"
        self.assertEqual(outline(header+"1. Check\n## Other\n2. Repeat"), [])
        self.assertEqual(outline(header+"\n".join(f"{n}. go" for n in range(1,10))), [])
