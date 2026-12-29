"""Devices of a maker that the chip knows, and others that only pretend.

  python3 maker.py devices SEED 0 40   made-up protocols: the lesson with the right signature, then three messages. Beside it: without the key
  python3 maker.py forge SEED 0 40     somebody has a signed lesson and changes it: one bit, a word more or less, the signature of another one"""

import random
import sys
from collections import Counter

import signed  # isort: skip  (first: it sets the paths)
from design import CHIP, TOP
from lesson import Lesson, seal
from lib.board import Board
from made_up import Protocol
from plug import R, Socket, visit
from signed import CHIP_KEY

WAIT = 60000                            # clocks for looking at a signature


class Signed(Socket):
    """The chip that knows a key. `key`: the one that the device's maker has. `by`: this module, or the one of `../lock/`"""

    def __init__(self, key=CHIP_KEY, change=(), by=signed):
        Board.__init__(self, CHIP, TOP, uio_in=0xF0, ena=1)
        self.by, self.names, self.level, self.plan, self.out = by, by.start(self, CHIP_KEY, change), [0, 0, 0], [], []
        self.foul, self.allowed, self.key = [], 0, key
        self.every_clock.append(self.wires)

    def teach(self, words, rest):
        self.raw(self.by.sign(self.key, words), rest)

    def raw(self, words, rest):
        super().teach(words, rest)
        self.clock(WAIT)

    def forgive(self):
        """Without the long pause, which has a test of its own"""
        at = R.SRAM_BASE + self.names["DEAF"]
        while self.read(at):                                    # (the byte-engine may just be counting there)
            self.write(at, [0])
            self.clock(500)

    def patient(self):
        """Until the chip listens to lessons again. Clocks"""
        n = 0
        while self.read(R.SRAM_BASE + self.names["DEAF"]):
            self.clock(20000)
            n += 20000
        return n


def devices(seed, i, shortest=(40, 4000), by=signed):
    p = Protocol(seed, i, shortest)
    good, old = visit(Signed(by=by), p, random.Random(i)), visit(Socket(), p, random.Random(i))
    stranger = Signed([x ^ 1 for x in CHIP_KEY], by=by)
    return Counter({"protocols": 1, "signed": not any(good), "without signatures": not any(old),
                    "a stranger's": not any(visit(stranger, p, random.Random(i))), "a stranger moved a wire": bool(stranger.foul)})


def changed(words, other, r):
    """A signed lesson without its checksum, and what somebody without the key can make of it"""
    way, ws = r.choice(["bit", "longer", "shorter", "sign", "swap", "zero"]), list(words)
    if way == "bit":
        ws[r.randrange(len(ws))] ^= 1 << r.randrange(16)
    if way == "longer":
        ws[-2:-2] = [r.getrandbits(16) for _ in range(r.randint(1, 2))]
        ws[0] += len(ws) - len(words)
    if way == "shorter" and ws[0] & 0xFF > 2:
        k = r.randint(1, 2)
        del ws[-2 - k:-2]
        ws[0] -= k
    if way == "sign":
        ws[-2:] = other[-2:]
    if way == "swap":
        a, b = r.sample(range(1, len(ws) - 2), 2)
        ws[a], ws[b] = ws[b], ws[a]
    if way == "zero":
        ws[-2:] = [0, 0]
    return way, ws


def forge(seed, i, by=signed):
    """Whether the chip took it. It may only take what is the same as the signed one"""
    r = random.Random(f"{seed}/{i}/forge")
    b, out = Signed(by=by), Counter()
    p, q = Protocol(seed, 2 * i), Protocol(seed, 2 * i + 1)
    mine, other = by.sign(CHIP_KEY, Lesson(p).words)[:-2], by.sign(CHIP_KEY, Lesson(q).words)[:-2]
    for _ in range(4):
        way, ws = changed(mine, other, r)
        b.forgive()
        before = b.learned()
        b.raw(seal(ws), p.rest)
        took = b.learned() != before
        out[f"{way}: " + ("nothing changed" if ws == mine else "taken" if took else "refused")] += 1
        assert ws != mine or took
    b.forgive()
    out["then the right one: " + ("right" if not any(visit(b, p, r, 1)) else "wrong")] += 1
    return out


if __name__ == "__main__":
    what, seed, a, z = {"devices": devices, "forge": forge}[sys.argv[1]], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    print(dict(sorted(sum((+what(seed, i) for i in range(a, z)), Counter()).items())))
