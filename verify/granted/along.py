"""Do the assumptions of our proofs hold when the programs really run?

  GRANTED=crowd PYTHONPATH=. python -m pytest -p granted.along crowd again          any tests of a program for which harmless/ (or signed/, lock/, span/) has rules

A proof in harmless/ walks every path of a program in a world that is described by rules: what a port can hand over, what the memory is known to hold, what is
true at the head of each loop, and, without saying so, that nobody else writes the program's memory and that an instruction takes as long as
harmless/walk.py thinks (4 or 6 clocks until this file; it is 5, 6 or 8). The same rules are looked at here on
every instruction that the simulated chip executes, in the benches as they are. The chip and the bench notice nothing of it.

Not seen: benches that build the simulated chip without lib/board.py (two chips in one model: cable/, never/).

A rule that is broken in a run says that the proof was not about this run. That can be meant (a test that turns over bits), or a mistake in the proof."""

import ctypes
import hashlib
import importlib
import os
import pickle
import sys
import tempfile
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.join(HERE, ".."), os.path.join(HERE, "..", "harmless")) if p not in sys.path]

import z3  # noqa: E402
from arrivals.watch import state  # noqa: E402
from habits.watch import find  # noqa: E402
from lib import board as lib_board  # noqa: E402
from lib import cost  # noqa: E402
from model.byte_engine import ByteEngine  # noqa: E402

EXECUTE, SLEEP = 2, 5
shares = Counter()                      # program -> clocks that the host has taken from it
found, unknown = {}, Counter()          # program -> {rule: [times looked at, times broken, first example]}


