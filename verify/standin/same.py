"""python standin/same.py OLD_SRC [--seeds N]: the chip under test (VERIFY_SRC) beside the half-clock chip, nothing new switched on.

Random engine programs, set-ups, memory, byte-engine programs, host traffic and input pins; every output pin has to be the same on every
clock. Left out, because they can mean something new: far loads and stores, `jmp late`, the words of the checksum and of undo, the LATE bits, GCTRL 11 and 12, bits 11 up of a CRC unit's
set-up (only the host writes it here), the registers A8 to AD, B4 to B7, BA and C0 to CF.
What each run moved is counted, so that a run in which nothing happens shows."""
import argparse
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]
from fuzz.design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402

NEW = set(range(0xA8, 0xAE)) | set(range(0xB4, 0xB8)) | set(range(0xC0, 0xD0)) | {0x90, 0xA0, 0xBA} | {11, 14, 43, 46, 75, 78, 107, 110}
OLD_PORTS = [p for p in range(256) if p not in NEW and p != 0x80]


class Pair(Board):
    def __init__(self, old):
        self.old = Board([os.path.join(old, os.path.basename(f)) for f in CHIP if os.path.basename(f) not in ("braavos_feeder.v", "braavos_learn.v", "sram_fast.v")]
                         + [CHIP_RAM], TOP, uio_in=0xFF, ena=1)
        self.moves = 0
        super().__init__(CHIP, TOP, uio_in=0xFF, ena=1)

    def clock(self, n=1):
        a, b = self.sim, self.old.sim
        for _ in range(n):
            a.ui_in = b.ui_in = self.spi | self.ui
            a.uio_in = b.uio_in = self.uio
            b.rst_n = a.rst_n
            before = a.uio_out, a.uo_out
            a.clock()
            b.clock()
            self.n += 1
            now = a.uio_out, a.uo_out
            assert (now, a.uio_oe) == ((b.uio_out, b.uo_out), b.uio_oe), self.n
            self.moves += now != before

    uio = 0xFF


CHIP_RAM = [f for f in CHIP if f.endswith("sram_fast.v")][0]


def bit_word(r):
    while True:
        w = r.getrandbits(16)
        if w >> 13 == 0 and w >> 8 & 15 in (11, 12) or w >> 13 == 6 and w >> 4 & 15 in (8, 9) or w >> 13 in (2, 3) and w & 1:
            continue                                # jmp late, jmp badsum, keep, undo, out sum, in sum
        if w >> 13 == 6 and w >> 4 & 15 == 6 and r.random() < .9:
            continue                                # few halts
        return w


def byte_word(r):
    w = r.getrandbits(16)
    if w >> 12 in (6, 7):
        w = w & 0xFF00 | r.choice(OLD_PORTS)
    if w >> 12 in (4, 5):
        w &= 0xFE1F                                 # loads and stores reach words 0 to 31 only: elsewhere they could switch on something new
    if w >> 12 == 5:
        w &= 0xF1FF                                 # and store 0, a harmless instruction
    if w >> 12 == 15:
        w &= ~1
    return w


def one(a):
    seed, old = a
    r = random.Random(f"same {seed}")
    p = Pair(old)
    p.write(R.SRAM_BASE, [byte_word(r) for _ in range(512)])
    for e in range(4):
        p.write(R.BANK_BASE + 32 * e, [bit_word(r) for _ in range(32)])
        p.write(R.eng(e, 1), [r.randrange(32), r.randrange(32) << 8 | r.randrange(32), r.randint(0, 6), r.getrandbits(14), r.getrandbits(12), r.getrandbits(14),
                              r.getrandbits(16), r.getrandbits(13), r.getrandbits(13), r.getrandbits(4)])
        p.write(R.eng(e, 16), [r.getrandbits(16) for _ in range(8)])
    p.write(R.glob(R.G_PINSEL), [r.getrandbits(5) | 16 for _ in range(14)])
    for u in (0x90, 0xA0):
        p.write(R.CSR_BASE + u, [r.getrandbits(11)] + [r.getrandbits(16) for _ in range(4)])
    p.write(R.glob(R.G_CTRL), 0x10F if r.random() < .8 else 0xF)
    for _ in range(300):
        k = r.random()
        if k < .3:
            p.ui, p.uio = r.getrandbits(5), r.getrandbits(8)
        elif k < .5:
            p.write(R.eng(r.randrange(4), 12), r.getrandbits(16))
        elif k < .6:
            p.write(R.glob(R.G_CTRL), r.getrandbits(10) & 0x1FF)
        elif k < .75:
            p.read(R.CSR_BASE + r.choice(OLD_PORTS), 1)
        elif k < .85:
            p.write(R.SRAM_BASE + r.randrange(512), byte_word(r))
        elif k < .9:
            p.read(R.SRAM_BASE + r.randrange(500), r.randint(1, 8))
        p.clock(r.randint(1, 60))
    return p.n, p.moves


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("old")
    a.add_argument("--seeds", type=int, default=100)
    a.add_argument("--jobs", type=int, default=2)
    a = a.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        got = pool.map(one, [(s, a.old) for s in range(a.seeds)])
    print(f"{len(got)} runs, {sum(n for n, _ in got)} clocks, pins moved on {sum(m for _, m in got)} (least {min(m for _, m in got)}), no difference")
