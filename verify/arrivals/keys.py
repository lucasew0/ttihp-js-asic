"""The same for the PS/2 keyboard: keys come from our host at any moment, while the computer sends commands and resets the keyboard.

  python arrivals/keys.py SEED 0 4

Every key is used once, down (one byte) and up (F0 and the byte). After a reset keys may be missing, but no key may go down that nobody has pressed: that would
be the second byte of "up" without its first."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../partner"), os.path.join(HERE, "..")]

from moves import Beside, tick  # noqa: E402
from ps2 import Host, R  # noqa: E402

CODES = [c for c in range(1, 0x80) if c not in (0x02,)]


def trial(seed, i, keys=15):
    """-> (keys, bytes from the keyboard, resets, what is wrong)"""
    r, h = random.Random(f"{seed}/{i}"), Host()
    side = Beside(h.b)
    h.bytes(0xAA)
    codes, resets = r.sample(CODES, keys), 0

    async def put(byte):
        while await side.host.read(R.glob(R.MBOX_STAT)) & 7 > 3:
            for _ in range(600):
                await tick()
        await side.host.write(R.glob(R.MBOX), byte)

    async def hands():
        for k in codes:
            await put(k)
            await put(0xF0)
            await put(k)
            for _ in range(r.randrange(0, 200_000)):
                await tick()
    side.job = hands()
    while side.job:
        h.wait(r.uniform(0, 6000))
        c = r.choice((0xEE, 0xF4, 0xFF, None, None))
        if c:
            h.send(c)
            resets += c == 0xFF
            h.wait(r.choice((0, 300, 2500)))
    h.wait(8000)
    downs, up = [], False
    for b in h.got:
        if b in (0xFA, 0xEE, 0xFE):
            continue
        if b == 0xAA:
            up = False
        elif b == 0xF0:
            up = True
        else:
            downs += [] if up else [b]
            up = False
    twice = sorted({hex(d) for d in downs if downs.count(d) > 1 or d not in codes})
    return keys, len(h.got), resets, h.errors[:2] or (f"pressed by nobody: {twice}" if twice else None)


if __name__ == "__main__":
    for i in range(int(sys.argv[2]), int(sys.argv[3])):
        print(i, *trial(sys.argv[1], i), flush=True)
