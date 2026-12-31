"""python early/proofs.py. The host port with the second read command 0x0B, in every state and for messages of any length:

  old       as long as no message begins with 0x0B, every register and pin does what the port that we have does
  same      a read with 0x0B asks the bus for the same words as one with 0x03, and at every rise of SCK the host finds the same bit on MISO
            (two ports side by side, one gets 0x03 and the other 0x0B, on the same edges, over a memory that doesn't change meanwhile)
  forgets   a message leaves nothing behind for the next one, also not that it was a fast one (computer/forgets.py, for this port)

Controls: each promise fails when its condition is left out."""

import os
import sys

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "../computer")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import forgets  # noqa: E402
from lib.prove import Counterexample, valid  # noqa: E402
from lib.rtl import Rtl  # noqa: E402

SRC, OLD = os.environ["VERIFY_SRC"], os.path.join(HERE, "../../src")
FAST, USUAL = 0x0B, 0x03
BIT = lambda c: z3.If(c, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))


def port(src):
    return Rtl([os.path.join(src, "braavos_host_spi.v")], "braavos_host_spi")


def with_state(r, name, inputs):
    """(state, next, outputs) of a copy of the port with registers of its own"""
    s = {n: z3.BitVec(f"{name}_{n}", v.size()) for n, v in r.state.items()}
    swap = [(r.state[n], s[n]) for n in s] + [(r.inputs[n], v) for n, v in inputs.items()]
    return s, {n: z3.substitute(t, *swap) for n, t in r.next.items()}, {n: z3.substitute(t, *swap) for n, t in r.outputs.items()}


def old(never=True):
    new, was = port(SRC), port(OLD)
    pins = {n: z3.BitVec("in_" + n, v.size()) for n, v in new.inputs.items()}
    a, na, oa = with_state(was, "s", pins)
    b, nb, ob = with_state(new, "s", pins)                  # the same names: the same content
    assert set(a) == set(b)
    begins = z3.And(a["bidx"] == 0, a["bit_cnt"] == 7, z3.Concat(z3.Extract(6, 0, a["sr_in"]), pins["mosi"]) == FAST)
    where = [a["cmd"] != FAST] + ([z3.Not(begins)] if never else [])
    n = 0
    for x in a:
        valid(na[x] == nb[x], where)
        n += 1
    for x in oa:
        valid(oa[x] == ob[x], where)
        n += 1
    valid(nb["cmd"] != FAST, where)
    return n + 1


def related(a, b, ra, rb, held):
    """a: the port that got 0x03, b: the one that got 0x0B. ra, rb: it asked for a word one clock ago. held(address): the memory"""
    n, k, high = a["bidx"], a["bit_cnt"], a["sck_d"] == 1
    eq = lambda x: a[x] == b[x]
    data = z3.UGE(n, 4)
    odd = z3.Extract(0, 0, n) == 1
    turn = z3.And(high, k == 0, data)                       # b has gone on to the next byte, a does so when SCK falls
    word = z3.And(turn, z3.Not(odd))                        # and that byte begins a word

    def fetched(s, r):                                      # the word before `addr` is in rbuf, or on its way
        asked = z3.And(s["bus_req"] == 1, s["bus_we"] == 0)
        there = s["rbuf"] == held(s["addr"] - 1)
        return z3.And(z3.Implies(asked, s["bus_addr"] == s["addr"] - 1), z3.Or(asked, r, there))
    even = z3.And(data, z3.Not(odd))
    rose, first = z3.And(n == 3, k == 0, high), z3.And(n == 3, k == 0)
    return {
        "counters": z3.And(eq("sck_d"), eq("bit_cnt"), eq("bidx")),
        "bits of this byte": z3.Implies(n != 0, z3.And([z3.Implies(z3.UGT(k, i), z3.Extract(i, i, a["sr_in"]) == z3.Extract(i, i, b["sr_in"])) for i in range(7)])),
        "commands": z3.Implies(n != 0, z3.And(a["cmd"] == USUAL, b["cmd"] == FAST)),
        "address": z3.And(z3.Implies(n == 2, z3.Extract(15, 8, a["addr"]) == z3.Extract(15, 8, b["addr"])),
                          z3.Implies(z3.UGE(n, 3), b["addr"] == z3.If(word, a["addr"] + 1, a["addr"]))),
        "nothing asked before the address is there": z3.And([z3.And(z3.Implies(s["bus_req"] == 1, z3.UGE(n, 3)), z3.Implies(r, z3.Or(z3.UGE(n, 3), z3.And(n == 0, k == 0)))) for s, r in ((a, ra), (b, rb))]),
        "only reads": z3.And([z3.Implies(s["bus_req"] == 1, s["bus_we"] == 0) for s in (a, b)]),
        "fetched": z3.Implies(z3.UGE(n, 3), z3.And(fetched(a, ra), fetched(b, rb))),
        "when a asks": z3.And(z3.Implies(a["bus_req"] == 1, z3.Or(rose, z3.And(even, k == 0, z3.Not(high)))),
                              z3.Implies(z3.And(ra, n != 0), z3.Or(first, z3.And(even, k == z3.If(high, z3.BitVecVal(1, 3), z3.BitVecVal(0, 3)))))),
        "when b asks": z3.And(z3.Implies(b["bus_req"] == 1, z3.Or(rose, z3.And(even, k == 0, high))), z3.Implies(z3.And(rb, n != 0), z3.And(k == 0, z3.Or(n == 3, even)))),
        "silent before the words": z3.Implies(z3.ULT(n, 4), z3.And(a["sr_out"] == 0, b["sr_out"] == 0)),
        "word that is sent": z3.Implies(z3.And(data, z3.Not(word)), eq("cur")),
        "word that b has begun": z3.Implies(word, b["cur"] == a["rbuf"]),
        "MISO": b["sr_out"] == z3.If(turn, z3.If(odd, z3.Extract(7, 0, a["cur"]), z3.Extract(15, 8, a["rbuf"])),
                                     z3.If(high, z3.Concat(z3.Extract(6, 0, a["sr_out"]), z3.BitVecVal(0, 1)), a["sr_out"])),
    }


