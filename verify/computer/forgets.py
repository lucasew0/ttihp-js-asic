"""python computer/forgets.py. Whatever a message was and wherever it broke off: after one chip clock with CS_n high the host port has forgotten it.

Two copies of the port, in any two states, get CS_n high for one clock and from then on the same pins, for ever; the bus answers the same to the same questions.
Proved by induction over the clocks, for messages of any length: both ask the bus the same, at the same clock, and both send the same on MISO."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from lib.prove import Counterexample, valid  # noqa: E402
from lib.rtl import Rtl  # noqa: E402

SRC = os.environ.get("VERIFY_SRC", os.path.join(HERE, "../../src"))


def same(a, b, ra, rb, commands=(3,), silent=True, writes=(2,)):
    """What the two copies have in common. ra, rb: a read was asked for one clock ago (its answer comes now)"""
    eq = lambda n: a[n] == b[n]
    n, k = a["bidx"], a["bit_cnt"]
    asked = z3.And(a["bus_req"] == 1, a["bus_we"] == 0)
    reading, writing = z3.Or([a["cmd"] == c for c in commands]), z3.Or([a["cmd"] == c for c in writes])
    waits = z3.Or([z3.BoolVal(False)] + [a["cmd"] == c for c in commands if c & 0x18 == 0x10])            # ../greet looks into a queue when SCK falls again
    return {
        "pins and counters": z3.And(eq("sck_d"), eq("bit_cnt"), eq("bidx"), eq("sr_out")),
        "silent before the words": z3.Implies(z3.ULT(n, 4), z3.And(a["sr_out"] == 0, b["sr_out"] == 0)) if silent else True,
        "bits of this byte": z3.And([z3.Implies(z3.UGT(k, i), z3.Extract(i, i, a["sr_in"]) == z3.Extract(i, i, b["sr_in"])) for i in range(7)]),
        "what is asked of the bus": z3.And(eq("bus_req"), z3.Implies(a["bus_req"] == 1, z3.And(eq("bus_we"), eq("bus_addr"), z3.If(a["bus_we"] == 1, eq("bus_wdata"), eq("bus_spec"))))),
        "nothing is asked before the address is there": z3.Implies(a["bus_req"] == 1, z3.UGE(n, 3)),
        "a read under way is the same": z3.Implies(z3.UGE(n, 3), ra == rb),
        "command": z3.Implies(z3.UGE(n, 1), eq("cmd")),
        "address": z3.And(z3.Implies(z3.UGE(n, 2), z3.Extract(15, 8, a["addr"]) == z3.Extract(15, 8, b["addr"])), z3.Implies(z3.UGE(n, 3), eq("addr"))),
        "high byte": z3.Implies(z3.And(writing, z3.UGE(n, 4)), eq("hi_byte")),
        "word that was fetched": z3.Implies(z3.And(reading, z3.UGE(n, 3)), z3.Or(eq("rbuf"), z3.And(n == 3, k == 0, z3.Or(z3.And(asked, a["sck_d"] == 1), ra)),
                                                                                 z3.And(waits, n == 3, z3.Or(z3.And(k == 0, z3.Or(asked, a["sck_d"] == 1)), z3.And(k == 1, ra))))),
        "word that is sent": z3.Implies(z3.And(reading, z3.UGE(n, 4)), z3.Or(eq("cur"), z3.And(z3.Extract(3, 3, a["cmd"]) == 0, n == 4, k == 0, a["sck_d"] == 1))),
    }


def prove(quiet_clock=True, without=None, commands=(3,), silent=True, writes=(2,)):
    """`commands`: that read, `writes`: that write. `silent`: MISO is low until the words come"""
    r = Rtl([os.path.join(SRC, "braavos_host_spi.v")], "braavos_host_spi")
    pins = {n: z3.BitVec("pin_" + n, 1) for n in ("sck", "csn", "mosi")}
    copy = []
    for s in "ab":
        state = {n: z3.BitVec(f"{s}_{n}", v.size()) for n, v in r.state.items()}
        ask, word = z3.Bool(s + "_asked"), z3.BitVec(s + "_word", 16)
        swap = [(r.state[n], state[n]) for n in state] + [(r.inputs[n], pins[n]) for n in pins] + [
            (r.inputs["rst"], z3.BitVecVal(0, 1)), (r.inputs["bus_rvalid"], z3.If(ask, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))), (r.inputs["bus_rdata"], word)]
        copy.append((state, ask, word, {n: z3.substitute(t, *swap) for n, t in r.next.items()}, {n: z3.substitute(t, *swap) for n, t in r.outputs.items()}))
    (a, ra, wa, na, oa), (b, rb, wb, nb, ob) = copy
    later = same(na, nb, z3.And(a["bus_req"] == 1, a["bus_we"] == 0), z3.And(b["bus_req"] == 1, b["bus_we"] == 0), commands, silent, writes)
    n = 0
    for name, claim in later.items():           # after one clock with CS_n high, from any two states
        valid(claim, [pins["csn"] == 1] if quiet_clock else [])
        n += 1
    now = {k: v for k, v in same(a, b, ra, rb, commands, silent, writes).items() if k != without}
    now = [*now.values(), z3.Implies(z3.And(ra, rb), wa == wb)]
    for name, claim in later.items():           # and every clock keeps it
        valid(claim, now)
        n += 1
    valid(z3.And(oa["miso"] == ob["miso"], oa["bus_req"] == ob["bus_req"]), now)
    return n + 1


if __name__ == "__main__":
    print(prove(), "statements proved: a message leaves nothing behind")
    try:
        prove(quiet_clock=False)
        print("CONTROL FAILED")
        sys.exit(1)
    except Counterexample:
        print("control: without the clock with CS_n high it is not true")
