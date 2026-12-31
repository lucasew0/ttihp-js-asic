"""Any tests of ours, with everything on the chip's pins kept for programs.py:

  TAPES=folder PYTHONPATH=. python -m pytest -p hurt.tape crowd touch

One file for every chip that a test makes: six bytes a clock, as ../silicon/record.py writes them, and which parts of the chip the program
in it needs, as its registers and its byte program say."""

import atexit
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from lib import sim as lib_sim  # noqa: E402

CS, SCK, SI = 1 << 6, 1 << 7, 1 << 5
FOLDER, LONGEST = os.environ.get("TAPES", "tapes"), int(os.environ.get("LONGEST", 200_000))
Sim, tapes = lib_sim.Sim, []
init, clock_, clocks_, quiet_ = Sim.__init__, Sim.clock, Sim.clocks, Sim.quiet


class Tape:
    def __init__(self):
        self.out, self.old, self.bits, self.writes = bytearray(), CS, None, []
        self.test = os.environ.get("PYTEST_CURRENT_TEST", "").split(" ")[0]

    def row(self, s):
        ui, mark = s.ui_in, 0
        if ui & CS:
            self.close()
        else:
            if self.bits is None:
                self.bits = []
            if ui & SCK and not self.old & SCK:
                mark = len(self.bits) >= 32 and self.bits[:8] == [0, 0, 0, 0, 0, 0, 1, 1]
                self.bits.append(ui >> 5 & 1)
        self.old = ui
        self.out += bytes((ui, s.uio_in, s.rst_n | mark << 1, s.uo_out, s.uio_out & s.uio_oe, s.uio_oe))
        if len(self.out) > 6 * LONGEST:                         # too long, not kept
            tapes.remove(self)
            del s.__dict__["tape"], self.out

    def close(self):
        if self.bits and self.bits[:8] == [0, 0, 0, 0, 0, 0, 1, 0]:
            words = [int("".join(map(str, self.bits[i:i + 16])), 2) for i in range(8, len(self.bits) - 15, 16)]
            self.writes += [(words[0] + k, w) for k, w in enumerate(words[1:])]
        self.bits = None

    def needs(self):
        """The parts that these writes, and the byte program among them, have to do with"""
        out, memory, runs = set(), {}, False

        def port(a, w):                                         # w: None if the byte-engine makes it
            if a < 0x80:
                out.add(f"E{a >> 5}")
                if a & 31 in (8, 9) and w is not None:
                    out.update(f"P{x & 31}" for x in (w, w >> 8) if x & 31 < 21 and x & 31 not in (14, 15))
            elif 0x82 <= a < 0x90:
                if w is None or w & 16:
                    out.add(f"P{a - 0x82}")
            elif 0x90 <= a < 0xB0:
                out.add("C0" if a < 0xA0 else "C1")
            elif 0xB0 <= a:
                out.add("M")
        for a, w in self.writes:
            if a < 0x200:
                memory[a] = w
            elif 0x4000 <= a < 0x4080:
                out.add(f"E{a >> 5 & 3}")
            elif a >= 0x8000:
                if a == 0x8080 and w & 0x100:
                    runs = True
                port(a & 255, w)
        if runs:
            out.add("B")
            for w in memory.values():
                if w >> 12 in (6, 7):
                    port(w & 255, None)
        return sorted(out)


def start(self, files, top, defines=()):
    init(self, files, top, defines)
    if top.startswith("tt_um"):
        self.__dict__["tape"] = t = Tape()
        tapes.append(t)


def clock(self):
    if "tape" in self.__dict__:
        self.tape.row(self)
    clock_(self)


def clocks(self, n):
    if "tape" not in self.__dict__:
        return clocks_(self, n)
    for _ in range(n):
        clock(self)


def quiet(self, n):
    if "tape" not in self.__dict__:
        return quiet_(self, n)
    see = lambda: (self.uo_out, self.uio_out, self.uio_oe)
    before = see()
    for k in range(n):
        clock(self)
        if see() != before:
            return k + 1
    return n


Sim.__init__, Sim.clock, Sim.clocks, Sim.quiet = start, clock, clocks, quiet


@atexit.register
def keep():
    os.makedirs(FOLDER, exist_ok=True)
    for k, t in enumerate(tapes):
        t.close()
        if len(t.out) > 6000 and t.writes:
            name = os.path.join(FOLDER, "".join(c if c.isalnum() else "-" for c in t.test.replace("test_", ""))[:70] + f"-{k}")
            with open(name + ".vec", "wb") as f:
                f.write(t.out)
            with open(name + ".json", "w") as f:
                json.dump({"test": t.test, "needs": t.needs(), "clocks": len(t.out) // 6}, f)
