"""Three parties touch the same registers at once: is there an order in which it makes sense?

The host (over its SPI port), the byte-engine and two bit-engines share queues, flags and run bits. Databases are tested for this
with a simple question (Herlihy and Wing's linearizability, 1990; Jepsen asks it of real databases): every operation lies between a
first and a last moment; is there one order, one operation after the other, inside those moments, which explains every answer? If
not, two operations that met have made something that neither of them means.

No right answer is written down for any run. `act` says what one operation does alone, the search does the rest.

    python order/order.py [SEED]        a hundred random runs from this seed on"""

import atexit
import os
import random
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble as bitasm  # noqa: E402
from braavos.byteasm import assemble as byteasm  # noqa: E402

FULL = 4
LOG, DONE = 0x140, 0x13F            # the byte-engine's log: one pair (time before, answer) for each operation; DONE turns 1
SETTLE = 14                         # clocks from the deciding bit of a host transfer until it has surely worked
STOPPING = 30                       # the byte-engine ends the instruction it is in

COPY = """        ld x 3
copy:   out l0 tsr
        in l0
        jmp x-- copy
"""
NAMES = ["give", "get", "status", "flags", "flags?", "level", "send", "take", "mail", "line", "line?", "runs", "ctrl", "halt", "until"]
ENGINE = {                          # what a bit-engine does, and the steps of it that others can see
    "echo": ("pull block\n" + COPY + "push block\nirq", ("pull", "push", "irq"), False),
    "once": ("pull block\n" + COPY + "irq\npush block\nhalt", ("pull", "irq", "push"), True),
    "bell": ("wait doorbell\npull block\n" + COPY + "push block\nirq", ("bell", "pull", "push", "irq"), False),
}


# ---------------------------------------------------------------- what one operation does when nobody else is there
# engine: (runs, step, word in hand, tx, rx, irq, bell)
# whole: (engines, to byte, to host, line, byte-engine: 0 stopped, 1 running, 2 stopped in the middle of an instruction)

def new(kinds):
    return (tuple((1, 0, 0, (), (), 0, 0) for _ in kinds), (), (), 0, 1)


def push(q, v):
    return q + (v,) if len(q) < FULL else q


def status(e):
    runs, _, _, tx, rx, irq, bell = e
    return len(rx) << 11 | len(tx) << 8 | bell << 7 | (len(tx) == FULL) << 6 | bool(rx) << 5 | runs << 4 | irq << 3


def work(kind, e):
    """The engine's next step, or None when it can not go on."""
    steps, stops = ENGINE[kind[0]][1:]
    runs, at, hand, tx, rx, irq, bell = e
    if not runs:
        return None
    what = "halt" if at == len(steps) else steps[at]
    if what == "pull":
        if not tx:
            return None
        hand, tx = tx[0], tx[1:]
    elif what == "push":
        if len(rx) == FULL:
            return None
        rx += (hand,)
    elif what == "irq":
        irq = 1
    elif what == "bell" and not bell:
        return None
    elif what == "halt":
        runs = 0
    at += 1
    if not stops and at == len(steps):
        at = 0
    return runs, at, hand, tx, rx, irq, bell