def same(command=True):
    r = port(SRC)
    held = z3.Function("held", z3.BitVecSort(16), z3.BitVecSort(16))
    sck, csn, ma, mb = z3.BitVecs("sck csn mosi_a mosi_b", 1)
    side = []
    for name, mosi in (("a", ma), ("b", mb)):
        asked, at = z3.Bool(name + "_asked"), z3.BitVec(name + "_at", 16)
        s, nx, out = with_state(r, name, {"rst": z3.BitVecVal(0, 1), "sck": sck, "csn": csn, "mosi": mosi, "bus_rvalid": BIT(asked), "bus_rdata": held(at)})
        side.append((s, asked, at, nx, out))
    (a, ra, ta, na, oa), (b, rb, tb, nb, ob) = side
    asks = lambda s: z3.And(s["bus_req"] == 1, s["bus_we"] == 0)
    now = [*related(a, b, ra, rb, held).values(), z3.Implies(ra, ta == a["addr"] - 1), z3.Implies(rb, tb == b["addr"] - 1)]
    begins = z3.And(a["bidx"] == 0, a["bit_cnt"] == 7, sck == 1, a["sck_d"] == 0, csn == 0)
    byte = lambda s, m: z3.Concat(z3.Extract(6, 0, s["sr_in"]), m)
    pins = [z3.Implies(begins, z3.And(byte(a, ma) == (USUAL if command else FAST), byte(b, mb) == FAST)), z3.Implies(a["bidx"] != 0, ma == mb)]
    later = related(na, nb, asks(a), asks(b), held)
    n = 0
    for name, claim in later.items():
        valid(claim, [csn == 1, *pins, z3.Implies(a["bus_req"] == 1, False), z3.Implies(b["bus_req"] == 1, False)])          # CS_n high: it holds, whatever was before
        valid(claim, now + pins)                                                                 # and every clock keeps it
        n += 2
    valid(z3.Implies(asks(a), a["bus_addr"] == a["addr"] - 1), now + [z3.UGE(a["bidx"], 3)])
    valid(z3.Implies(z3.And(a["sck_d"] == 0), oa["miso"] == ob["miso"]), now)                   # SCK is low: the host may take MISO
    # each of the two asks for the words in a row, the first one for real and the others ahead
    for s, nx in ((a, na), (b, nb)):
        valid(z3.Implies(z3.And(nx["bus_req"] == 1, s["bidx"] == 2), z3.And(nx["bus_spec"] == 0, nx["addr"] == nx["bus_addr"] + 1)), now + pins)
        valid(z3.Implies(z3.And(nx["bus_req"] == 1, z3.UGT(s["bidx"], 2)), z3.And(nx["bus_spec"] == 1, nx["bus_addr"] == s["addr"], nx["addr"] == s["addr"] + 1)), now + pins)
        n += 2
    return n + 2


if __name__ == "__main__":
    print("old", old())
    print("same", same())
    print("forgets", forgets.prove(commands=(USUAL, FAST)))
    for f in (lambda: old(never=False), lambda: same(command=False), lambda: forgets.prove(quiet_clock=False, commands=(USUAL, FAST))):
        try:
            f()
            sys.exit("CONTROL FAILED")
        except Counterexample:
            print("control fails, as it must")
