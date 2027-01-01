"""python sum/proofs.py. In every state of the chip:

  unit      the checksum unit does what it does without the patch, and `match` is on the next clock whether VALUE is what the high half of INIT says (never with more than 16 bits)
  top       as long as no lane of any engine chooses input 14 or 15, every register and every wire between the blocks is what it is without the patch
  sees      a lane that chooses input 14 sees CRC0's match, with 15 that of CRC1

Control: without its condition `top` fails."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.prove import Counterexample, valid  # noqa: E402
from prove import parts, top as T  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.environ.get("VERIFY_BEFORE", os.path.join(HERE, "../../src"))


def unit():
    n = 0
    for search in (0, 1):
        a, b = (parts.load(s, "braavos_crc", (("SEARCH", search),)) for s in (OLD, SRC))
        assert set(b.state) - set(a.state) == {"match"} and set(b.outputs) - set(a.outputs) == {"match"}
        for x in a.next:
            valid(a.next[x] == b.next[x])
        for x in a.outputs:
            valid(a.outputs[x] == b.outputs[x])
        s = b.state
        right = z3.And(b.inputs["rst"] == 0, z3.Extract(4, 4, s["cfg"]) == 0, z3.Extract(15, 0, s["crc"]) == z3.Extract(31, 16, s["init"]))
        valid((b.next["match"] == 1) == right)
        n += len(a.next) + len(a.outputs) + 1
    return n


def lanes(r):
    """The input that each lane of each engine chooses"""
    return [(e, lane, z3.Extract(5 * lane + 4, 5 * lane, r.inputs[f"g_eng_{e}_.u_eng.lane_in_sel"])) for e in range(4) for lane in range(4)]


def top(assume=True):
    a, b = (T.load(s, T.BLOCKS + T.MEMORIES) for s in (OLD, SRC))
    named = lambda r: {n for n in r.inputs if n[0] != "$"}
    assert named(b) - named(a) == {"u_crc0.match", "u_crc1.match"} and set(a.state) == set(b.state) and set(a.outputs) == set(b.outputs)
    where = [z3.And(sel != 14, sel != 15) for _, _, sel in lanes(b)] * assume
    for x in a.next:
        valid(a.next[x] == b.next[x], where)
    for x in a.outputs:
        valid(a.outputs[x] == b.outputs[x], where)
    return len(a.next) + len(a.outputs)


def sees():
    r = T.load(SRC, T.BLOCKS + T.MEMORIES)
    for e, lane, sel in lanes(r):
        for k in (0, 1):
            valid(z3.Extract(lane, lane, r.outputs[f"g_eng_{e}_.u_eng.lane_in"]) == r.inputs[f"u_crc{k}.match"], [sel == 14 + k])
    return 32


if __name__ == "__main__":
    print("unit:", unit(), " top:", top(), " sees:", sees())
    try:
        top(False)
    except Counterexample:
        print("without the condition it fails, as it should")