def act(state, who, op, answer):
    """The state after `op`, or None if it can not give this answer here."""
    engines, down, up, line, byte = state
    name, *a = op
    if who == "byte":
        if not byte:
            return None
        byte = byte & 1                                     # stopped: it still finishes the instruction it is in, then no more
    if name == "ctrl":                                      # start and stop bits, as in G_CTRL; stop is stronger than start only for the byte-engine
        v = a[0]
        engines = tuple((1, 0) + e[2:] if v >> i & 1 else (0,) + e[1:] if v >> i & 16 else e for i, e in enumerate(engines))
        byte = 2 * (byte > 0) if v & 0x200 else 1 if v & 0x100 else byte
    elif name == "runs":
        if answer != (byte & 1) << 8 | sum(e[0] << i for i, e in enumerate(engines)):
            return None
    elif name == "halt":
        byte = 0
    elif name == "send":
        down, up = (push(down, a[0]), up) if who == "host" else (down, push(up, a[0]))
    elif name == "take":
        q = down if who == "byte" else up
        if q and answer != q[0]:
            return None
        down, up = (down[1:], up) if who == "byte" else (down, up[1:])
    elif name == "mail":
        if answer != (bool(up) << 7 | bool(down) << 6 | len(up) << 3 | len(down)):
            return None
    elif name == "line":
        line = a[0]
    elif name == "line?":
        if answer != line:
            return None
    elif name == "until":                                   # waitev: mail, or any engine's IRQ
        if not (down if a[0] == 0x20 else any(e[5] for e in engines)):
            return None
    else:
        i, e = a[0], engines[a[0]]
        runs, at, hand, tx, rx, irq, bell = e
        if name == "give":
            tx = push(tx, a[1])
        elif name == "get":
            if rx and answer != rx[0]:
                return None
            rx = rx[1:]
        elif name == "status":
            if answer != status(e):
                return None
        elif name == "level":
            if answer != len(tx):
                return None
        elif name == "flags":
            v = a[1]
            irq, bell = irq & ~(v >> 3) & 1, 0 if v & 0x200 else 1 if v & 0x100 else bell
        elif name == "flags?":
            if answer != (bell << 9 | irq << 3):
                return None
        engines = engines[:i] + ((runs, at, hand, tx, rx, irq, bell),) + engines[i + 1:]
    return engines, down, up, line, byte


def lasts(kind, at):
    """Clocks from one step of the engine to the next: 14 ticks when it copies a word in between, else one."""
    return (14 if ENGINE[kind[0]][1][at] == "pull" else 1) * kind[1]


def explain(kinds, host, byte, limit=400_000):
    """host, byte: [(first moment, last moment, operation, answer)]. An order that explains it all, or None and how far it got.

    The engines' steps are nobody's to see, but their speed is known: `due` is the moment by which an engine that can go on has
    done so. Without it a lost word is always excused: the engine might have slept until the queue was full."""
    start = (0, 0, new(kinds), (0, 0))
    todo, came, best = [start], {start: None}, (0, 0)
    while todo:
        node = todo.pop()
        h, b, state, due = node
        if h + b > sum(best):
            best = h, b
        ready = [work(k, state[0][i]) for i, k in enumerate(kinds)]
        if h == len(host) and b == len(byte) and state[4] != 1 and not any(ready):
            order = []
            while came[node]:
                node, what = came[node]
                order.append(what)
            return order[::-1], None
        nexts = []
        for who, ops, at, others, other in (("host", host, h, byte, b), ("byte", byte, b, host, h)):
            if at == len(ops) or other < len(others) and others[other][1] < ops[at][0]:
                continue
            first, last, op, answer = ops[at]
            if any(r and first > t for r, t in zip(ready, due)):
                continue
            s = act(state, who, op, answer)
            if s:
                again = tuple(max(t, last + 3 * k[1] + 4) if work(k, e) and (not r or op[0] == "ctrl") else t
                              for k, e, r, t in zip(kinds, s[0], ready, due))
                nexts.append((last, (h + (who == "host"), b + (who == "byte"), s, again), (who, ops[at])))
        if b == len(byte) and state[4] == 1:                     # its program has ended in a halt
            nexts.append((0, (h, b, (*state[:4], 0), due), ("byte", "end")))
        for i, k in enumerate(kinds):
            if ready[i]:
                at = state[0][i][1]
                later = due[i] + (lasts(k, at) if at < len(ENGINE[k[0]][1]) else 0)
                nexts.append((0, (h, b, (state[0][:i] + (ready[i],) + state[0][i + 1:], *state[1:]), due[:i] + (later,) + due[i + 1:]), ("engine", i)))
        nexts.sort(key=lambda n: n[0], reverse=True)        # tried first: an engine's step (they are quick), then what must happen soonest
        for _, n, what in nexts:
            if n not in came:
                came[n] = node, what
                todo.append(n)
        if len(came) > limit:
            raise RuntimeError("too many orders")
    return None, best


