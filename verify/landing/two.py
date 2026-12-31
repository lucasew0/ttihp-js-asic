"""python landing/two.py SEED 0 8: two devices at once, each with a line of its own, and how fast they may be.

Device A asks: every word is an index, and the word at that place of a table has to be on A's other wire before A's next question is over. Device B talks without a pause: every word is
xored into a running sum, and the sum goes out on B's other wire. Widths, table and the ratio of the two speeds are made up; both speeds are then raised together until something is
missing, wrong or late. The same is done with the program that has only the old WAITEV (A first, and B first; the better one counts) and with the new one."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.board import Board, R  # noqa: E402  (first: it sets the paths)
from braavos.bitasm import assemble as bits  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from design import CHIP, TOP  # noqa: E402

TABLE = 256
A, B, HEAD = 0, 2, "ldi r2, 0\nldi r3, 0x20\nli r5, 0x100\n"
ASKED = "add r1, r5\nld r1, [r1]\nout r1, 0x2C\n"
TALKS = "xor r2, r1\nout r2, 0x6C\n"
PROGRAMS = {
    "A first": HEAD + f"wait: waitev 5\nin r1, 0x0B\nand r1, r3\nbeq b\nin r1, 0x0D\n{ASKED}b wait\nb: in r1, 0x4D\n{TALKS}b wait\n",
    "B first": HEAD + f"wait: waitev 5\nin r1, 0x4B\nand r1, r3\nbeq a\nin r1, 0x4D\n{TALKS}b wait\na: in r1, 0x0D\n{ASKED}b wait\n",
    "new": HEAD + f"wait: waitev 5, r1, jump\nb a\n{TALKS}b wait\na: {ASKED}b wait\n",
    "no jump": HEAD + f"wait: waitev 5, r1\nnop\n{TALKS}b wait\na: {ASKED}b wait\n"}       # control: takes A's words for B's


HEARS = "wait fall l0 resync\nnop\nld x {}\nb: in l0\njmp x-- b"                         # two ticks to a bit
SPEAKS = "set l0=1\n.wrap_target\npull block\nset l0=0\nld x {}\nb: out l0 tsr\njmp x-- b\nset l0=1\n.wrap"


class Two:
    """A device sends a start bit (low), its bits, lowest first, and two bits of rest; A also rests up to three bits more"""

    def __init__(self, seed):
        r = random.Random(seed)
        self.seed, self.width, self.ratio = seed, (r.randint(3, 7), r.randint(3, 12)), r.uniform(0.5, 2)
        self.table = [r.getrandbits(self.width[0]) for _ in range(1 << self.width[0])]

    def __str__(self):
        return f"A {self.width[0]} bits, B {self.width[1]} bits, a bit of A is {self.ratio:.2f} of B's"

    def chip(self, kind, bit):
        b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        b.write(TABLE, self.table)
        b.write(0, assemble(PROGRAMS[kind])[0])
        for e in range(4):
            n, u, hear = self.width[e // 2], round(bit[e // 2] * 128), e % 2 == 0      # u: half a bit, in 1/256 clocks
            b.setup_engine(e, bits((HEARS if hear else SPEAKS).format(n - 1)), u >> 8, R.shift_cfg(tx_bits=n, rx_bits=n, autopull=False, autopush=hear), 0,
                           R.lane_cfg({} if hear else {0: {"oe"}}), e, 0, 0, u & 255)
            if not hear:
                b.write(R.glob(R.G_PINSEL) + R.uio(e), R.pinsel(e, 0))
        b.write(R.glob(R.G_CTRL), 0x50F)
        b.clock(200)
        return b

    def run(self, kind, scale, words=50):
        """None if everything is right at `scale` clocks to a bit (geometric middle of the two speeds), or what is wrong"""
        r, bit = random.Random(f"{self.seed}/words"), (scale * self.ratio ** 0.5, scale / self.ratio ** 0.5)
        b, said, over, plan, sent, last = self.chip(kind, bit), [[], []], [], [], [[], []], [1, 1]
        for d, n, t in zip((0, 1), self.width, bit):
            at = b.n + 100 + r.uniform(0, 9 * t)
            while at < b.n + words * (min(self.width) + 3) * min(bit):
                w = r.getrandbits(n)
                said[d].append(w)
                plan += [(at + k * t, d, v) for k, v in enumerate([0, *(w >> i & 1 for i in range(n)), 1])]
                at += (n + 3) * t
                if d == 0:
                    over.append(at - 2 * t)
                    at += r.choice((0, 0, r.uniform(0, 3))) * t
        plan.sort()

        def wires(s):
            while plan and plan[0][0] <= b.n:
                _, d, v = plan.pop(0)
                s.uio_in = s.uio_in & ~(1 << 2 * d) | v << 2 * d
            for d in (0, 1):
                v = s.uio_out >> 2 * d + 1 & 1
                if v != last[d]:
                    last[d] = v
                    sent[d].append((b.n, v))
        b.every_clock.append(wires)
        b.clock(int(plan[-1][0] - b.n + 20 * max(bit) + 400))
        want, s = [[self.table[w] for w in said[0]], []], 0
        for w in said[1]:
            s ^= w
            want[1].append(s)
        for d, n, t in zip((0, 1), self.width, bit):
            got, edges = [], sent[d]
            at = next((x for x, v in edges if v == 0), None)
            while at is not None:
                level = lambda x: ([1] + [v for y, v in edges if y <= x])[-1]
                got.append((at, sum(level(at + (1.5 + i) * t) << i for i in range(n))))
                at = next((x for x, v in edges if v == 0 and x > at + (n + 0.7) * t), None)
            if [w for _, w in got] != want[d]:
                k = next((k for k, (x, y) in enumerate(zip([w for _, w in got], want[d])) if x != y), min(len(got), len(want[d])))
                return f"{'AB'[d]}: word {k} of {len(want[d])} missing or wrong"
            late = [k for k, (x, _) in enumerate(got) if d == 0 and k + 1 < len(over) and x > over[k + 1]]
            if late:
                return f"A: answer {late[0]} too late"
        return None

    def speed(self, kind):
        """bits per 1,000 clocks"""
        return 1000 / self.fastest(kind)

    def fastest(self, kind, slow=60.0):
        """The shortest bit in clocks at which everything is still right, going down from `slow` by 5 % a step"""
        best = None
        while slow > 4.2 and self.run(kind, slow) is None:
            best, slow = slow, slow * 0.95
        return best


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        t = Two(f"{seed}/{i}")
        f = {k: t.fastest(k) for k in ("A first", "B first", "new")}
        print(i, t, {k: v and round(v, 1) for k, v in f.items()}, flush=True)
