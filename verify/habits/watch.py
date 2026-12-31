"""What does the program always do while our tests run? Learn that, and say afterwards what a new run does for the first time, even if its result is right.

  HABITS=calm.json PYTHONPATH=. python -m pytest -p habits.watch DIRECTORY           learns (and adds to what the file knows)
  python habits/watch.py calm.json other.json                                        what the second one has that the first never had

For every instruction of the byte-engine: whether it is reached, the values that it writes (range, bits that never change), the addresses it uses, whether a
jump is taken, which decision follows which, and how long it can be until it is reached again. The chip runs unchanged; the observer sits in the simulator.
And how close it was: `Library.waits()` says how many clocks the program had to spare at each `waitev`."""

import ctypes
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.join(HERE, ".."),) if p not in sys.path]

from lib import board as lib_board  # noqa: E402
from braavos.byteasm import assemble  # noqa: E402
from arrivals.watch import state  # noqa: E402

FIELDS = "n taken last gap word lo hi ones zeros from to d0 d1".split()


class Place(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in FIELDS[:4]] + [("word", ctypes.c_uint32)] + [(n, ctypes.c_uint16) for n in FIELDS[5:]]


class Alarm(ctypes.Structure):
    _fields_ = [("when", ctypes.c_uint64)] + [(n, ctypes.c_uint32) for n in ("place", "kind", "value", "other")]


KINDS = "reached jump order bits range address late wait".split()


def library():
    source = os.path.join(HERE, "observer.cpp")
    out = os.path.join(tempfile.gettempdir(), f"habits-{os.getuid()}-{int(os.stat(source).st_mtime)}.so")
    if not os.path.exists(out):
        subprocess.run(["g++", "-O3", "-fPIC", "-shared", "-o", f"{out}.{os.getpid()}", source], check=True)
        os.rename(f"{out}.{os.getpid()}", out)
    lib = ctypes.CDLL(out)
    lib.observer.restype = lib.places.restype = lib.pairs.restype = lib.alarm_list.restype = lib.wait_list.restype = ctypes.c_void_p
    lib.quiet.restype = ctypes.c_uint32
    return lib


def find(sim, make, cache={}):
    """Where in the simulator's memory are the state, the program counter, the SRAM and the seven registers? Let the engine stop in known states and compare"""
    key = sim.__dict__["_lib"]._name
    if key not in cache:
        b, pcs, states, regs = make(), None, None, [None] * 8

        def snap(program, at=0):
            b.write(0, assemble(f"jal r0, {at}")[0])
            b.write(at, assemble(program)[0])
            b.write(0x8080, [0x500])
            b.clock(120)
            return b.sim.snapshot().raw
        for k, at in enumerate((0x0B7, 0x11E, 0x043, 0x1A9)):
            want = [0] + [(0x9E37 * (8 * k + i + 1) ^ 0x5A5A) & 0xFFFF for i in range(1, 8)]
            text = "\n".join(f"ldi r{i}, {want[i] & 255}\nlui r{i}, {want[i] >> 8}" for i in range(1, 8))
            for end, code, last in (("halt", 0, 15), ("waitev 0x00", 5, 15)):
                s = snap(f"{text}\n{end}", at)
                here = {o for o in range(len(s) - 1) if s[o] | s[o + 1] << 8 == at + last}
                pcs = here if pcs is None else pcs & here
                here = {o for o in range(len(s)) if s[o] == code}
                states = here if states is None else states & here
                for i in range(1, 8):
                    here = {o for o in range(len(s) - 1) if s[o] | s[o + 1] << 8 == want[i]}
                    regs[i] = here if regs[i] is None else regs[i] & here
        words = [0x9E37 * k & 0xFFFF for k in range(1, 9)]
        b.write(0, words)
        ram = b.sim.snapshot().raw.find(b"".join(w.to_bytes(2, "little") for w in words))
        assert ram >= 0 and pcs and states and all(regs[1:]), (ram, pcs, states, regs)
        first = [o for o in regs[1] if all(o + 2 * i - 2 in regs[i] for i in range(1, 8))]    # they lie side by side
        assert len(states) == len(pcs) == len(first) == 1, (states, pcs, regs)
        cache[key] = min(states), min(pcs), ram, [first[0] + 2 * i - 2 for i in range(8)]
    return cache[key]