# ---------------------------------------------------------------- the real thing

def port(e, reg):
    return R.eng(e, reg) & 0xFF


def code(ops):
    """The byte-engine's program: before each operation it writes down the time, after it the answer."""
    out = [f"li r5, {LOG}"]
    for name, *a in ops:
        out += [f"in r4, {R.TIMER}", "st r4, [r5]"]
        put = lambda v, p: [f"li r2, {v}", f"out r2, {p}", "ldi r1, 0"]  # noqa: E731
        out += {"ctrl": lambda: put(a[0], R.G_CTRL), "runs": lambda: [f"in r1, {R.G_CTRL}"], "halt": lambda: ["halt", "ldi r1, 0"],
                "send": lambda: put(a[0], R.MBOX), "take": lambda: [f"in r1, {R.MBOX}"], "mail": lambda: [f"in r1, {R.MBOX_STAT}"],
                "line": lambda: put(a[0], R.HOST_IRQ), "line?": lambda: [f"in r1, {R.HOST_IRQ}"],
                "until": lambda: [f"waitev {a[0]}", "ldi r1, 0"],
                "give": lambda: put(a[1], port(a[0], R.E_TXFIFO)), "get": lambda: [f"in r1, {port(a[0], R.E_RXFIFO)}"],
                "status": lambda: [f"in r1, {port(a[0], R.E_STATUS)}"], "level": lambda: [f"in r1, {port(a[0], R.E_TXFIFO)}"],
                "flags": lambda: put(a[1], port(a[0], R.E_FLAGS)), "flags?": lambda: [f"in r1, {port(a[0], R.E_FLAGS)}"]}[name]()
        out += ["st r1, [r5+1]", "addi r5, r5, 2"]
    out += [f"in r4, {R.TIMER}", "st r4, [r5]", f"li r5, {DONE}", "ldi r1, 1", "st r1, [r5]", "end: halt", "b end"]
    return byteasm("\n".join(out))[0]


def host_words(op):
    """(address, word to write or None) of an operation of the host"""
    name, *a = op
    reads = {"runs": R.G_CTRL, "take": R.MBOX, "mail": R.MBOX_STAT, "line?": R.HOST_IRQ}
    writes = {"ctrl": R.G_CTRL, "send": R.MBOX, "line": R.HOST_IRQ}
    if name in reads:
        return R.glob(reads[name]), None
    if name in writes:
        return R.glob(writes[name]), a[0]
    reg = {"give": R.E_TXFIFO, "get": R.E_RXFIFO, "status": R.E_STATUS, "level": R.E_TXFIFO, "flags": R.E_FLAGS, "flags?": R.E_FLAGS}[name]
    return R.eng(a[0], reg), a[1] if len(a) > 1 else None


def some(rng, who, few=None):
    """One operation, drawn; `few`: only operations of these names, if any fits"""
    e = rng.randrange(2)
    names = ["give"] * 4 + ["get"] * 4 + ["status"] * 2 + ["flags"] * 3 + ["flags?", "level", "send", "send", "take", "take", "mail", "line", "line?", "runs"]
    names += ["ctrl"] * (4 if who == "host" else 2) + (["halt"] * 3 + ["until"] if who == "byte" else [])
    n = rng.choice([n for n in names if not few or n in few] or names)
    if n == "give":
        return n, e, rng.randrange(1, 16)
    if n in ("get", "status", "level", "flags?"):
        return n, e
    if n == "flags":
        return n, e, rng.choice([8, 0x100, 0x200, 0x108, 0x208])
    if n == "send":
        return n, rng.randrange(1, 1 << 12)
    if n == "line":
        return n, rng.randrange(2)
    if n == "until":
        return n, rng.choice([0x20, 0x40])
    if n == "ctrl":
        if who == "host" and rng.random() < .7:
            return n, rng.choice([0x100, 0x100, 0x100, 0x200])
        return n, rng.choice([1, 2, 0x10, 0x20, 0x12, 0x21, 3])
    return (n,)


