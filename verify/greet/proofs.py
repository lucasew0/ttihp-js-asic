"""python greet/proofs.py. The host port that tells how full the queues are and has the commands 0x12 and 0x13 for them, in every state, for messages of any length:

  old       as long as no message begins with 0x12 or 0x13, it does the same on the bus as the port that we have, and sends the same after the dummy byte
  queue     0x13: the words arrive in the order of the queue, none is missing and none comes twice; a word leaves the queue with its first bit, and not before
  forgets   a message leaves nothing behind for the next one (computer/forgets.py, for this port)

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
FILL, FETCH = 0x12, 0x13
NEW = dict(commands=(3, FETCH), silent=False, writes=(2, FILL))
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
    a, na, oa = with_state(was, "a", {n: pins[n] for n in was.inputs})
    b, nb, ob = with_state(new, "b", pins)
    assert set(a) == set(b)

    def alike(a, b):
        n, k, high = a["bidx"], a["bit_cnt"], a["sck_d"] == 1
        left = z3.If(k == 0, z3.BitVecVal(7, 8), z3.ZeroExt(5, k) - 1)                             # so often has the byte before the words been moved when SCK is high
        same = {x: a[x] == b[x] for x in a if x != "sr_out"}
        same["sent"] = z3.If(z3.UGT(n, 4), a["sr_out"] == b["sr_out"], z3.If(z3.And(n == 4, z3.Not(z3.And(k == 0, high))), a["sr_out"] == b["sr_out"], a["sr_out"] == 0))
        same["the greeting has gone by"] = z3.Implies(z3.And(n == 4, k == 0, high), z3.Extract(6, 0, b["sr_out"]) == 0)
        same["it goes by"] = z3.Implies(z3.And(z3.ULT(n, 4), z3.Or(n != 0, k != 0)), z3.And([z3.Implies(z3.UGT(z3.If(high, left, z3.ZeroExt(5, k)), i), z3.Extract(i, i, b["sr_out"]) == 0) for i in range(7)]))
        same["no queue"] = z3.And(b["cmd"] != FILL, b["cmd"] != FETCH)
        return same
    byte = z3.Concat(z3.Extract(6, 0, b["sr_in"]), pins["mosi"])
    now = list(alike(a, b).values())
    if never:
        now.append(z3.Not(z3.And(b["bidx"] == 0, b["bit_cnt"] == 7, z3.Or(byte == FILL, byte == FETCH))))
    m = 0
    for name, claim in alike(na, nb).items():
        try:
            valid(claim, now)
        except Counterexample as x:
            raise Counterexample(f"{name}: {x}")
        m += 1
    for x in oa:
        valid(oa[x] == ob[x], now + [z3.UGE(a["bidx"], 4), z3.Not(z3.And(a["bidx"] == 4, a["bit_cnt"] == 0, a["sck_d"] == 1))] if x == "miso" else now)
        m += 1
    return m


def order(s, gone, r1, r2, q):
    """What is true at every clock of a fetch. gone: words that have left the queue. r1, r2: a request one or two clocks ago, with its word. q: the queue, from its head on"""
    n, k, high = s["bidx"], s["bit_cnt"], s["sck_d"] == 1
    even = z3.Extract(0, 0, n) == 0
    taking = z3.And(s["bus_req"] == 1, s["bus_spec"] == 0)
    taken = gone + z3.If(taking, z3.BitVecVal(1, 16), z3.BitVecVal(0, 16))
    looking = z3.And(s["bus_req"] == 1, s["bus_spec"] == 1)
    data = z3.UGE(n, 4)
    begun = z3.And(data, even, k == 0, z3.Not(high))                                             # the word is on MISO, and nobody has taken a bit
    ahead = z3.Or(z3.And(data, z3.Or(z3.And(even, k == 0), z3.And(z3.Not(even), k != 0))), z3.And(n == 3, z3.Or(k != 0, z3.Not(high))))     # the next word is in rbuf or on its way
    word = z3.If(begun, q(taken), q(taken - 1))
    half = z3.If(even, z3.Extract(15, 8, word), z3.Extract(7, 0, word))
    before = z3.If(even, z3.Extract(7, 0, q(taken - 1)), z3.Extract(15, 8, q(taken - 1)))          # SCK is still high after the last bit of this one
    moved = z3.ZeroExt(5, k) - z3.If(high, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8))
    edges = 1 + 2 * z3.ZeroExt(5, k) - z3.If(high, z3.BitVecVal(1, 8), z3.BitVecVal(0, 8))              # of SCK since the byte before was complete
    return {
        "the command": z3.Implies(n != 0, s["cmd"] == FETCH),
        "only reads, at one address": z3.Implies(s["bus_req"] == 1, z3.And(s["bus_we"] == 0, s["bus_addr"] == s["addr"], z3.UGE(n, 3))),
        "taken with the first bit": z3.Implies(taking, z3.And(data, even, k == 1, high)),
        "looked at": z3.Implies(looking, z3.Or(z3.And(n == 3, k == 0, z3.Not(high)), z3.And(data, z3.Not(even), k == 1, high))),
        "the next word": z3.Implies(ahead, z3.Or(s["rbuf"] == q(taken), looking, z3.And(r1[0], r1[1] == q(taken)), z3.And(r2[0], r2[1] == q(taken)))),
        "how long a look takes": z3.Implies(z3.And(ahead, s["rbuf"] != q(taken), z3.Not(looking)), z3.And(z3.Or(n == 3, z3.Not(even)), z3.Or(
            z3.And(r1[0], z3.ULE(edges, z3.If(n == 3, z3.BitVecVal(2, 8), z3.BitVecVal(3, 8)))),
            z3.And(r2[0], z3.ULE(edges, z3.If(n == 3, z3.BitVecVal(3, 8), z3.BitVecVal(4, 8))))))),
        "every answer comes soon": z3.And([z3.Implies(r[0], z3.Or(
            z3.And(n == 0, z3.ULT(k, late)), z3.And(n == 3, z3.UGE(edges, 1), z3.ULE(edges, 1 + late), r[1] == q(taken)),
            z3.And(data, z3.UGE(edges, 2), z3.ULE(edges, 2 + late), r[1] == z3.If(even, q(taken - 1), q(taken))))) for r, late in ((r1, 1), (r2, 2))]),
        "the word that is sent": z3.Implies(z3.And(data, z3.Not(z3.And(k == 0, high))), z3.Extract(7, 0, s["cur"]) == z3.Extract(7, 0, word)),
        "and when a byte is over": z3.Implies(z3.And(data, k == 0, high, z3.Not(even)), z3.Extract(7, 0, s["cur"]) == z3.Extract(7, 0, q(taken - 1))),
        "MISO": z3.Implies(data, z3.If(z3.And(k == 0, high), z3.Implies(n != 4, s["sr_out"] == before << 7), s["sr_out"] == half << moved)),
    }


def queue(command=True):
    r = port(SRC)
    q = z3.Function("queue", z3.BitVecSort(16), z3.BitVecSort(16))
    gone, w1, w2 = z3.BitVecs("gone w1 w2", 16)
    v1, v2 = z3.Bools("v1 v2")
    sck, csn, mosi, greet = z3.BitVec("sck", 1), z3.BitVec("csn", 1), z3.BitVec("mosi", 1), z3.BitVec("greet", 32)
    s, nx, out = with_state(r, "s", {"rst": z3.BitVecVal(0, 1), "sck": sck, "csn": csn, "mosi": mosi, "greet": greet, "bus_rvalid": BIT(v2), "bus_rdata": w2})
    asks, takes = s["bus_req"] == 1, z3.And(s["bus_req"] == 1, s["bus_spec"] == 0)
    # the bus: it gives the head of the queue, two clocks later, and a real read takes that word away
    new_gone = gone + z3.If(takes, z3.BitVecVal(1, 16), z3.BitVecVal(0, 16))
    now = list(order(s, gone, (v1, w1), (v2, w2), q).values())
    later = order(nx, new_gone, (asks, q(gone)), (v1, w1), q)
    begins = z3.And(s["bidx"] == 0, s["bit_cnt"] == 7)
    pins = [z3.Implies(begins, z3.Concat(z3.Extract(6, 0, s["sr_in"]), mosi) == FETCH)] if command else []
    n = 0
    for name, claim in later.items():
        try:
            valid(claim, [csn == 1])
            valid(claim, [*now, *pins, csn == 0])
        except Counterexample as x:
            raise Counterexample(f"{name}: {x}")
        n += 2
    # what this means for the host: the bit that it takes when SCK rises
    k, even = s["bit_cnt"], z3.Extract(0, 0, s["bidx"]) == 0
    first = z3.And(even, k == 0)
    word = z3.If(first, q(gone), q(gone - 1))
    place = z3.If(even, z3.BitVecVal(15, 16), z3.BitVecVal(7, 16)) - z3.ZeroExt(13, k)
    rises = z3.And(s["sck_d"] == 0, sck == 1, csn == 0, z3.UGE(s["bidx"], 4), z3.Not(asks))
    valid(out["miso"] == z3.Extract(0, 0, z3.LShR(word, place)), now + [rises])
    valid(z3.And(nx["bus_req"] == 1, nx["bus_spec"] == 0) == z3.And(rises, first), now + [z3.Not(asks), *pins])
    # the first look is on the bus one clock after byte 3 of the greeting was taken, and byte 2 is older still: what they promise is there
    valid(nx["sr_out"] == z3.Extract(7, 0, greet), now + [*pins, csn == 0, s["bidx"] == 3, nx["bus_req"] == 1])
    return n + 3


if __name__ == "__main__":
    print("old", old())
    print("queue", queue())
    print("forgets", forgets.prove(**NEW))
    for f in (lambda: old(never=False), lambda: queue(command=False), lambda: forgets.prove(quiet_clock=False, **NEW)):
        try:
            f()
            print("CONTROL WITHOUT EFFECT")
            sys.exit(1)
        except Counterexample:
            print("control fails, as it must")
