"""python washing/swap.py [N]: one engine gets another program while its three neighbours go on.

Two chips with the same three random programs in engines 1 to 3. On the first one engine 0 runs a random program with random settings too, until the host washes it (wash.py) and gives it a new
one. On the second one engine 0 has done nothing since the reset and gets the same new program on the same clock. No pin may ever show a difference, on any clock: the neighbours don't notice
the exchange, and the newcomer doesn't notice who was there before. The control: without the washing."""

import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../fuzz")]

from lib.board import Board, R, run  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from washing import wash  # noqa: E402

READY = 60000                                   # clock on which the new program is loaded


def words(rng, n):
    return [rng.getrandbits(16) for _ in range(n)]


def program(rng):
    """Random instructions without a wait that may last for ever, and settings that keep the engine moving"""
    code = [w for w in words(rng, 400) if w >> 13 not in (1, 7) and not (w >> 13 == 6 and w >> 4 & 15 in (6,) + (0, 1) * (w & 1))][:32]
    shift = R.shift_cfg(rng.randrange(16), rng.randrange(16), *(rng.getrandbits(1) for _ in range(2)), autopull=False, autopush=rng.getrandbits(1))
    return code, [0, 31, rng.randrange(1, 6), rng.getrandbits(8), shift, rng.getrandbits(14) & ~0x3000 | rng.randrange(2) << 12], rng.choice((0x99, 0x88, 0x11, 0xAA))


def give(b, e, prog):
    """The new program as test/braavos_host.py's setup_engine would load it, and its two pins"""
    code, settings = prog[:2]
    b.write(R.BANK_BASE + R.STORE_WORDS * e, code)
    b.write(R.eng(e, R.E_START), settings + [prog[2], R.lane_in(2 * e, 2 * e + 1), R.lane_in(2 * e + 1, 2 * e), 0])
    b.write(R.glob(R.G_PINSEL) + 2 * e, [R.pinsel(e, 0), R.pinsel(e, 1)])


def run_one(seed, old, washed):
    """What the pins do on every clock, and what the host reads from engine 0 at the end"""
    rng, noise = random.Random(f"swap {seed}"), random.Random(f"wires {seed}")
    programs, extra = [program(rng) for _ in range(5)], words(rng, 15)
    wave = []
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)

    def wires(s):
        wave.append(s.uio_out | s.uio_oe << 8)
        if b.n % 53 == 0:
            s.uio_in = noise.getrandbits(8)
    b.every_clock.append(wires)
    for e in (1, 2, 3):
        give(b, e, programs[e])
    b.write(R.glob(R.G_CTRL), 0xE)
    if old:
        give(b, 0, programs[0])
        b.write(R.eng(0, R.E_REFLEX), extra[:8])
        for x in extra[8:12]:
            b.write(R.eng(0, R.E_TXFIFO), x)
        b.write(R.glob(R.G_CTRL), 1)
        b.clock(2000 + 997 * seed % 3000)
        if washed:
            run(wash.wash(b.host, 0))
        else:
            b.write(R.glob(R.G_CTRL), 0x10)
    b.clock(READY - b.n)                        # the assembly of the new program begins on the same clock on both
    give(b, 0, programs[4])
    for x in extra[12:]:
        b.write(R.eng(0, R.E_TXFIFO), x)
    flags = b.read(R.eng(0, R.E_FLAGS))
    b.write(R.glob(R.G_CTRL), 1)
    began = b.n - 20
    b.clock(READY + 20000 - b.n)
    return wave, began, [flags] + [b.read(R.eng(0, a)) for a in list(range(1, 13)) + [14, 15, R.E_YCNT, R.E_LANES]]


def one(seed, washed=True):
    """(clocks on which a neighbour's pin differs, clocks on which the newcomer differs, does it read the same, edges of the neighbours, edges of the newcomer)"""
    (a, began, ra), (b, _, rb) = run_one(seed, True, washed), run_one(seed, False, washed)
    near = [(x ^ y) & 0xFCFC for x, y in zip(a, b)]
    new = [(x ^ y) & 0x0303 for x, y in zip(a[began:], b[began:])]
    edges = lambda w, mask: sum((x ^ y) & mask != 0 for x, y in zip(w, w[1:]))
    return sum(map(bool, near)), sum(map(bool, new)), ra == rb, edges(b, 0xFCFC), edges(b[began:], 0x0303)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    with multiprocessing.Pool() as pool:
        for washed in (True, False):
            r = pool.starmap(one, [(k, washed) for k in range(n)])
            print(f"{'washed' if washed else 'control, only stopped'}: neighbours the same {sum(not x[0] for x in r)} of {n}, newcomer the same {sum(not x[1] and x[2] for x in r)} of {n}; "
                  f"edges {sum(x[3] for x in r):,} and {sum(x[4] for x in r):,}; newcomers with at least 20 edges {sum(x[4] >= 20 for x in r)}")
