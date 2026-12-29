"""Is the lock's refusal the same length whether or not part of the signature is right?

A lock that needs more clocks to refuse a lesson whose first (or second) half of the signature happens to match tells the difference between a half that is
right and one that is wrong. Then the two halves could be found one after the other, 65,536 tries each, instead of all 32 bits together. So the chip must
reach the point where it marks itself deaf at the very same clock for every wrong signature. This measures that clock from inside, over forged lessons whose
first half, second half, or neither matches; a lock that is constant-time here gives nothing away."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("lock", "signed")]

import lock  # noqa: E402  (first: it sets the paths)
import signed  # noqa: E402
from lesson import CLOCK, Lesson, pulses, seal  # noqa: E402
from made_up import Protocol  # noqa: E402
from maker import Signed  # noqa: E402
from plug import R  # noqa: E402
from signed import CHIP_KEY  # noqa: E402

HALVES = (("""        xor  r2, r3
        ld   r3, [r0+VEIL]
        xor  r1, r3
        or   r1, r2                     ; both halves are compared at once, or the time would tell which one is right (`../whisper/`)
""".replace("VEIL", str(lock.VEIL)), "        sub  r2, r3\n"),)            # the lock as it was at first: one half here, the other one after the lesson is unveiled
WAYS = "wrong", "first half right", "second half right"


def lessons(seed, by):
    """(a body and its signature, a good lesson of another device)"""
    found, i = [], 0
    while len(found) < 2:
        try:
            found.append(Lesson(Protocol(seed, i)).words)
        except ValueError:
            pass
        i += 1
    return found[0][:-2], by.signature(CHIP_KEY, found[0][:-2]), by.sign(CHIP_KEY, found[1])


def forge(sign, way, r):
    a, b = (x ^ r.randrange(1, 0x10000) for x in sign)
    return [sign[0] if way == 1 else a, sign[1] if way == 2 else b]


class Quick:
    """The chip, played at full speed: only edges of W0"""

    def __init__(self, by, change=()):
        self.b = b = Signed(by=by, change=change)
        self.s = b.sim
        b.clock(2000)
        self.deaf = R.SRAM_BASE + b.names["DEAF"]
        self.ready = self.s.snapshot()

    def restart(self):
        self.s.restore(self.ready)

    def play(self, words):
        now, (edges, end) = 0, pulses(words)
        for t, v in edges + [(end, 0)]:
            at = round(t / CLOCK)
            self.s.clocks(at - now)
            now = at
            self.s.uio_in = 0xF0 | v

    def refusal(self, words, most=40000):
        """Clocks from the end of the lesson to the moment when the chip is deaf, None if it never is. (Read from inside, the wires show it later)"""
        self.restart()
        self.play(words)
        state, low, high = self.s.snapshot(), 0, most

        def is_deaf(n):
            self.s.restore(state)
            self.s.clocks(n)
            return self.b.read(self.deaf) != 0
        if not is_deaf(high):
            return None
        while high - low > 1:
            half = (low + high) // 2
            low, high = (low, half) if is_deaf(half) else (half, high)
        return high


def times(by, seed, n, change=()):
    """{way: the times that were seen}"""
    q, r = Quick(by, change), random.Random(seed)
    body, sign, _ = lessons(seed, by)
    out = {w: sorted({q.refusal(seal(body + forge(sign, k, r))) for _ in range(n)}) for k, w in enumerate(WAYS)}
    out["right"] = q.refusal(seal(body + sign))
    return out


if __name__ == "__main__":
    for name, by, change in (("idea 68", signed, ()), ("idea 69 at first", lock, HALVES), ("idea 69 now", lock, ())):
        for seed in range(3):
            print(name, times(by, seed, 4, change))
