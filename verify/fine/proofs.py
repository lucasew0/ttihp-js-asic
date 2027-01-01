"""python fine/proofs.py. In every state of the chip: while the register LATE and the two flip-flops behind the delay are 0, as after a reset, every other register and every wire is what it is
without the patch, and they stay 0 as long as neither the host nor the byte-engine writes anything.

Control: with LATE switched on it is no longer so."""

import os
import sys


HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.prove import Counterexample, valid  # noqa: E402
from prove import top as T  # noqa: E402

NEW, OLD = os.path.join(os.environ["FINE_TREE"], "src"), os.path.join(HERE, "../../src")
OURS = {"late_on", "late_ring", "late_pin", "late_by", "late_s1", "late_s2"}


def load(src):
    T.FILES = [f for f in T.FILES if f != "braavos_delay.v"] + ["braavos_delay.v"] * (src == NEW)
    return T.load(src, T.BLOCKS + T.MEMORIES)


def top(on=0):
    a, b = load(OLD), load(NEW)
    assert set(b.state) - set(a.state) == OURS and set(a.outputs) == set(b.outputs)
    off = [b.state[x] == 0 for x in OURS - {"late_on"}] + [b.state["late_on"] == on]
    for x in a.next:
        valid(a.next[x] == b.next[x], off)
    for x in a.outputs:
        valid(a.outputs[x] == b.outputs[x], off)
    still = [b.inputs[x] == 0 for x in b.inputs if x in ("u_host.bus_we", "u_be.bus_we")]
    assert len(still) == 2
    for x in OURS:
        valid(b.next[x] == 0, off + still)
    return len(a.next) + len(a.outputs)


if __name__ == "__main__":
    print("the same:", top())
    try:
        top(1)
    except Counterexample:
        print("with LATE on it fails, as it should")