def programs(name):
    """[(name, Walk)] that a bench of this kind may load"""
    if name in ("signed", "lock"):
        sys.path[:0] = [os.path.join(HERE, "..", name)]
        spec = importlib.util.spec_from_file_location(f"{name}_unbroken", os.path.join(HERE, "..", name, "unbroken.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return [(name, m.walk())]
    if name == "span":
        sys.path[:0] = [os.path.join(HERE, "..", name)]
        return [(name, importlib.import_module("harmless_span").walk())]
    m = importlib.import_module(name + "_rules")
    if name in ("phone", "song"):
        kinds = range(8, 15) if name == "phone" else range(7)
        return [(f"{name} {i}", m.walk(*job)) for i, job in enumerate(m.programs(m.image, kinds, (60, 1000)).values())]
    if name == "tag":
        return [(f"tag {n} {again}", m.walk(n, again)) for n in range(1, 7) for again in (False, True)]
    return [(name, m.walk())]


def true(term, cache={}):
    """A rule with numbers put in. What is left free (which device the proof speaks of) may be chosen"""
    t = z3.simplify(term)
    if z3.is_true(t) or z3.is_false(t):
        return z3.is_true(t)
    k = t.sexpr()
    if k not in cache:
        s = z3.Solver()
        s.add(t)
        cache[k] = s.check() == z3.sat
    return cache[k]


def bv(v):
    return z3.BitVecVal(v, 16)


class Program:
    def __init__(self, name, walk):
        self.name, self.walk, self.rules = name, walk, walk.rules
        self.code = {a: w for a, w in enumerate(walk.code) if a not in walk.rules.data and a not in walk.rules.track}
        self.seen, self.cache = found.setdefault(name, {}), {}
        self.edges, self.slow = None, {}

    def times(self):
        """(head, head) -> the most clocks that the proof found"""
        if self.edges is None:
            key = hashlib.sha256(repr((self.walk.code, sorted(self.walk.labels.items()))).encode())
            key.update(open(os.path.join(HERE, "..", "lib", "cost.py"), "rb").read())
            for f in sorted(os.listdir(os.path.join(HERE, "..", "harmless"))):
                if f.endswith(".py"):
                    key.update(open(os.path.join(HERE, "..", "harmless", f), "rb").read())
            path = os.path.join(tempfile.gettempdir(), f"granted-{os.getuid()}-{key.hexdigest()[:20]}")
            if not os.path.exists(path):
                pickle.dump(dict(self.walk.all()), open(f"{path}.{os.getpid()}", "wb"))
                os.replace(f"{path}.{os.getpid()}", path)
            self.edges = pickle.load(open(path, "rb"))
        return self.edges

    def look(self, rule, good, example):
        n = self.seen.setdefault(rule, [0, 0, None])
        n[0] += 1
        if not good:
            n[1] += 1
            n[2] = n[2] or f"{example()}, {os.environ.get('PYTEST_CURRENT_TEST', '').split(' ')[0]}"

    def rule(self, kind, f, key, *args):
        """f(*args) with the answer kept: the same numbers come again and again"""
        k = kind, key
        if k not in self.cache:
            self.cache[k] = true(f(*args))
        return self.cache[k]


class Seen:
    """What the rules may speak about, now with numbers"""

    def __init__(self, r, mem):
        self.r, self.mem = r, mem

    def reg(self, i):
        return bv(self.r[i])

    def at(self, a):
        return bv(self.mem[a])


class Library:
    """Stands where the simulator's own library was, and looks after each clock"""

    def __init__(self, sim, make, offered):
        self.old, self.offered = sim.__dict__["_lib"], offered
        st, pc, ram, regs = find(sim, make)
        base = state(sim)
        self.state, self.pc = ctypes.c_uint8.from_address(base + st), ctypes.c_uint16.from_address(base + pc)
        self.ram = (ctypes.c_uint16 * 512).from_address(base + ram)
        self.regs = [None] + [ctypes.c_uint16.from_address(base + regs[i]) for i in range(1, 8)]
        self.model, self.outs = sim.__dict__["_p"], [g for n, g in sim.__dict__["_get"].items() if n not in sim.__dict__["_set"]]
        self.forget()

    def forget(self):
        self.p, self.told, self.pending, self.head, self.clocks_, self.slept, self.loaded, self.track = None, False, None, None, 0, 0, [], {}
        self.last, self.taken = None, 0

    def __getattr__(self, n):
        return getattr(self.old, n)

    def clock_(self, _):
        self.old.clock_(self.model)
        s = self.state.value
        self.clocks_ += 1
        if s == EXECUTE:
            self.execute()
        elif s == SLEEP:
            self.slept += 1

    def clocks(self, _, n):
        for _ in range(n):
            self.clock_(None)

    def quiet(self, _, n):
        before = [g(self.model) for g in self.outs]
        for k in range(1, n + 1):
            self.clock_(None)
            if [g(self.model) for g in self.outs] != before:
                return k
        return n

    def state_put(self, p, buf):
        self.old.state_put(p, buf)
        p, told = self.p, self.told
        self.forget()                                       # the bench went back in time: go on at the next head
        self.p, self.told = p, told

    def attach(self):
        self.forget()
        ram = list(self.ram)
        for p in self.offered:
            if all(ram[a] == w for a, w in p.code.items()):
                self.p = p
                return
        near = min(self.offered, key=lambda p: sum(ram[a] != w for a, w in p.code.items()))
        other = [a for a, w in near.code.items() if ram[a] != w]
        unknown[f"{os.environ.get('PYTEST_CURRENT_TEST', '').split(' ')[0]}, nearest {near.name}: {len(other)} words differ, first {near.walk.place(other[0])}"] += 1

    def execute(self):
        at = (self.pc.value - 1) & 511
        if at == 0:
            self.attach()
        p = self.p
        if p is None:
            return
        r = [0] + [x.value for x in self.regs[1:]]
        place = lambda: p.walk.place(at)
        if self.pending:                                    # what the last instruction has read is there now
            kind, address, dest = self.pending
            self.pending = None
            if dest:
                self.arrived(p, kind, address, r[dest], place)
        ir = self.ram[at]
        if self.last is not None:                           # what an instruction needs too much, the host has taken from it
            self.taken += max(0, self.clocks_ - self.slept - self.last)
        if p.code.get(at) != ir:
            p.look("nobody else changes the program", False, lambda: f"word {at:x} is {ir:04x}, {place()}")
            self.forget()
            return
        p.look("nobody else changes the program", True, None)
        if at in p.walk.heads or at == 0:
            self.at_head(p, p.walk.heads.get(at), r, place)
        self.last = self.clocks_ - self.slept + cost.clocks(ir)
        op = ir >> 12
        if 4 <= op <= 7:
            m = ByteEngine(r=list(r), pc=at + 1, ir=ir)
            m.execute()
            if m.we:
                self.wrote(p, op, m.addr, m.data, place)
            else:
                self.pending = op, m.addr, m.dest

    def at_head(self, p, name, r, place):
        rules = p.rules
        mem = {a: self.ram[a] for a in rules.track}
        if self.track:
            for a, v in mem.items():
                p.look("nobody else writes the words that the rules speak of", v == self.track[a], lambda: f"word {a:x} is {v:04x}, was {self.track[a]:04x}, {place()}")
        if name:
            key = tuple(r), tuple(mem.values())
            p.look(f"at {name}", p.rule(name, rules.heads[name], key, Seen(r, mem)), lambda: f"registers {[hex(x) for x in r]}, words { {hex(a): hex(v) for a, v in mem.items()} }")
        if self.head:
            most = p.times().get((self.head[0], name))
            p.look("the way from head to head is one of the proof", most is not None, lambda: f"{self.head[0]} to {name}")
            if most is not None:
                took = self.clocks_ - self.slept - self.taken
                p.look("the host takes one clock in 64 at most", self.taken <= took // 63 + 1, lambda: f"{self.taken} of {took}, {self.head[0]} to {name}")
                shares[p.name] += self.taken
                p.look("no slower than the proof says", took <= most[0], lambda: f"{self.head[0]} to {name}: {took} clocks, not {most[0]}")
                w = p.slow.setdefault((self.head[0], name), [0, most[0]])
                w[0] = max(w[0], took)
        self.head, self.clocks_, self.slept, self.loaded, self.track, self.last, self.taken = (name,), 0, 0, [], mem, None, 0

    def arrived(self, p, op, address, value, place):
        rules = p.rules
        show = lambda: f"{address:04x} gives {value:04x}, {place()}"
        if address < 0x4000:
            if address & 511 in self.track:
                p.look("nobody else writes the words that the rules speak of", self.track[address & 511] == value, show)
            if rules.loads and self.head:
                key = address, value, tuple(self.loaded), self.head
                p.look("what the memory is known to hold", p.rule("loads", rules.loads, key, bv(address), bv(value), [(bv(a), bv(v)) for a, v in self.loaded], self.head[0]), show)
            self.loaded.append((address, value))
        elif op == 6 or not rules.far:
            f = rules.reads.get(address & 0x7FFF, 0)
            p.look("what a port can hand over", f != 0 and (f is None or p.rule(address, f, value, bv(value))), show)
        else:
            p.look("what may be read through a pointer", p.rule("reads", rules.far[1], address, bv(address)), show)

    def wrote(self, p, op, address, value, place):
        rules = p.rules
        show = lambda: f"{value:04x} to {address:04x}, {place()}"
        if op == 7 or address >= 0x8000 and not rules.far:
            f = rules.ports.get(address & 0x7FFF, 0)
            p.look("what is written to a port", f != 0 and (f is None or p.rule(-address, f, value, bv(value))), show)
        elif rules.far and address >= 0x8000:
            p.look("what is written through a pointer", p.rule("writes", rules.far[0], (address, value), bv(address), bv(value)), show)
        else:
            key = address, value, tuple(self.loaded)
            p.look("where the program writes", p.rule("stores", rules.stores, key, bv(address), bv(value), [(bv(a), bv(v)) for a, v in self.loaded]), show)
            if address < 0x4000 and address & 511 in self.track:
                self.track[address & 511] = value


# ------------------------------------------------------------------------------------------------------------------------------------ the plugin
Board, init = lib_board.Board, lib_board.Board.__init__
offered, busy = [], []


def init_(self, files, top, defines=(), **k):
    init(self, files, top, defines, **k)
    if busy:
        return
    busy.append(1)
    try:
        if not offered:
            offered.extend(Program(*x) for n in os.environ["GRANTED"].split(",") for x in programs(n))
        self.sim.__dict__["_lib"] = Library(self.sim, lambda: Board(files, top, defines), offered)
    except (AssertionError, RuntimeError, KeyError, AttributeError) as e:
        unknown[f"no look into {type(self).__name__}: {str(e)[:200]}"] += 1
    busy.pop()


def report(out):
    for name, rules in found.items():
        for rule, (n, bad, example) in rules.items():
            out(f"{name}: {rule}: {n} times" + (f", BROKEN {bad}: {example}" if bad else ""))
        late = {k: v for p in offered if p.name == name for k, v in p.slow.items() if v[0] > v[1]}
        for (a, b), (took, most) in sorted(late.items(), key=lambda x: x[1][1] - x[1][0])[:5]:
            out(f"{name}: {a} to {b} took up to {took} clocks, the proof says {most}")
    for name, n in shares.items():
        out(f"{name}: the host took {n} clocks from it")
    for t, n in unknown.items():
        out(f"program without rules, {n} starts: {t}")


def pytest_configure(config):
    lib_board.Board.__init__ = init_


def pytest_terminal_summary(terminalreporter):
    report(terminalreporter.write_line)
