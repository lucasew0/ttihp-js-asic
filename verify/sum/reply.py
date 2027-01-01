"""python sum/reply.py: how soon can an answer come that depends on the checksum of the question?

Made-up protocols: a clock, data, a wire that is low during the message, a checksum of 5 to 16 bits behind it. Whoever has got a message with a right sum pulls a
fourth wire low, and stays silent if the sum is wrong. `alone`: one bit-engine does it all, it sees the sum as input 14. `usual`: the byte-engine compares the sum."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../../sw")]
import conftest  # noqa: E402,F401
from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from world import Board  # noqa: E402

LISTEN = """
.wrap_target
        wait low l2
        crcinit rx
low:    jmp pin l2 end
        jmp !pin l0 low
        in l1 crc
high:   jmp pin l2 end
        jmp pin l0 high
        jmp low
end:    {end}
no:     nop
.wrap
"""
END = dict(alone="""nop [1]
        jmp !pin l3 no
        set l0=0 [7]
        set l0=1""", usual="""irq
hold:   jmp doorbell yes
        jmp pin l2 hold
        jmp no
yes:    set l0=0 [7]
        set l0=1""")
COMPARE = """
        ldi  r3, 8
        ldi  r4, 0
        lui  r4, 1
        ldi  r5, 1
again:  waitev 0x40
        in   r1, 0x95
        out  r3, 0x0E
        sub  r1, r2
        bne  again
        out  r4, 0x0E
        nop
        lui  r6, 2
        out  r6, 0x0E
        b    again
"""


class Rule:
    """A checksum, as a data sheet would give it"""

    def __init__(self, r):
        self.width, self.reflect = r.randint(5, 16), r.random() < 0.5
        self.poly = r.randrange(1 << self.width) | 1
        self.init, self.xor = (r.choice((0, (1 << self.width) - 1, r.randrange(1 << self.width))) for _ in "ab")

    def run(self, bits):
        c, top = self.init, 1 << self.width - 1
        for b in bits:
            if self.reflect:
                c = c >> 1 ^ (self.poly if (c ^ b) & 1 else 0)
            else:
                c = c << 1 & 2 * top - 1 ^ (self.poly if bool(c & top) ^ b else 0)
        return c

    def seal(self, bits):
        c = self.run(bits) ^ self.xor
        order = range(self.width) if self.reflect else range(self.width - 1, -1, -1)
        return bits + [c >> i & 1 for i in order]

    @property
    def good(self):
        """What the unit holds after any message with a right sum"""
        return self.run(self.seal([1, 0, 1]))


def board(rule, way):
    b = Board(4)
    prog = assemble(LISTEN.format(end=END[way]))
    b.write(R.BANK_BASE, *prog.words)
    start, wrap = prog.start, prog.wrap | prog.wrap_target << 8
    for a, v in {R.E_START: start, R.E_WRAP: wrap, R.E_DIV_INT: 1, R.E_LANECFG: 0x0008, R.E_LANEIN0: 17 << 8 | 16, R.E_LANEIN1: 14 << 8 | 18}.items():
        b.write(R.eng(0, a), v)
    b.write(R.glob(R.CRC0), rule.width - 1 | rule.reflect << 5 | 1 << 6 | 1 << 9, rule.poly, 0, rule.init, rule.good)
    b.write(R.glob(R.G_PINSEL + R.uo(0)), R.pinsel(0, 0))
    if way == "usual":
        code = basm(f"        ldi  r2, {rule.good & 255}\n        lui  r2, {rule.good >> 8}\n" + COMPARE)[0]
        b.write(0, *code)
    b.ui = 4
    b.write(R.glob(R.G_CTRL), 1 | 0x100 * (way == "usual"))
    b.clock(200)
    return b


def ask(b, bits, half, gap, tail=2000):
    """Sends a message. Returns the clocks from its end to the answer, or None"""
    def step(n):
        for _ in range(n):
            b.clock()
            low.append(not b.chip.uo_out & 1)
    low = []
    b.ui = 0
    step(gap)
    for x in bits:
        b.ui = x << 1
        step(half)
        b.ui = x << 1 | 1
        step(half)
    b.ui = 0
    step(gap)
    assert not any(low)
    b.ui, low[:] = 4, []
    step(tail)
    return low.index(True) if any(low) else None


def trial(way, seed, messages=12):
    """(clocks from the end of a message to the answer, how many wrong ones were answered, how many right ones not)"""
    r = random.Random(seed)
    rule = Rule(r)
    b, took, wrong, lost = board(rule, way), [], 0, 0
    for n in range(messages):
        bits = rule.seal([r.randrange(2) for _ in range(r.randint(1, 80))])
        bad = n % 3 == 2
        if bad:
            bits[r.randrange(len(bits))] ^= 1
        t = ask(b, bits, r.randint(6, 15), r.randint(6, 20), 400)
        wrong += bad and t is not None
        lost += not bad and t is None
        if t is not None:
            took.append(t)
    return took, wrong, lost


if __name__ == "__main__":
    for way in ("usual", "alone"):
        got = [trial(way, s) for s in range(40)]
        took = [t for g in got for t in g[0]]
        print(f"{way:6} {len(took)} answers {min(took)} to {max(took)} clocks after the message; {sum(g[1] for g in got)} to damaged ones, {sum(g[2] for g in got)} missing")
