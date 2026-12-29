"""Every path through a program of the byte-engine, for every value that can come in from outside.

The words of the program are run by the golden model of the byte-engine (`model/byte_engine.py`, which `prove/` shows to be equal to the
Verilog), with symbols where numbers come from outside: every read of a port gives any value at all, whatever the wires, the engines or the host
do. A program that never ends is cut at the heads of its loops. At each of these a statement must hold; the walk begins at one head with *any* state
for which its statement is true, follows every path to the next head, and Z3 has to show that the statement there holds again. That covers any
number of rounds, so messages of any length and content at any time.

On the way every store, every port and every jump is looked at: `Rules` says where the program may write."""

import os
import sys
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

import z3  # noqa: E402
from lib.sym import Explorer, Sym  # noqa: E402
from model.byte_engine import BUS, SLEEP, ByteEngine  # noqa: E402

CLOCKS = {4: 6, 6: 6}                   # clocks of LD and IN with a free bus; every other instruction takes 4
LONGEST = 200                           # instructions from one head to the next, more is a loop without a head


class Broken(Exception):
    """The program does something that it must not. `model` is an example"""

    def __init__(self, what, model=None, where=None):
        super().__init__(f"{what} at {where}")
        self.what, self.model, self.where = what, model, where


@dataclass
class Rules:
    heads: dict                         # name of a loop's head -> what holds there: f(state) -> z3 truth
    stores: object                      # f(address, value, loads) -> z3 truth. `loads`: [(address, value)] read from the memory on this way
    ports: dict                         # port that is written -> None or f(value) -> z3 truth
    reads: dict                         # port that may be read (a read can take a word out of a queue) -> None or f(value) -> z3 truth: what can be there
    track: tuple = ()                   # places in the memory whose contents the statements speak about; others are any number
    data: range = range(0)              # the part of the memory that is no program
    loads: object = None                # f(address, value, loads, head) -> z3 truth: what the memory is known to hold, because every store keeps it so
    sleeps: bool = False                # may it wait for an event? Then the time does not count the waiting
    far: object = None                  # (writes, reads): which ports, and for reads which words of the engines' programs, may be reached through a pointer,
                                        # f(address, value) and f(address) -> z3 truth
    first: dict = field(default_factory=dict)       # contents of `track` at the start, 0 if not named


class State:
    """What the statements may speak about"""

    def __init__(self, r, mem, start=None):
        self.r, self.mem, self.start = r, mem, start

    def reg(self, i):
        return wide(self.r[i])

    def at(self, address):
        return wide(self.mem[address])


def wide(v, w=16):
    t = Sym.of(v)
    return t._ext(w) if t.w < w else z3.Extract(w - 1, 0, t._pos())


