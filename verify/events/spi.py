"""An SPI target (mode 0, most significant bit first) that knows its chip select."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if __name__ == "__main__":
    sys.path.insert(0, HERE)
from walk import Program, R, on_the_chip, walk  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "../cores"))
from firmware import SPI_TARGET as OLD  # noqa: E402

# l0 SCK, l1 MOSI, l2 CS, l3 MISO. A frame may end anywhere: bits of an unfinished byte are dropped, and the next frame starts
# with a fresh reply. A reply is fetched when SCK falls after the byte before it, so if the frame ends there it is lost.
TARGET = """
idle:   clr rx
        wait low l2
        pull
        ld x 8
        jmp high                ; SCK may still be high from other traffic
byte:   pull
        ld x 7
bit:    out l3 tsr
low:    jmp pin l2 idle
        jmp !pin l0 low
        in l1
high:   jmp pin l2 idle
        jmp pin l0 high
        jmp x-- bit
        jmp byte
"""
REPLY = 0xA6
IDLE = {"sck": 0, "mosi": 0, "cs": 1}


def target(text=TARGET, autopull=False):
    return Program(text, {0: "sck", 1: "mosi", 2: "cs", 3: "miso"}, {3: "oe"}, R.shift_cfg(tx_bits=8, rx_bits=8, tx_lsb=False, rx_lsb=False, autopull=autopull),
                   queue=[REPLY] * 4)


class Rules:
    """State: (bits of this byte so far, their value)."""

    def begin(self):
        return 0, 0

    def step(self, r, before, seen, words, holds):
        n, v = r
        w, want = seen[-1], []
        if w["cs"]:
            n = v = 0
        elif w["sck"] > before["sck"]:
            n, v = n + 1, v << 1 | w["mosi"]
            if n == 8:
                want = [v]
        elif n == 8 and not w["sck"]:
            n = v = 0
        if words != want:
            return r, f"the host gets {[hex(x) for x in words] and 'a wrong byte' or 'nothing'} {'after eight clocks' if want else 'when no byte is complete'}"
        if not w["cs"] and not w["sck"] and w["miso"] != REPLY >> 7 - n & 1:
            return r, "a wrong bit on MISO"
        return (n, 0 if n == 8 else v), None


def show(program, what):
    n, tried, wrong = walk(program, Rules(), tuple(IDLE), IDLE)
    print(f"{what}: {n} situations, {tried} changes, {len(wrong)} kinds of mistake")
    for why, way in wrong.items():
        w, out = dict(IDLE), []
        for line in way:
            w[line] ^= 1
            out.append(f"{line}={w[line]}")
        print(f"   {why}, after {len(way)} changes: {' '.join(out)}")
    return wrong


if __name__ == "__main__":
    show(target(OLD, True), "the sample program of cores/firmware.py")
    new = target()
    new.log = []
    show(new, "the new program")
    print("the same changes on the Verilog:", on_the_chip(new, new.log, IDLE, {"sck": 16, "mosi": 17, "cs": 18, "miso": 8}))
