"""python swift/proofs.py. The host port with the commands of `early/` and `greet/` in one, in every state and for messages of any length:

  old       as long as no message begins with 0x0A, 0x0B, 0x1A or 0x1B, every register and pin does what it does in the port of greet/greet.patch
  writes    0x0A and 0x1A do on the bus, at the same clock, what 0x02 and 0x12 do
  same      0x0B asks the bus for the same words as 0x03, and at every rise of SCK behind the dummy byte the host finds the same bit on MISO
            (two ports side by side on the same edges, over a memory that doesn't change meanwhile)
  queue     0x1B: the words arrive in the order of the queue, none is missing and none comes twice; a word leaves the queue with its first bit, not before,
            and what the greeting has promised is there
  forgets   a message leaves nothing behind for the next one (computer/forgets.py, for this port)

Controls: each promise fails when its condition is left out."""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile

import z3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "../computer")]

import conftest  # noqa: E402,F401  (makes the changed chip)
import forgets  # noqa: E402
from lib.prove import Counterexample, valid  # noqa: E402
from lib.rtl import Rtl  # noqa: E402

SRC = os.environ["VERIFY_SRC"]
NEW = dict(commands=(0x03, 0x0B, 0x13, 0x1B), silent=False, writes=(0x02, 0x0A, 0x12, 0x1A))
EARLY = (0x0A, 0x0B, 0x1A, 0x1B)
BIT = lambda c: z3.If(c, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1))
ONE = lambda c, n: z3.If(c, z3.BitVecVal(1, n), z3.BitVecVal(0, n))


def greeting_port():
    """Our host port with greet.patch"""
    if "VERIFY_GREETING" in os.environ:
        return os.environ["VERIFY_GREETING"]
    tree = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, tree)
    for d in ("src", "docs"):
        shutil.copytree(os.path.join(HERE, "../..", d), os.path.join(tree, d))
    subprocess.run(["git", "apply", "--unsafe-paths", "--directory=" + tree, os.path.join(HERE, "../greet/greet.patch")], cwd=tree, check=True)
    return os.path.join(tree, "src")


def port(src):
    return Rtl([os.path.join(src, "braavos_host_spi.v")], "braavos_host_spi")


def with_state(r, name, inputs):
    """(state, next, outputs) of a copy of the port with registers of its own"""
    s = {n: z3.BitVec(f"{name}_{n}", v.size()) for n, v in r.state.items()}
    swap = [(r.state[n], s[n]) for n in s] + [(r.inputs[n], v) for n, v in inputs.items()]
    return s, {n: z3.substitute(t, *swap) for n, t in r.next.items()}, {n: z3.substitute(t, *swap) for n, t in r.outputs.items()}


def byte(s, mosi):
    return z3.Concat(z3.Extract(6, 0, s["sr_in"]), mosi)


def old(never=True):
    new, was = port(SRC), port(greeting_port())
    pins = {n: z3.BitVec("in_" + n, v.size()) for n, v in new.inputs.items()}
    a, na, oa = with_state(was, "s", pins)
    b, nb, ob = with_state(new, "s", pins)                  # the same names: the same content
    assert set(a) == set(b)
    begins = z3.And(a["bidx"] == 0, a["bit_cnt"] == 7, z3.Or([byte(a, pins["mosi"]) == c for c in EARLY]))
    where = [a["cmd"] != c for c in EARLY] + ([z3.Not(begins)] if never else [])
    for x in a:
        valid(na[x] == nb[x], where)
    for x in oa:
        valid(oa[x] == ob[x], where)
    valid(z3.And([nb["cmd"] != c for c in EARLY]), where)
    return len(a) + len(oa) + 1


