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
        self.assertEqual(result,inspect(raw,ids))
        self.assertEqual(raw,old)
        raw["steps"][0]["updates"] = []
        self.assertEqual(inspect(raw,ids,explain=True)["impacts"],[])
