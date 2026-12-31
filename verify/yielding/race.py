"""python yielding/race.py SEED 0 20: several senders begin at once on one wire (who puts a 0 on it wins against a 1), as on CAN or I2C, and how short a bit may be.

Up to three bit-engines of the chip and a perfect sender in this bench each have a number and a value. The bench gives the start (one bit low). Then all send their number, and who sees
a 0 where it sent a 1 has to be silent before the next bit. In the end only the lowest number is left, and its value has to be on the wire as if nobody else had been there. The strict
judge looks at the wire on every clock in the middle of each bit, and at the collision flags: they are set in the losers and in nobody else. In some races one bit of the value is
damaged (pulled low by force): that is no lost race, and the sender goes on.

`old`: the program for the chip that we have (send, read back, jump). `in`: `yield` in every bit and an `in` in the middle of each bit of the number. `look`: `look yield` in the number
bits and the bit behind them, `yield` in the rest. `early`: the perfect sender begins so many clocks before the engines. (`in` and `early` are from another thread's check.)"""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib.board import Board, R  # noqa: E402  (first: it sets the paths)
from braavos.bitasm import assemble as bits  # noqa: E402
from design import CHIP, TOP  # noqa: E402


def pause(op, ticks):
    """`op`, and the next instruction `ticks` ticks after it"""
    out = [f"{op} [{min(7, ticks - 1)}]"]
    ticks -= min(8, ticks)
    return out + (pause("nop", ticks) if ticks else [])


def program(kind, x, a, d):
    """A tick is a clock, a bit x ticks. An output is on the wire 2 to 3 clocks after its tick, an input is about a clock old"""
    p = ["set l0=1", ".wrap_target", "w: pull block", f"ld x {d - 1 - (kind != 'old')}", "wait fall l0 resync"] + (pause("nop", x - 3) if x > 3 else [])
    if kind == "old":
        see = max(3, min(x - 2, 4 + (x - 6) // 2))                              # (from the output to the look at it)
        for _ in range(a):
            p += pause("out l0 tsr", see) + ["in l0"] + ["jmp coll e"] + (pause("nop", x - see - 2) if x > see + 2 else [])
    elif kind == "in":
        see = max(3, min(x - 1, 4 + (x - 5) // 2))
        for _ in range(a):
            p += pause("out l0 tsr yield", see) + ["in l0"] + (pause("nop", x - see - 1) if x > see + 1 else [])
        p += pause("out l0 tsr yield", x)
    else:
        for j in range(a + 1):
            p += pause("out l0 tsr " + {"no look": "yield", "no yield": "look"}.get(kind, "look yield"), x)
    rest = "out l0 tsr" + {"old": "", "no yield": ""}.get(kind, " look yield" if kind == "look at all" else " yield")
    p += [("b: " * (k == 0)) + q for k, q in enumerate(pause(rest, x - 1))] + ["jmp x-- b"]
    return p + (["set l0=1", "jmp w", "e: jmp w"] if kind == "old" else ["set l0=1", ".wrap"])


class Race:
    early = 0

    def __init__(self, seed):
        self.seed, r = seed, random.Random(seed)
        self.a, self.d, self.delay = r.randint(3, 6), r.randint(3, 8), r.randint(0, 1)

    def __str__(self):
        return f"{self.a} bits of number, {self.d} of value, {self.delay} clocks of cable"

    def run(self, kind, x, rounds=40):
        """None if every round is right with x clocks to a bit, or what is wrong"""
        n, r = self.a + self.d, random.Random(f"{self.seed}/rounds")
        try:
            words = bits("\n".join(program(kind, x, self.a, self.d)))
        except Exception as e:
            return f"no program: {e}"
        b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        for e in range(3):
            b.setup_engine(e, words, 1, R.shift_cfg(tx_bits=n & 15, rx_bits=0, autopull=False, autopush=False), 0, R.lane_cfg({0: {"od"}}), e, 0, 0, 0)
            b.write(R.glob(R.G_PINSEL) + R.uio(e), R.pinsel(e, 0))
        b.write(R.glob(R.G_CTRL), 0x507)
        self.mine, was, seen = 1, [1] * (self.delay + 1), []

        def wire(s):
            was.append(int((~s.uio_oe | s.uio_out) & 7 == 7) & self.mine)
            seen.append(was[-1])
            s.uio_in = 0xFF if was[-1 - self.delay] else 0xF8
        b.every_clock.append(wire)
        b.clock(100)
        for i in range(rounds):
            who = [e for e in range(4) if r.random() < 0.7] or [0]
            number = dict(zip(who, r.sample(range(1 << self.a), len(who))))
            value = {e: r.getrandbits(self.d) for e in who}
            word = {e: [number[e] >> j & 1 for j in range(self.a)] + [value[e] >> j & 1 for j in range(self.d)] for e in who}
            for e in who:
                if e < 3:
                    b.write(R.eng(e, R.E_TXFIFO), sum(v << j for j, v in enumerate(word[e])))
                    b.write(R.eng(e, R.E_FLAGS), 15)
            b.clock(r.randrange(20, 40))
            wins = min(who, key=lambda e: word[e][:self.a])
            left, want = set(who), []
            for j in range(self.a):
                want.append(min(word[e][j] for e in left))
                left = {e for e in left if word[e][j] == want[-1]}
            assert left == {wins}
            want += word[wins][self.a:]
            hurt = r.randrange(self.a, n) if r.random() < 0.3 else None
            if hurt is not None:
                want[hurt] = 0
            begin, alive = len(seen), 3 in who
            for j in range(-1, n + 2):
                bit = 0 if j < 0 else word[3][j] if alive and j < n else 1
                self.mine = bit & (j != hurt)
                b.clock(x - self.early * (j == -1))
                if alive and 0 <= j < self.a and bit and not seen[-1]:
                    alive = False
            self.mine = 1
            b.clock(5)
            for j, v in enumerate([0] + want + [1, 1]):
                middle = seen[begin + j * x + -(-2 * x // 5):begin + j * x + -(-4 * x // 5)]
                if set(middle) != {v}:
                    return f"round {i}: {'start' if j == 0 else 'number' if j <= self.a else 'value' if j <= n else 'rest'}, bit {j - 1} is not {v}"
            for e in who:
                if e < 3 and (b.read(R.eng(e, R.E_FLAGS)) >> 1 & 1) != (e != wins):
                    return f"round {i}: engine {e} {'does not know that it lost' if e != wins else 'thinks that it lost'}"
        return None

    def lengths(self, kind, early=0):
        """The bits, 3 to 12 clocks, at which everything is right"""
        self.early = early
        return [x for x in range(3, 13) if not self.run(kind, x)]


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        t = Race(f"{seed}/{i}")
        print(i, t, *(f"\n   sender {e:+d}: " + str({k: t.lengths(k, e) for k in ("old", "in", "look")}) for e in (0, 1, 2)), flush=True)
