"""ADR-0047. Derived evidence never mutates delivery checks or raw dependencies."""
from copy import deepcopy
from unittest import TestCase

from workbench.playable_model import inspect
from workbench.tests.test_playable_model import model, step


class Explanations(TestCase):
    def test_only_verified_guard_and_update_pairs(self):
        raw = model(dict(step("begin","get","room",update="coin+=1"),facts=["get"]),
                    dict(step("room","pay","done","coin>=1"),facts=["pay"]),
                    dict(step("room","wait","room","coin=0"),facts=["wait"]))
        old = deepcopy(raw)
        for missing in ("get","wait","pay"):
            self.assertNotIn("impacts",inspect(raw,{"trigger","get","pay","wait"}-{missing},explain=True))
        ids = {"trigger","get","pay","wait"}
        result = inspect(raw,ids,explain=True)
        self.assertEqual(result.pop("impacts"),[dict(variable="coin",writers=["get"],readers=["pay","wait"])])
        result.pop("cycles")
        self.assertEqual(result,inspect(raw,ids))
        self.assertEqual(raw,old)
        raw["steps"][0]["updates"] = []
        self.assertEqual(inspect(raw,ids,explain=True)["impacts"],[])


    def test_joint_cycles_explain_but_do_not_change_reachability(self):
        def cycles(*steps,**options):
            raw = model(*steps,**options)
            result = inspect(raw,{"trigger"},explain=True)
            rows = result.pop("cycles",[])
            result.pop("impacts",None)
            for item in result.pop("unwitnessed", []):
                self.assertEqual(item["reason"], "uncertain")
            if "untested_counters" in result:
                self.assertEqual(result.pop("untested_counters"), ["coin"])
            self.assertEqual(result,inspect(raw,{"trigger"}))
            return {(row["kind"],row["exit"]) for row in rows}
        loop = step("begin","wait","begin")
        end = step("begin","end","done")
        back = [step("begin","go","a"),step("a","return","begin")]
        self.assertEqual(cycles(loop,end,*back),{("self","reachable"),("multi","reachable")})
        self.assertEqual(cycles(loop,*back),{("self","no_exit"),("multi","no_exit")})
        self.assertEqual(cycles(loop,dict(end,mode="unknown")),{("self","unknown")})
        self.assertEqual(cycles(dict(loop,mode="unknown")),{("self","unknown")})
        self.assertEqual(cycles(loop,complete=False),{("self","unknown")})
        self.assertEqual(cycles(loop,exits=[]),{("self","unknown")})
        self.assertEqual(cycles(dict(loop,updates=["coin+=1"])),set())
        self.assertEqual(cycles(dict(loop,guards=["coin=0"],updates=["coin+=1"])),set())
        self.assertEqual(cycles(end,step("unreachable","trap","unreachable")),set())

    def test_loop_with_changing_values_is_not_a_single_node(self):
        raw = model(step("begin","pick","begin","coin=0","coin+=1"),
                    step("begin","spend","begin","coin=1","coin-=1"))
        item, = inspect(raw,{"trigger"},explain=True)["cycles"]
        self.assertEqual([row["values"]["coin"] for row in item.pop("observations")],[0,1])
        self.assertEqual(item,dict(kind="multi",exit="no_exit",states=["begin"],facts=["trigger"]))

    def test_wait_exit_depends_on_observed_balance(self):
        raw = model(step("begin","pick","room",update="coin=1"),step("begin","skip","room"),
                    step("room","wait","room"),step("room","pay","done","coin=1"))
        rows = inspect(raw,{"trigger"},explain=True)["cycles"]
        self.assertEqual({item["exit"]:item["observations"] for item in rows},{
            "no_exit":[dict(state="room",values={"coin":0})],
            "reachable":[dict(state="room",values={"coin":1})]})
        raw["steps"] = [step("begin","wait","begin"),step("begin","gain","begin","coin<10","coin+=1")]
        row, = inspect(raw,{"trigger"},explain=True)["cycles"]
        self.assertEqual(len(row["observations"]),3)