class Library:
    """Stands where the simulator's own library was, and looks after each clock"""

    def __init__(self, sim, make):
        self.old, self.new = sim.__dict__["_lib"], library()
        st, pc, ram, regs = find(sim, make)
        base, tick = state(sim), ctypes.cast(self.old.clock_, ctypes.c_void_p)
        self.o = o = ctypes.c_void_p(self.new.observer(ctypes.c_void_p(sim.__dict__["_p"]), tick))
        self.new.where(o, *(ctypes.c_void_p(base + x) for x in (st, pc, ram)))
        for i in range(1, 8):
            self.new.reg(o, i, ctypes.c_void_p(base + regs[i]))
        ins = sim.__dict__["_set"]
        for n, g in sim.__dict__["_get"].items():
            if n not in ins:
                self.new.output(o, ctypes.cast(g, ctypes.c_void_p))
        self.places = (Place * 512).from_address(self.new.places(o))
        self.pairs = ((ctypes.c_uint8 * 1024) * 1024).from_address(self.new.pairs(o))

    def __getattr__(self, n):
        return getattr(self.old, n)

    def clock_(self, _):
        self.new.one(self.o)

    def clocks(self, _, n):
        self.new.many(self.o, n)

    def quiet(self, _, n):
        return self.new.quiet(self.o, n)

    def state_put(self, p, buf):
        self.old.state_put(p, buf)
        self.new.jump(self.o)

    def know(self, known, few=5):
        """From now on note, in their order, all things that are not in `known`. A place that was seen fewer than `few` times has no habits"""
        at, pairs = (Place * 512)(), ((ctypes.c_uint8 * 1024) * 1024)()
        for i, v in known[0].items():
            at[i] = Place(*v)
        for a, bs in known[1].items():
            for b in bs:
                pairs[a][b] = 1
        self.new.know(self.o, at, pairs, few)

    def alarms(self):
        """[(clock, place, kind, value, other)] since the last time, and forget them"""
        n = self.new.alarms(self.o)
        out = [(a.when, a.place, KINDS[a.kind], a.value, a.other) for a in (Alarm * n).from_address(self.new.alarm_list(self.o))] if n else []
        self.new.quietly(self.o)
        return out

    def waits(self):
        """{(place of a waitev, place to which its subroutine returns): (how often, how often not at all, shortest, longest wait in clocks)} since the last time"""
        n = self.new.waits(self.o)
        rows = (ctypes.c_uint32 * (6 * n)).from_address(self.new.wait_list(self.o)) if n else ()
        out = {tuple(rows[i:i + 2]): tuple(rows[i + 2:i + 6]) for i in range(0, 6 * n, 6)}
        self.new.waits_over(self.o)
        return out

    def clear(self):
        """Forget what was seen, for a list that is only about what comes now"""
        ctypes.memset(ctypes.addressof(self.places), 0, ctypes.sizeof(self.places))
        ctypes.memset(ctypes.addressof(self.pairs), 0, ctypes.sizeof(self.pairs))
        self.new.jump(self.o)

    def habits(self):
        """{place: [...]}, {decision: [decisions]}"""
        at = {i: [getattr(p, n) for n in FIELDS[:11]] for i, p in enumerate(self.places) if p.n}
        sites = [2 * i + t for i, p in enumerate(self.places) if p.n and p.word >> 12 == 8 for t in (0, 1)]
        return at, {a: [b for b in sites if self.pairs[a][b]] for a in sites if any(self.pairs[a])}


def merge(known, new):
    """Add the habits of one run to those that are known"""
    at, pairs = known
    for i, (n, taken, last, gap, word, lo, hi, ones, zeros, a, b) in new[0].items():
        if i not in at:
            at[i] = [n, taken, last, gap, word, lo, hi, ones, zeros, a, b]
            continue
        k = at[i]
        wrote = k[7] | k[8]
        k[0] += n
        k[1] += taken
        k[3] = max(k[3], gap)
        if ones | zeros:
            k[5], k[6] = (min(k[5], lo), max(k[6], hi)) if wrote else (lo, hi)
        k[7] |= ones
        k[8] |= zeros
        k[9], k[10] = min(k[9], a), max(k[10], b)
    for a, bs in new[1].items():
        pairs[a] = sorted({*pairs.get(a, ()), *bs})


