"""At which places of the program did something happen outside while our tests ran, and at which places never?

  PYTHONPATH=. python -m pytest -p arrivals.watch DIRECTORY       the list is at the end; ARRIVALS=file writes everything there (JSON)

A program that looks at two things can be right each time that they come one by one and wrong when one comes just while it is busy with the other. This
plugin notes, in every bench and without costing the chip a clock, where the byte-engine's program counter stood when a wire began to move (after QUIET
clocks of rest)
or when the host had written or read a word, and which of the program's variables were 0 at that moment."""

import ctypes
import json
import math
import os
import struct
from collections import Counter, defaultdict

from lib import board as lib_board
from braavos.byteasm import assemble
from lib.sim import Sim

VARS = 32                                                       # as far as [r0+n] reaches: there our programs keep their variables
QUIET = int(os.environ.get("QUIET", 300))                      # clocks, 5 us
SPI = 0xE0                                                      # the host's pins on ui_in are not the world outside
offsets = {}                                                    # (library of the simulator) -> where its state has the program counter


def state(sim):
    """Address of the model's state: the pointer in the model object behind which its snapshot lies"""
    snap, p = sim.snapshot().raw, sim.__dict__["_p"]
    with open("/proc/self/mem", "rb", 0) as mem:
        def at(a, n):
            try:
                mem.seek(a)
                return mem.read(n)
            except (OSError, ValueError, OverflowError):
                return b""
        for k in range(0, 2048, 8):
            q = struct.unpack("<Q", at(p + k, 8) or bytes(8))[0]
            if 4096 < q < 1 << 47 and at(q, len(snap)) == snap:
                return q
    raise RuntimeError("the state was not found")


def offset(sim, make):
    """Where in the state are the program counter and the SRAM? Halt the engine at some places and look which number follows"""
    key = sim.__dict__["_lib"]._name
    if key not in offsets:
        b, fits = make(), None
        for a in (0x0B7, 0x11E, 0x043, 0x1A9, 0x0F0):
            b.write(0, assemble(f"jal r0, {a}")[0])
            b.write(a, assemble("halt")[0])
            b.write(0x8080, [0x500])                            # from the start
            b.clock(60)
            s = b.sim.snapshot().raw
            now = {o for o in range(0, len(s) - 1, 2) if s[o] | s[o + 1] << 8 == a + 1}
            fits = now if fits is None else fits & now
        words = [0x9E37 * k & 0xFFFF for k in range(1, 9)]
        b.write(0, words)
        ram = b.sim.snapshot().raw.find(struct.pack("<8H", *words))
        assert fits and ram >= 0, "no such number in the state"
        offsets[key] = min(fits), ram
    return offsets[key]


class Eye:
    """Reads the program counter and the SRAM of a running simulation"""
    def __init__(self, sim, make):
        base, (pc, ram) = state(sim), offset(sim, make)
        self.where, self.ram = ctypes.c_uint16.from_address(base + pc), (ctypes.c_uint16 * 512).from_address(base + ram)

    @property
    def pc(self):
        return self.where.value


# ------------------------------------------------------------------------------------------------------------------------------------ the plugin
Board, setter, init, transfer = lib_board.Board, Sim.__setattr__, lib_board.Board.__init__, lib_board.Board.transfer
seen = defaultdict(Counter)                                     # (bench, wires that move after a rest and how) -> places
been = defaultdict(Counter)                                     # bench -> places at which we looked
boards, blind = {}, Counter()
values = defaultdict(lambda: [Counter() for _ in range(VARS)])  # the same -> for each of the first words of the SRAM, how often it was 0 and how often not


class Watcher:
    def __init__(self, board, files, top, defines):
        self.b, self.name, self.last, self.n = board, type(board).__module__ + "." + type(board).__name__, {}, 0
        self.eye = Eye(board.sim, lambda: Board(files, top, defines))
        self.now = {"ui_in": None, "uio_in": None}

    def note(self, what):
        key = self.name, what
        seen[key][self.eye.pc] += 1
        for c, x in zip(values[key], self.eye.ram):
            c[x != 0] += 1

    def change(self, port, v):
        pc, old, n = self.eye.pc, self.now[port], self.b.n
        been[self.name][pc] += 1
        self.now[port] = v
        if old is None or v == old:
            return
        moved = (v ^ old) & (0xFF & ~SPI if port == "ui_in" else ~self.b.sim.uio_oe & 0xFF)
        if not moved:
            return
        wires = [i for i in range(8) if moved >> i & 1]
        if n < self.n or all(n - self.last.get((port, i), -1e9) > QUIET for i in wires):
            self.note(" ".join(f"{port[:-3]}{i}{'+' if v >> i & 1 else '-'}" for i in wires))
        self.n = n                                              # (a bench that goes back to a snapshot begins anew)
        for i in wires:
            self.last[port, i] = n


def set_(self, n, v):
    if n in ("ui_in", "uio_in"):
        w = boards.get(id(self))
        if w:
            w.change(n, v)
    setter(self, n, v)


def init_(self, files, top, defines=(), **k):
    init(self, files, top, defines, **k)
    if boards.get("busy"):
        return
    boards["busy"] = True
    try:
        boards[id(self.sim)] = Watcher(self, files, top, defines)
    except (AssertionError, RuntimeError, KeyError, AttributeError) as e:
        blind[f"{type(self).__name__}: {e}"] += 1
    boards["busy"] = False


def transfer_(self, data):
    out, w = transfer(self, data), boards.get(id(self.sim))
    if w and data[0] in (2, 3) and w.eye.pc:                    # (the host is somebody outside too)
        w.note(f"host {'writes' if data[0] == 2 else 'reads'} {data[1] << 8 | data[2]:04X}")
    return out


def start():
    Sim.__setattr__, Board.__init__, Board.transfer = set_, init_, transfer_


def never(name):
    """[(event, times, places, places by chance, words of the SRAM that were never 0 then, words that never were anything else)]. A word is only listed if it
    was so at some other event. By chance: if it had come at any time"""
    total, out = sum(been[name].values()), []
    events = {what: values[n, what] for n, what in values if n == name}
    for what, vs in events.items():
        at = seen[name, what]
        times = sum(at.values())
        chance = sum(1 - math.exp(-times * c / total) for c in been[name].values())
        lists = [[i for i in range(VARS) if not vs[i][v] and any(o[i][v] for o in events.values())] for v in (False, True)]
        out.append((what, times, len(at), chance, *lists))
    return sorted(out)


def report(write):
    for name in been:
        write(f"{name}: {len(been[name])} places")
        for what, times, hit, chance, zero, other in never(name):
            write(f"  {what:12} {times:6} times at {hit:3} places (by chance {chance:.0f}), never with these words 0: {zero}, never with these words not 0: {other}")
    for b, n in blind.items():
        write(f"no program counter in {b} ({n} times)")


def pytest_configure(config):
    start()


def pytest_terminal_summary(terminalreporter):
    terminalreporter.section("what the program was busy with when something happened outside")
    report(terminalreporter.write_line)
    if "ARRIVALS" in os.environ:
        json.dump({name: never(name) for name in been}, open(os.environ["ARRIVALS"], "w"))