class Walk:
    def __init__(self, code, labels, rules):
        self.code, self.labels, self.rules = code, labels, rules
        self.heads = {labels[n]: n for n in rules.heads}
        self.names = {}
        for n, a in sorted(labels.items(), key=lambda x: x[1]):
            self.names[a] = n
        self.instructions, a = set(), 0         # where an instruction may begin: whatever the walk reaches is noted here
        self.after = {a + 1 for a, w in enumerate(code) if w >> 12 == 9}       # places that a call returns to
        self.edges = {}                         # (head, head) -> (most clocks, paths)
        self.count = 0

    def place(self, pc):
        a = max((x for x in self.names if x <= pc), default=0)
        return f"{self.names.get(a, 'start')}+{pc - a}"

    def fresh(self, name):
        self.count += 1
        return Sym(z3.BitVec(f"{name}!{self.count}", 16))

    def must(self, truth, what, pc):
        s = self.explorer.solver
        s.push()
        s.add(z3.Not(truth))
        found = s.check()
        model = s.model() if found == z3.sat else None
        s.pop()
        if found != z3.unsat:
            raise Broken(what if found == z3.sat else what + " (the solver gave up)", model, self.place(pc))

    def begin(self, head):
        self.count = 0
        m = ByteEngine(r=[0] + [self.fresh(f"r{i}") for i in range(1, 8)])
        m.z, m.c, m.n = (Sym(z3.BitVec(f"flag{i}", 1)) for i in range(3))
        mem = {a: self.fresh(f"m{a}") for a in self.rules.track}
        if head is None:
            m = ByteEngine()
            mem = {a: self.rules.first.get(a, 0) for a in self.rules.track}
        return m, mem

    def path(self, head):
        """From a head to the next one, on the way that the explorer chooses"""
        rules, (m, mem) = self.rules, self.begin(head)
        m.pc = 0 if head is None else self.labels[head]
        clocks, start = 0, State(list(m.r), dict(mem))
        self.loaded, self.head = [], head
        for n in range(LONGEST):
            pc = m.pc
            if n and pc in self.heads:
                if self.explorer.solver.check() == z3.unsat:
                    return None, 0              # what is known of the memory says that this way does not exist
                name = self.heads[pc]
                self.must(rules.heads[name](State(m.r, mem, start)), f"what should hold at {name} does not", pc)
                return name, clocks
            if pc >= len(self.code) or pc in rules.data:
                raise Broken("runs out of the program", None, self.place(pc))
            ir = self.code[pc]
            self.instructions.add(pc)
            m.pc, m.ir = pc + 1, ir
            m.execute()
            clocks += CLOCKS.get(ir >> 12, 4)
            if m.stopped:
                raise Broken("stops", None, self.place(pc))
            if m.phase == BUS:
                self.bus(m, mem, pc)
            elif m.phase == SLEEP:
                if not rules.sleeps:
                    raise Broken("sleeps", None, self.place(pc))
                m.phase = 0
            if isinstance(m.pc, Sym):
                m.pc = self.jump(m, ir, pc)
        raise Broken("a loop without a head", None, self.place(pc))

    def jump(self, m, ir, pc):
        places = [pc + 1, (pc + 1 + (ir & 255) - ((ir & 128) << 1)) & 511] if ir >> 12 == 8 else sorted(self.after)
        for a in places[:-1]:
            if m.pc == a:
                return a
        self.must(z3.Or(*(wide(m.pc) == a for a in places[-1:])), "jumps to a place that nobody named", pc)
        return places[-1]

    def bus(self, m, mem, pc):
        rules, port = self.rules, m.ir >> 12 in (6, 7)
        m.phase = m.req = 0
        address = m.addr
        if isinstance(address, Sym):
            simple = z3.simplify(address.t)
            address = simple.as_long() if z3.is_bv_value(simple) else address
        if rules.far and not port and address >= (0x8000 if m.we else 0x4000):       # (the walk splits here if both can be)
            writes, reads = rules.far
            if m.we:
                self.must(writes(wide(address), wide(m.data)), "writes to a port that is not its own", pc)
                return
            self.must(reads(wide(address)), "reads a port that is not its own", pc)
            v = self.fresh("farport")
            m.set_reg(m.dest, v)
            m.flags(v)
            return
        if port or isinstance(address, int) and address >= 0x8000:
            number = address & 0x7FFF
            if m.we:
                if number not in rules.ports:
                    raise Broken(f"writes port {number:#x}", None, self.place(pc))
                if rules.ports[number]:
                    self.must(rules.ports[number](wide(m.data)), f"writes a wrong value to port {number:#x}", pc)
                return
            if number not in rules.reads:
                raise Broken(f"reads port {number:#x}", None, self.place(pc))
            v = self.fresh(f"port{number:x}")
            if rules.reads[number]:
                self.explorer.solver.add(rules.reads[number](v.t))
        elif m.we:
            self.must(rules.stores(wide(address), wide(m.data), self.loaded), "writes to a place that is not its own", pc)
            for a in mem:
                if isinstance(address, int):
                    mem[a] = m.data if a == address else mem[a]
                else:
                    mem[a] = Sym(z3.If(wide(address) == a, wide(m.data), wide(mem[a])))
            return
        else:
            self.must(z3.ULT(wide(address), 0x4000), "reads outside the memory", pc)         # 512 words, seen again and again up to there
            if isinstance(address, int):
                address &= 511
                v = mem[address] if address in mem else self.code[address] if address < len(self.code) and address not in rules.data else self.fresh(f"at{address}")
            else:
                v = self.fresh("anywhere")
                for a, w in mem.items():
                    v = Sym(z3.If(wide(address) & 511 == a, wide(w), wide(v)))
            if rules.loads:
                self.explorer.solver.add(rules.loads(wide(address), wide(v), self.loaded, self.head))
            self.loaded.append((wide(address), wide(v)))
        m.set_reg(m.dest, v)
        m.flags(v)

    def all(self):
        """Every head, every path. Raises Broken, or returns {(from, to): (most clocks, number of paths)}"""
        for head in [None, *self.rules.heads]:
            m, mem = self.begin(head)
            assume = [] if head is None else [self.rules.heads[head](State(m.r, mem))]
            self.explorer = Explorer(assume)
            if self.explorer.solver.check() != z3.sat:
                raise Broken(f"nothing can fulfil what should hold at {head}")
            for _, (to, clocks) in self.explorer.run(lambda: self.path(head)):
                if to is None:
                    continue
                most, paths = self.edges.get((head, to), (0, 0))
                self.edges[head, to] = max(most, clocks), paths + 1
        return self.edges