def news(known, new):
    """[(how surprising, place, what)]: what the new run did and the known ones never. Surprising is what was the same many times (as DIDUCE counts it)"""
    out = []
    (at, pairs), (at2, pairs2) = known, new
    for i, (n, taken, _, gap, word, lo, hi, ones, zeros, a, b) in at2.items():
        if i not in at:
            out.append((1e9, i, "is reached for the first time"))
            continue
        N, T, _, G, W, L, H, O, Z, A, B = at[i]
        op = word >> 12
        if op == 8 and word >> 8 & 15:
            if taken and not T:
                out.append((N, i, "jumps for the first time"))
            if n - taken and N == T:
                out.append((N, i, "does not jump for the first time"))
        if op == 11:
            if lo < L and O | Z:
                out.append((N * (L + 1), i, f"had to wait only {lo} clocks, was never less than {L}"))
        elif ones | zeros:
            fresh = (ones & ~O | zeros & ~Z) & 0xFFFF
            if fresh:
                still = 16 - bin(O & Z).count("1")
                out.append((N * still, i, f"writes {lo:x}..{hi:x}, was {L:x}..{H:x}; bits {fresh:04x} were always the same"))
            elif lo < L or hi > H:
                out.append((N, i, f"writes {lo:x}..{hi:x}, was {L:x}..{H:x}"))
        if op in (4, 5) and (a < A or b > B):
            out.append((N * 16, i, f"uses {a:x}..{b:x}, was {A:x}..{B:x}"))
        if gap > 1.1 * G and N > 20:
            out.append((N * (gap / max(G, 1) - 1), i, f"{gap} clocks until it was reached again, was {G}"))
    for x, ys in pairs2.items():
        for y in ys:
            if y not in pairs.get(x, ()) and x in pairs and y >> 1 in at:
                out.append((at[x >> 1][0], y >> 1, f"{'jumps' if y & 1 else 'goes on'} right after {x >> 1:x} {'jumped' if x & 1 else 'went on'}"))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def load(name):
    d = json.load(open(name)) if os.path.exists(name) else {}
    return {b: ({int(k): v for k, v in at.items()}, {int(k): v for k, v in p.items()}) for b, (at, p) in d.items()}


# ------------------------------------------------------------------------------------------------------------------------------------ the plugin
Board, init = lib_board.Board, lib_board.Board.__init__
boards, blind = [], {}


def init_(self, files, top, defines=(), **k):
    init(self, files, top, defines, **k)
    if blind.get("busy"):
        return
    blind["busy"] = True
    try:
        lib = Library(self.sim, lambda: Board(files, top, defines))
        self.sim.__dict__["_lib"] = lib
        boards.append((type(self).__module__ + "." + type(self).__name__, lib))
    except (AssertionError, RuntimeError, KeyError, AttributeError) as e:
        blind[f"{type(self).__name__}: {str(e)[:200]}"] = 1
    blind["busy"] = False


def start():
    lib_board.Board.__init__ = init_


def collect(known=None):
    known = {} if known is None else known
    for name, lib in boards:
        merge(known.setdefault(name, ({}, {})), lib.habits())
    return known


def pytest_configure(config):
    start()


def pytest_terminal_summary(terminalreporter):
    for b in blind:
        if b != "busy":
            terminalreporter.write_line(f"no look into {b}")
    if "HABITS" in os.environ:
        json.dump(collect(load(os.environ["HABITS"])), open(os.environ["HABITS"], "w"))


if __name__ == "__main__":
    from lib.needs import needs
    for f in sys.argv[1:3]:
        needs(f, f"{f}: HABITS={f} and -p habits.watch make it, see the top of this file")
    old, new, everything = *map(load, sys.argv[1:3]), "all" in sys.argv
    n = 0
    for b in new:
        lines = {}                                              # what one place after another does alike is one line
        for score, i, what in sorted(news(old.get(b, ({}, {})), new[b]), key=lambda x: x[1]):
            if everything or "writes" not in what and "uses" not in what:       # (data are always new)
                lines.setdefault((what, round(score) if "clocks" in what else 0), []).append((score, i))
        for (what, _), at in sorted(lines.items(), key=lambda x: -x[1][0][0]):
            print(f"{b} {at[0][1]:03x}{f'-{at[-1][1]:03x}' if len(at) > 1 else '':4} {at[0][0]:10.0f}  {what}")
        n += len(lines)
    print(n, "new habits")