def writes(command=True):
    """Two ports, the same but for MISO; one gets a write command, the other its early twin"""
    r = port(SRC)
    pins = {n: z3.BitVec("in_" + n, v.size()) for n, v in r.inputs.items()}
    a, na, oa = with_state(r, "a", {**pins, "mosi": z3.BitVec("mosi_a", 1)})
    b, nb, ob = with_state(r, "b", {**pins, "mosi": z3.BitVec("mosi_b", 1)})

    def alike(a, b):
        n = a["bidx"]
        same = {x: a[x] == b[x] for x in a if x not in ("sr_out", "cmd", "sr_in", "cur")}
        same["bits of this byte"] = z3.Implies(n != 0, z3.And([z3.Implies(z3.UGT(a["bit_cnt"], i), z3.Extract(i, i, a["sr_in"]) == z3.Extract(i, i, b["sr_in"])) for i in range(7)]))
        same["commands"] = z3.Implies(n != 0, z3.And(z3.Or(a["cmd"] == 0x02, a["cmd"] == 0x12), b["cmd"] == a["cmd"] | 8))
        return same
    ma, mb = z3.BitVec("mosi_a", 1), z3.BitVec("mosi_b", 1)
    ends = z3.And(a["bidx"] == 0, a["bit_cnt"] == 7)
    now = [*alike(a, b).values(), z3.Implies(a["bidx"] != 0, ma == mb),
           z3.Implies(ends, z3.And(z3.Or(byte(a, ma) == 0x02, byte(a, ma) == 0x12), byte(b, mb) == byte(a, ma) | (8 if command else 9)))]
    n = 0
    for claim in alike(na, nb).values():
        valid(claim, now)
        n += 1
    for x in oa:
        if x != "miso":
            valid(oa[x] == ob[x], now)
            n += 1
    return n


def related(a, b, ra, rb, held):
    """a: the port that got 0x03, b: the one that got 0x0B. ra, rb: it asked for a word one clock ago. held(address): the memory"""
    n, k, high = a["bidx"], a["bit_cnt"], a["sck_d"] == 1
    data, odd = z3.UGE(n, 4), z3.Extract(0, 0, n) == 1
    turn = z3.And(high, k == 0, data)                       # b has gone on to the next byte, a does so when SCK falls
    word = z3.And(turn, z3.Not(odd))                        # and that byte begins a word

    def fetched(s, r):                                      # the word before `addr` is in rbuf, or on its way
        asked = z3.And(s["bus_req"] == 1, s["bus_we"] == 0)
        return z3.And(z3.Implies(asked, s["bus_addr"] == s["addr"] - 1), z3.Or(asked, r, s["rbuf"] == held(s["addr"] - 1)))
    even = z3.And(data, z3.Not(odd))
    rose, first = z3.And(n == 3, k == 0, high), z3.And(n == 3, k == 0)
    return {
        "counters": z3.And([a[x] == b[x] for x in ("sck_d", "bit_cnt", "bidx")]),
        "bits of this byte": z3.Implies(n != 0, z3.And([z3.Implies(z3.UGT(k, i), z3.Extract(i, i, a["sr_in"]) == z3.Extract(i, i, b["sr_in"])) for i in range(7)])),
        "commands": z3.Implies(n != 0, z3.And(a["cmd"] == 0x03, b["cmd"] == 0x0B)),
        "address": z3.And(z3.Implies(n == 2, z3.Extract(15, 8, a["addr"]) == z3.Extract(15, 8, b["addr"])),
                          z3.Implies(z3.UGE(n, 3), b["addr"] == z3.If(word, a["addr"] + 1, a["addr"]))),
        "nothing asked before the address is there": z3.And([z3.And(z3.Implies(s["bus_req"] == 1, z3.UGE(n, 3)), z3.Implies(r, z3.Or(z3.UGE(n, 3), z3.And(n == 0, k == 0)))) for s, r in ((a, ra), (b, rb))]),
        "only reads": z3.And([z3.Implies(s["bus_req"] == 1, s["bus_we"] == 0) for s in (a, b)]),
        "fetched": z3.Implies(z3.UGE(n, 3), z3.And(fetched(a, ra), fetched(b, rb))),
        "when a asks": z3.And(z3.Implies(a["bus_req"] == 1, z3.Or(rose, z3.And(even, k == 0, z3.Not(high)))),
                              z3.Implies(z3.And(ra, n != 0), z3.Or(first, z3.And(even, k == z3.If(high, z3.BitVecVal(1, 3), z3.BitVecVal(0, 3)))))),
        "when b asks": z3.And(z3.Implies(b["bus_req"] == 1, z3.Or(rose, z3.And(even, k == 0, high))), z3.Implies(z3.And(rb, n != 0), z3.And(k == 0, z3.Or(n == 3, even)))),
        "word that is sent": z3.Implies(z3.And(data, z3.Not(word)), a["cur"] == b["cur"]),
        "word that b has begun": z3.Implies(word, b["cur"] == a["rbuf"]),
        "MISO": z3.Implies(data, b["sr_out"] == z3.If(turn, z3.If(odd, z3.Extract(7, 0, a["cur"]), z3.Extract(15, 8, a["rbuf"])),
                                                      z3.If(high, z3.Concat(z3.Extract(6, 0, a["sr_out"]), z3.BitVecVal(0, 1)), a["sr_out"]))),
    }