class Meeting:
    """One run on the chip: it plays the drawn operations and writes down who did what when."""

    def __init__(self, chip=CHIP):
        self.b = b = Board(chip, TOP, uio_in=0xFF, ena=1)
        now = b.n
        t = b.read(R.glob(R.TIMER))
        self.base = now + b.half * 48 + 3 - t            # the timer was read 3 clocks after the last address bit
        self.fresh = b.sim.snapshot(), b.n
        self.ready = {}

    def set_up(self, kinds):
        b = self.b
        b.sim.restore(self.fresh[0])
        b.n, b.half = self.fresh[1], 5
        if kinds not in self.ready:
            for i, (k, div) in enumerate(kinds):          # (program, clocks per tick)
                b.setup_engine(i, bitasm(ENGINE[k][0]), div=div, shift=R.shift_cfg(4, 4, autopull=False, autopush=False), lanecfg=R.lane_cfg({0: {'oe'}}),
                               lanein0=R.lane_in(R.LOOP_UO(i)))
                b.write(R.glob(R.G_PINSEL) + R.uo(i), [R.pinsel(i, 0)])
            self.ready[kinds] = b.sim.snapshot(), b.n
        b.sim.restore(self.ready[kinds][0])
        b.n = self.ready[kinds][1]

    def do(self, op, half, words=1):
        """An operation of the host; [first moment, last moment, operation, answer]"""
        b = self.b
        addr, v = host_words(op)
        start, answer = b.n, None
        if v is None:                                    # an answer needs a few clocks to come back: no faster than half = 5
            b.half = half = max(half, 5)
            answer = b.read(addr)
            bit = 23
        else:
            b.half = half
            b.write(addr, [v])
            bit = 39
        b.half = 5
        first = start + half * (2 * bit + 2)
        self.host.append((first, first + (STOPPING if op[0] == "ctrl" and v & 0x200 else SETTLE), op, answer))
        return answer

    def run(self, kinds, host, byte):
        """host: [(clocks to wait, clocks per half SCK, operation)]. Returns (host's story, byte-engine's story, did it finish)."""
        self.set_up(kinds)
        b, self.host = self.b, []
        b.write(0, code(byte))
        b.write(DONE, [0])
        b.write(R.glob(R.G_CTRL), [0x103])
        for gap, half, op in host:
            b.clock(gap)
            self.do(op, half)
        finished = False
        for _ in range(3 * len(byte) + 8):               # help it to the end: whatever it may be waiting for comes again and again
            if b.read(DONE):
                finished = True
                break
            for op in [("ctrl", 0x103), ("send", 7), ("flags", 0, 0x100), ("flags", 1, 0x100), ("give", 0, 5), ("give", 1, 6), ("get", 0), ("get", 1), ("take",)]:
                self.do(op, 2)
        for i in range(2):                               # what is left in the end
            for _ in range(20):
                b.clock(80)
                if not self.do(("status", i), 2) >> 11:
                    break
                self.do(("get", i), 2)
            self.do(("flags?", i), 2)
        while self.do(("mail",), 2) >> 7:
            self.do(("take",), 2)
        for op in ("line?",), ("runs",):
            self.do(op, 2)
        n = len(byte)
        log = b.read(LOG, 2 * n + 1)
        times, over = [], 0
        for t in log[0::2]:                              # the timer has 16 bits
            over += 65536 * bool(times and self.base + t + over < times[-1])
            times.append(self.base + t + over)
        story = [(times[i], times[i + 1], byte[i], log[2 * i + 1]) for i in range(n)] if finished else []
        return self.host, story, finished


