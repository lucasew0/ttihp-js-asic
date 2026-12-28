"""The message that the proof found: a short spike on the clock right behind a START, and then an address and data for a device that is not there"""

import random

import crowd_rules  # noqa: F401  (first: it sets the paths)
from crowd import crowd as C
from lib.board import R

DEVICES = {0x20 + i: [(17 * i + j, 0xFF) for j in range(8)] for i in range(12)}
HOLD = 6                                # clocks from the START to the spike


def send(b, address, data=(), spike=0, half=30):
    """Writes `data`; the acknowledges. `spike`: for so many clocks the clock is low where it should stay high"""
    s = b.sim

    def pulls():
        return s.uio_oe >> C.SDA & 1 and not s.uio_out >> C.SDA & 1

    def wires(scl, sda, clocks):
        for _ in range(clocks):
            s.uio_in = 0xFC | (sda and not pulls()) << C.SDA | scl << C.SCL
            b.clock()

    wires(1, 1, 2 * half)
    wires(1, 0, HOLD)
    wires(0, 0, spike)
    wires(1, 0, half)
    out = []
    for byte in [address << 1, *data]:
        for i in range(7, -1, -1):
            wires(0, byte >> i & 1, half)
            wires(1, byte >> i & 1, half)
        wires(0, 1, half)
        wires(1, 1, half // 2)
        out.append(not pulls())
        wires(1, 1, half // 2)
    wires(0, 0, half)
    wires(1, 0, half)
    wires(1, 1, 2 * half)
    return [int(x) for x in out]


def attack(address, listen=None, spike=1):
    """(acknowledges, words of the program that are different afterwards, do the devices still answer?)"""
    r, b = random.Random(address), C.crowd(DEVICES, listen=listen)
    n = len(C.program()[0])
    before = b.read(R.SRAM_BASE, n)
    acks = send(b, address, [r.getrandbits(8) for _ in range(3)], spike)
    after = b.read(R.SRAM_BASE, n)
    b.clock(500)
    return acks, sum(x != y for x, y in zip(before, after)), all(send(b, a) == [0] for a in list(DEVICES)[:2])


if __name__ == "__main__":
    for name, listen in (("before", crowd_rules.before()), ("repaired", None)):
        found = [attack(a, listen) for a in range(128) if a not in DEVICES]
        print(f"{name}: {len(found)} addresses without a device, acknowledged {sum(f[0][0] == 0 for f in found)}, program overwritten "
              f"{sum(f[1] > 0 for f in found)}, no device answers any more {sum(not f[2] for f in found)}")