def same(command=True):
    r = port(SRC)
    held = z3.Function("held", z3.BitVecSort(16), z3.BitVecSort(16))
    sck, csn, ma, mb = z3.BitVecs("sck csn mosi_a mosi_b", 1)
    side = []
    for name, mosi in (("a", ma), ("b", mb)):
        asked, at = z3.Bool(name + "_asked"), z3.BitVec(name + "_at", 16)
        s, nx, out = with_state(r, name, {"rst": z3.BitVecVal(0, 1), "sck": sck, "csn": csn, "mosi": mosi, "greet": z3.BitVec("greet", 32), "bus_rvalid": BIT(asked), "bus_rdata": held(at)})
        side.append((s, asked, at, nx, out))
    (a, ra, ta, na, oa), (b, rb, tb, nb, ob) = side
    asks = lambda s: z3.And(s["bus_req"] == 1, s["bus_we"] == 0)
    now = [*related(a, b, ra, rb, held).values(), z3.Implies(ra, ta == a["addr"] - 1), z3.Implies(rb, tb == b["addr"] - 1)]
    begins = z3.And(a["bidx"] == 0, a["bit_cnt"] == 7, sck == 1, a["sck_d"] == 0, csn == 0)
    pins = [z3.Implies(begins, z3.And(byte(a, ma) == (0x03 if command else 0x0B), byte(b, mb) == 0x0B)), z3.Implies(a["bidx"] != 0, ma == mb)]
    n = 0
    for claim in related(na, nb, asks(a), asks(b), held).values():
        valid(claim, [csn == 1, *pins, a["bus_req"] == 0, b["bus_req"] == 0])                    # CS_n high: it holds, whatever was before
        valid(claim, now + pins)                                                                 # and every clock keeps it
        n += 2
    valid(z3.Implies(asks(a), a["bus_addr"] == a["addr"] - 1), now + [z3.UGE(a["bidx"], 3)])
    valid(oa["miso"] == ob["miso"], now + [a["sck_d"] == 0, z3.UGE(a["bidx"], 4)])               # SCK is low: the host may take MISO
    # each of the two asks for the words in a row, the first one for real and the others ahead
    for s, nx in ((a, na), (b, nb)):
        valid(z3.Implies(z3.And(nx["bus_req"] == 1, s["bidx"] == 2), z3.And(nx["bus_spec"] == 0, nx["addr"] == nx["bus_addr"] + 1)), now + pins)
        valid(z3.Implies(z3.And(nx["bus_req"] == 1, z3.UGT(s["bidx"], 2)), z3.And(nx["bus_spec"] == 1, nx["bus_addr"] == s["addr"], nx["addr"] == s["addr"] + 1)), now + pins)
        n += 2
    return n + 2