def draw(seed, hosts=14, bytes_=20):
    rng = random.Random(seed)
    kinds = tuple((rng.choice(list(ENGINE)), rng.choice([1, 2, 3, 5])) for _ in range(2))
    few = rng.sample(NAMES, 5) if rng.random() < .8 else None     # a run with few kinds of operations brings the same ones together more often
    byte = [some(rng, "byte", few) for _ in range(bytes_)]
    host = [(rng.randrange(0, 120), rng.choice([2, 2, 3, 5]), some(rng, "host", few)) for _ in range(hosts)]
    return kinds, host, byte


def verdict(m, kinds, host, byte):
    h, b, finished = m.run(kinds, host, byte)
    if not finished:
        return "stuck"
    order, far = explain(kinds, h, b)
    return "fine" if order else f"no order explains it, best {far} of {len(h)}, {len(b)}"


def judge(m, seed, **size):
    return verdict(m, *draw(seed, **size))


def slide(m, seed, width=48, hosts=5, bytes_=9):
    """One of the host's operations moves through `width` clocks, one at a time, so that it meets on the same clock whatever is near."""
    kinds, host, byte = draw(seed, hosts, bytes_)
    j = random.Random(seed).randrange(len(host))
    out = []
    for d in range(width):
        out.append(verdict(m, kinds, host[:j] + [(host[j][0] + d, *host[j][1:])] + host[j + 1:], byte))
    return out


# ---------------------------------------------------------------- faults to plant: the check must find each of them

PLANTS = {
    # a word that arrives on the clock in which another one leaves is not counted
    "queue": ("braavos_fifo.v", "cnt <= cnt + {2'b00, do_push} - {2'b00, do_pop};", "cnt <= do_pop ? cnt - 3'd1 : cnt + {2'b00, do_push};"),
    # whoever writes FLAGS, for another flag too, wipes out an IRQ raised on that clock
    "flag": ("braavos_bit_engine.v", "irq_f <= irq_n;", "irq_f <= flags_w ? irq_f & ~csr_wdata[3] : irq_n;"),
    # the host port reads ahead for a burst; here that takes words out of the queues
    "ahead": ("project.v", " & ~(h_req & h_spec);", ";"),
    # the byte-engine goes on although the host had the bus on that clock
    "bus": ("project.v", "wire        be_gnt = be_req & ~h_req;", "wire        be_gnt = be_req;"),
}


REPAIR = {"braavos_byte_engine.v": [          # `halted` is there on the one clock that counts; the second flip-flop, hlt, is what gets stuck
    ("  reg        hlt;           // set by HALT, cleared once run drops\n", ""),
    ("halted <= 1'b0; hlt <= 1'b0;", "halted <= 1'b0;"),
    ("      if (!run) hlt <= 1'b0;\n", ""),
    ("run && !hlt", "run && !halted"),
    ("begin halted <= 1'b1; hlt <= 1'b1; end", "halted <= 1'b1;")],
          # a start with reset written on the clock of the HALT itself: the reset comes a clock later, with `halted`, which must not take the start away
          "project.v": [("if (be_halted) be_run <= 1'b0;", "if (be_halted && !be_rst_req) be_run <= 1'b0;")]}


def planted(name):
    """The chip's files with one fault in them"""
    file, old, new_ = PLANTS[name]
    return changed({file: [(old, new_)]})


def repaired():
    return changed(REPAIR)


def changed(texts):
    d = tempfile.mkdtemp(prefix="order-")
    atexit.register(shutil.rmtree, d, True)
    files = []
    for f in CHIP:
        text = open(f).read()
        for old, new_ in texts.get(os.path.basename(f), ()):
            assert text.count(old) == 1, old
            text = text.replace(old, new_)
        files.append(os.path.join(d, os.path.basename(f)))
        with open(files[-1], "w") as out:
            out.write(text)
    return files


if __name__ == "__main__":
    first, m = int(sys.argv[1]) if len(sys.argv) > 1 else 0, Meeting()
    found = {s: judge(m, s) for s in range(first, first + 100)}
    print("explained", sum(v == "fine" for v in found.values()), "of 100", {s: v for s, v in found.items() if v != "fine"})
