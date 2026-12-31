"""python record.py FOLDER SEED FIRST LAST: the wires of a tester, clock by clock, for the gate-level fault simulator (six bytes a clock)."""
import os
import random
import sys

sys.path[:0]=[os.path.join(os.path.dirname(os.path.abspath(__file__)),x) for x in ("..","../relations","../fuzz","../../sw",".")]
from world import Board, CS, SCK, SI
import selfcheck


class Recorder(Board):
    def __init__(self):
        self.out, self.kind, self.mark = bytearray(), None, 0
        super().__init__()

    def clock(self, n=1, rst_n=1):
        c = self.chip
        for _ in range(n):
            o, oe, uo = c.uio_out, c.uio_oe, c.uo_out
            self.out += bytes((self.spi | self.ui, self.uio, rst_n | self.mark << 1, uo, o & oe, oe))
            self.mark = 0
            c.uio_in, c.ui_in, c.rst_n = o & oe | self.uio & ~oe & 255, self.spi | self.ui, rst_n
            c.clock()

    def transfer(self, data):
        # as in world.py, but notes on which clocks the host looks at MISO
        self.spi, out = 0, []
        self.clock(self.half)
        for n, byte in enumerate(data):
            v = 0
            for i in range(7, -1, -1):
                self.spi = SI * (byte >> i & 1)
                self.clock(self.half)
                v = v << 1 | self.chip.uo_out >> 7
                if self.kind and n >= 4:
                    self.mark = {"read": 1, "sign": 2}.get(self.kind, self.kind)     # other checks have kinds 1 to 127 of their own
                self.spi |= SCK
                self.clock(self.half)
                self.spi &= ~SCK
            out.append(v)
        self.clock(self.half)
        self.spi = CS
        self.clock(self.half)
        return out


def record(path, what):
    b, got = Recorder(), []
    t = selfcheck.Tester(b, lambda kind, words: got.append((kind, words)))
    t.turn = int(what.split()[-1])
    getattr(t, what.split()[0])(random.Random(what))
    with open(path, "wb") as f:
        f.write(b.out)
    return got


if __name__ == "__main__":
    folder, first, last = sys.argv[1], int(sys.argv[3]), int(sys.argv[4])
    for kind in ("registers", "inputs"):
        record(os.path.join(folder, kind + ".vec"), f"{kind} {sys.argv[2]} 0")
    for k in range(first, last):
        for kind in ("random", "busy", "listen", "slow") if k < 4 else ("random", "busy", "listen"):
            got = record(os.path.join(folder, f"{kind}{k:03}.vec"), f"{kind} {sys.argv[2]} {k}")
            assert [w for how, w in got if how == "read"][-1] == [0], f"{kind} still running"