def order(s, gone, r1, r2, q):
    """What is true at every clock of 0x1B. gone: words that have left the queue. r1, r2: a request one or two clocks ago, with its word. q: the queue, from its head on"""
    n, k, high = s["bidx"], s["bit_cnt"], s["sck_d"] == 1
    even, data = z3.Extract(0, 0, n) == 0, z3.UGE(n, 4)
    taking, looking = z3.And(s["bus_req"] == 1, s["bus_spec"] == 0), z3.And(s["bus_req"] == 1, s["bus_spec"] == 1)
    taken = gone + ONE(taking, 16)
    begun = z3.And(data, even, k == 0)                                                            # the word is on MISO, and nobody has taken a bit
    ahead = z3.Or(begun, z3.And(data, z3.Not(even), k != 0), n == 3)                              # the next word is in rbuf or on its way
    word = z3.If(begun, q(taken), q(taken - 1))
    edges = 1 + 2 * z3.ZeroExt(5, k) - ONE(high, 8)                                              # of SCK since the byte before was complete
    after = z3.If(n == 3, z3.BitVecVal(0, 8), z3.BitVecVal(2, 8))                                # so many of them when the chip looks
    return {
        "the command": z3.Implies(n != 0, s["cmd"] == 0x1B),
        "only reads, at one address": z3.Implies(s["bus_req"] == 1, z3.And(s["bus_we"] == 0, s["bus_addr"] == s["addr"], z3.UGE(n, 3))),
        "taken with the first bit": z3.Implies(taking, z3.And(data, even, k == 1, high)),
        "looked at": z3.Implies(looking, z3.Or(z3.And(n == 3, k == 0, high), z3.And(data, z3.Not(even), k == 1, high))),
        "the next word": z3.Implies(ahead, z3.Or(s["rbuf"] == q(taken), looking, z3.And(r1[0], r1[1] == q(taken)), z3.And(r2[0], r2[1] == q(taken)))),
        "how long a look takes": z3.Implies(z3.And(ahead, s["rbuf"] != q(taken), z3.Not(looking)), z3.And(z3.Or(n == 3, z3.Not(even)), z3.Or(
            z3.And(r1[0], z3.ULE(edges, after + 1)), z3.And(r2[0], z3.ULE(edges, after + 2))))),
        "every answer comes soon": z3.And([z3.Implies(r[0], z3.Or(
            z3.And(n == 0, z3.ULT(k, late)), z3.And(n == 3, z3.ULE(edges, late), r[1] == q(taken)),
            z3.And(data, z3.UGE(edges, 2), z3.ULE(edges, 2 + late), r[1] == z3.If(even, q(taken - 1), q(taken))))) for r, late in ((r1, 1), (r2, 2))]),
        "the word that is sent": z3.Implies(data, z3.Extract(7, 0, s["cur"]) == z3.Extract(7, 0, word)),
        "MISO": z3.Implies(data, s["sr_out"] == z3.If(even, z3.Extract(15, 8, word), z3.Extract(7, 0, word)) << z3.ZeroExt(5, k)),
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
    now = list(order(s, gone, (v1, w1), (v2, w2), q).values())
    later = order(nx, gone + ONE(takes, 16), (asks, q(gone)), (v1, w1), q)
    pins = [z3.Implies(z3.And(s["bidx"] == 0, s["bit_cnt"] == 7), byte(s, mosi) == 0x1B)] if command else []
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
    place = z3.If(even, z3.BitVecVal(15, 16), z3.BitVecVal(7, 16)) - z3.ZeroExt(13, k)
    rises = z3.And(s["sck_d"] == 0, sck == 1, csn == 0, z3.UGE(s["bidx"], 4), z3.Not(asks))
    valid(out["miso"] == z3.Extract(0, 0, z3.LShR(z3.If(first, q(gone), q(gone - 1)), place)), now + [rises])
    valid(z3.And(nx["bus_req"] == 1, nx["bus_spec"] == 0) == z3.And(rises, first), now + [z3.Not(asks), *pins])
    # the first look is on the bus one clock after byte 3 of the greeting was taken: what it promises is there
    valid(nx["sr_out"] == z3.Extract(7, 0, greet), now + [*pins, csn == 0, s["bidx"] == 2, nx["bus_req"] == 1])
    return n + 3


CONTROLS = (lambda: old(never=False), lambda: writes(command=False), lambda: same(command=False), lambda: queue(command=False), lambda: forgets.prove(quiet_clock=False, **NEW))

if __name__ == "__main__":
    print("old", old(), "writes", writes(), "same", same(), "queue", queue(), "forgets", forgets.prove(**NEW))
    for f in CONTROLS:
        try:
            f()
            sys.exit("CONTROL WITHOUT EFFECT")
        except Counterexample:
            print("control fails, as it must")
