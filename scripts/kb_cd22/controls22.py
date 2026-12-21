"""ADR-0053. Coordinator-only controls for the Local 04 v2.2 evaluation snapshot."""
from hashlib import sha256
import json


# Local 04 7a27d1bc, v22/check22.py probes and v21/verify.py bilingual.
# Digests cover the ordered, complete canonical items, including evidence and ranking.
PROBES = {
    "smoke": ("25711139383e207f495ff301e6a53e79cc6daa852c05c8b334e509736d25cf6d",
              "b4d2b1ca0b71faf355fadabf7a905a6c7e63db0cfdbbdf6ba1fc038086b5cb03"),
    "paired": ("cdd76aaa96ce20d034d99455c53e39f8c9071c5a7f26fd3ba2b47e934fdc1244",
               "df53e23d49091c2350b36bd730ed84532547698f1a56ec327d7071e10d6dcba8"),
}


def pinned(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("control changed: " + path.name)
    return json.loads(raw)


def pairs(src):
    return pinned(src/"pairs.json", "e4bb0e37bd5f4d4bb7dd2a860ff6c8460fa604104c08bea34c34c4ad098875cd")["pairs"]


def probes(src):
    cases = pinned(src/"v21/cases.json", "2ea8804dc30fc00144291c003783342b2b3a6cecbf4dfdef52eb485098797193")
    examples = [
        ("Checkpoint recording", "L1", "C"), ("保存检查点", "L1", "D"),
        ("保存检查点", "L2", "D"), ("保存检查点", "L2", "C"),
        ("Origami gravity zqv torque alphabet", "L1", "D"),
        ("背包满时不入包", "L2", "D"), ("背包满时销毁", "L2", "D"), ("背包已满", "L2", "D"),
        ("Conditional unlock", "L2", "D"), ("限时分类", "L1", "D"),
        ("Origami zqv torque alphabet", "L1", "D"),
    ]
    smoke = [dict(id=str(i), command="query", text=q, level=level, profile=profile, limit=3)
             for i, (q, level, profile) in enumerate(examples)]
    smoke.extend([
        dict(id="forward", command="relations", ref="definition.g:mid-level-checkpoint@0.1.0",
             direction="out", kind="supports"),
        dict(id="reverse", command="relations", ref="save.mark@0.1.0", direction="in", kind="supports", limit=512),
        dict(id="invalid", command="query", text=""),
    ])
    paired = [dict(id=str(i)+lang, command="query", text=text, level=level, profile="D", limit=10)
              for i, (_, level, zh, en, _, _) in enumerate(cases)
              for lang, text in (("zh", zh), ("en", en)) if text]
    return {"smoke": smoke, "paired": paired}
