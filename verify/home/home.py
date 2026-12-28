"""python home/home.py [--states N] [--jobs J] [name ...]      does a program find its way back?

Dijkstra called a system self-stabilizing (1974) if it gets back to its proper work from any state whatever, by itself. Here a program that
listens is put into an inner state that has nothing to do with the wires: any instruction, any counter, any number of bits already collected.
The other end goes on talking as if nothing had happened, message after message with a pause between them. After how many messages is
everything read right again, and stays right?

`accident` does the same from the outside: the program is healthy, but the wires lose a pulse, get one too many, or are open for a while."""

import argparse
import collections
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../cores")]

from chip import Chip, R  # noqa: E402
import test as basic  # noqa: E402
import test_can as can_fw  # noqa: E402
import test_ps2 as ps2_fw  # noqa: E402
import test_usb_ls as usb_fw  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from protocols import can, ps2, usb_ls as usb  # noqa: E402
from real.recording import FIRST, LAST, LOGGER  # noqa: E402
from real.wires import SPI_LISTEN, TWO_KINDS, pairs  # noqa: E402
from touch.touch import LISTEN as I2C_LISTEN  # noqa: E402

MESSAGES, LONG = 8, 60             # so many messages; and so many for one that is still wrong after them. Not back after LONG counts as never


class Program:
    """What listens, and what is said to it. `say(rng)`: [(clocks, levels of ui)] of one message with the pause after it, and what should be read"""
    rest, firmware, event, x, y = 1, None, 0, range(256), (0,)

    def __init__(self, name, **k):
        self.name = name
        self.__dict__.update(k)

    def board(self):
        b = Chip()
        b.ui = b.sim.ui_in = self.rest
        code, _ = basm(self.firmware or LOGGER, consts={"EVENT": 1 << self.event, "FIFO": R.eng(self.event, R.E_RXFIFO) & 0xFF})
        assert len(code) < FIRST
        b.write(R.SRAM_BASE, code + [0] * (FIRST - len(code)))
        for e, (program, settings) in self.engines.items():
            reflex = settings.get("reflex")
            b.setup_engine(e, program, **{k: v for k, v in settings.items() if k != "reflex"})
            if reflex:
                b.write(R.eng(e, R.E_REFLEX), reflex)
        b.clock(50)
        b.write(R.glob(R.G_CTRL), 0x100 | sum(1 << e for e in self.engines))
        b.clock(400)
        return b

    def words(self, b):
        n = b.read(R.SRAM_BASE + 31)
        assert n <= LAST - FIRST, (self.name, n)
        return b.read(R.SRAM_BASE + FIRST, n) if n > 1 else [b.read(R.SRAM_BASE + FIRST)] if n else []


def uart(program=basic.UART_RX, name="serial"):
    def say(rng):
        out, items = [], [rng.randrange(256) for _ in range(rng.randrange(1, 5))]
        for v in items:
            out += [(32, 0)] + [(32, v >> i & 1) for i in range(8)] + [(32, 1)]
        return out + [(32 * 11, 1)], items
    return Program(name, engines={0: (assemble(program), dict(div=16, shift=R.shift_cfg(rx_bits=8, autopush=True, autopull=False), lanein0=R.lane_in(R.ui(0))))},
                   say=say, read=lambda w: w)


UART_BACK = basic.UART_RX.replace("start:  wait", "start:  clr rx\n        wait")     # half a bit less for a sender that is too fast


def spi(program=SPI_LISTEN, name="SPI"):
    def say(rng):
        out, items = [(40, 8)], [rng.getrandbits(16) for _ in range(rng.randrange(1, 4))]
        for w in items:
            for i in range(8):
                v = 8 | (w >> 2 * i & 3) << 1
                out += [(12, v), (12, v | 1)]
        return out + [(40, 8), (200, 0)], items
    return Program(name, rest=0, x=(0,), engines={0: (assemble(program), dict(div=1, shift=R.shift_cfg(rx_bits=16, autopush=True, autopull=False),
                                                                             lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2), R.ui(3))))}, say=say, read=lambda w: w)


def i2c(program=I2C_LISTEN, name="I2C"):
    def say(rng):
        first = rng.randrange(256)
        out, items = [(36, 1)], ["S", (first, rng.randrange(2))]
        items += [(rng.randrange(256), rng.randrange(2)) for _ in range(rng.randrange(4))]
        for v, ack in items[1:]:
            for bit in [v >> i & 1 for i in range(7, -1, -1)] + [ack]:
                out += [(15, 0 | 0), (45, 2 * bit), (36, 2 * bit | 1)]
        return out + [(60, 0), (36, 1), (300, 3)], items

    def read(words):
        out = []
        for w in words:
            if not w:
                out.append("S")
            elif out and out[-1] == "S":
                out.append((w >> 1 & 0xFF, w & 1))
            else:
                out.append((~w >> 2 & 0xFF, 1 - (w >> 1 & 1)))
        return out
    shift = R.shift_cfg(tx_bits=16, rx_bits=15, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False)
    return Program(name, rest=3, y=range(256), say=say, read=read, engines={0: (assemble(program), dict(
        div=1, shift=shift, lanecfg=R.lane_cfg({2: {"inv_in"}}), lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(1))))})


def i2c_target(program=basic.I2C_TARGET, name="I2C device"):
    """It answers on a pin of its own, which nobody looks at. Every message is an address, its own or another, and one byte"""
    def say(rng):
        mine = rng.randrange(2)
        items = [0xA0 | rng.randrange(2) if mine else rng.choice([v for v in range(256) if v >> 1 != 0x50]), rng.randrange(256)]
        out = [(36, 1)]
        for v in items:
            for bit in [v >> i & 1 for i in range(7, -1, -1)] + [1]:
                out += [(15, 0), (45, 2 * bit), (36, 2 * bit | 1)]
        return out + [(60, 0), (36, 1), (300, 3)], items[:1 + mine]
    m, c = R.reflex(count=8, mask=0xFE, match=0xA0, value=0)
    return Program(name, rest=3, say=say, read=lambda w: w, engines={0: (assemble(program), dict(
        div=1, shift=R.shift_cfg(rx_bits=8, rx_lsb=False, autopush=True, autopull=False), lanein0=R.lane_in(R.ui(0), R.ui(1)), reflex=[m, c]))})


def keyboard(program=ps2_fw.LISTEN, name="PS/2", div=ps2_fw.LISTEN_DIV // 10):
    """All times are a tenth"""
    def say(rng):
        out, items = [], [rng.randrange(256)]
        for bit in ps2.frame(items[0]):
            out += [(90, 1 | bit << 1), (180, bit << 1), (90, 1 | bit << 1)]
        return out + [(1200, 3)], items

    def read(words):
        got = [ps2.unpack([w >> i & 1 for i in range(11)]) for w in words]
        return [None if errors else byte for byte, _, errors in got]
    return Program(name, rest=3, say=say, read=read, engines={0: (assemble(program), dict(
        div=div, shift=R.shift_cfg(tx_bits=11, rx_bits=11, autopull=False, autopush=True), lanein0=R.lane_in(R.ui(0), R.ui(1))))})


PS2_BEFORE = """                       ; the program of test_ps2.py before this test: it counts eleven falling edges, and has no clock
.wrap_target
start:  wait fall l0
        jmp pin l1 start
        in l1
        ld x 9
bit:    wait fall l0
        in l1
        jmp x-- bit
.wrap
"""


def can_bus(program=can_fw.CAN_LISTEN, name="CAN"):
    n, e = round(60 * 256 * 0.967 / 4), can_fw.RX
    firmware = "\n".join([f"EVENTS = {0x41 << e}", f"STAT = {R.eng(e, R.E_RXFIFO) - 2 & 0xFF}", f"FIFO = {R.eng(e, R.E_RXFIFO) & 0xFF}", f"NOTE = {R.eng(e, 0x18) & 0xFF}",
                          TWO_KINDS.format(after=f"        ldi  r3, {8 << e}\n        out  r3, 0x0E")])

    def say(rng):
        f = can.Frame(rng.getrandbits(11), rng.randbytes(rng.randrange(5)))
        return [(60, v) for v in f.wire(True)] + [(60 * 14, 1)], [(f.id, f.data)]

    def read(words):
        out, bits = [], []
        for kind, w in pairs(words):
            if not kind:
                bits += can.msb_first(w, 16)
                continue
            if w >> 8 < 16:
                bits = bits[:-16] + bits[len(bits) - (w >> 8):]
            r = can.parse_bits(bits + [1] * 3) if len(bits) > 15 else None
            out.append((r.frame.id, r.frame.data) if r and r.frame and not r.errors else None)
            bits = []
        return out
    return Program(name, firmware=firmware, engines={e: (assemble(program), dict(div=n >> 8, frac=n & 255, shift=R.shift_cfg(rx_bits=16, rx_lsb=False, autopull=False),
                                                                                code=R.code_cfg(dpll=True), lanein0=R.lane_in(R.ui(0))))}, say=say, read=read)


def usb_low(name="USB", eop=usb_fw.USB_EOP):
    lines, rx, end = R.lane_in(R.ui(0), R.ui(1)), usb_fw.RX, usb_fw.EOP
    firmware = "\n".join([f"EVENTS = {1 << rx | 1 << end}", f"STAT = {R.eng(rx, R.E_RXFIFO) - 2 & 0xFF}", f"FIFO = {R.eng(rx, R.E_RXFIFO) & 0xFF}",
                          f"NOTE = {R.eng(end, R.E_RXFIFO) & 0xFF}", TWO_KINDS.format(after=f"        ldi  r3, 3\n        out  r3, {R.eng(rx, R.E_CTRL) & 0xFF}")])

    def say(rng):
        p = usb.data("DATA0", rng.randbytes(rng.randrange(1, 9)))
        return [(40, v[0] << 1 | v[1]) for v in usb.levels(p)] + [(40 * 8, 1)], [p]

    def read(words):
        out, now = [], []
        for kind, w in pairs(words):
            if not kind:
                now.append(w & 0xFF)
            else:
                out += [bytes(now[1:])] if now else []
                now = []
        return out
    shift = R.shift_cfg(rx_bits=8, autopush=True, autopull=False)
    return Program(name, firmware=firmware, x=(0,), say=say, read=read, engines={
        rx: (assemble(usb_fw.USB_RX), dict(div=usb_fw.RX_DIV, shift=shift, lanein0=lines, sscfg=R.SS_DPLL_HALF,
                                           code=R.code_cfg(rx="nrzi", stuff_n=6, ones_only=True, rx_destuff=True, dpll=True))),
        end: (assemble(eop), dict(div=usb_fw.EOP_DIV, shift=R.shift_cfg(autopush=False, autopull=False), lanein0=lines))})


PROGRAMS = {p.name: p for p in (uart(), spi(), i2c(), i2c_target(), keyboard(), can_bus(), usb_low(),
                                 uart(UART_BACK, "serial, repaired"), keyboard(PS2_BEFORE, "PS/2, before", 1))}


def back(got, said):
    """After how many messages everything is right, len(said) for never. Rubbish before that does not count."""
    for k in range(len(said)):
        want = sum(said[k:], [])
        if got[-len(want):] == want:
            return k
    return len(said)


def play(b, wave, at=None, act=None):
    """`act` is called before clock `at`"""
    now = 0
    for n, v in wave:
        if at is not None and now <= at < now + n:
            b.sim.ui_in = b.spi | v
            b.sim.clocks(at - now)
            act()
            b.sim.clocks(max(0, n - 1 - (at - now)))
        else:
            b.sim.ui_in = b.spi | v
            b.sim.clocks(n)
        now += n
        b.ui = v


def states(p, engine, limit, rng):
    """Every instruction with every value of the counters that matter, if there are not more than `limit`; the rest of the state at random"""
    size = len(p.engines[engine][0].words)
    shape = [range(size), p.x if engine == min(p.engines) or p.name == "USB" else (0,), p.y, range(32)]
    if p.name == "USB" and engine == usb_fw.EOP:
        shape[1] = range(32)
    total = 1
    for s in shape:
        total *= len(s)
    pick = range(total) if total <= limit else rng.sample(range(total), limit)
    for i in pick:
        v = []
        for s in shape:
            i, k = divmod(i, len(s))
            v.append(s[k])
        yield dict(pc=v[0], x_reg=v[1], y_reg=v[2], rx_cnt=v[3], rsr=rng.getrandbits(16), dly_cnt=rng.randrange(8), div_cnt=rng.randrange(1, 1 + p.engines[engine][1]["div"]),
                   lane_val=15, rx_run=rng.randrange(8), rx_last=rng.randrange(2), rx_prev=rng.randrange(2)), total


def trial(p, b, fresh, seed, engine=None, state=None, spoil=None):
    """`k` messages until right. The state is set at a random moment of the first message."""
    for messages in (MESSAGES, LONG):
        rng = random.Random(seed)
        b.sim.restore(fresh)
        b.ui = p.rest
        talk = [p.say(rng) for _ in range(messages)]
        first = talk[0][0]
        if state is not None:
            play(b, first, rng.randrange(sum(n for n, _ in first)), lambda: b.put(engine, **state))
        else:
            play(b, spoil(first, rng))
        play(b, sum((t[0] for t in talk[1:]), []))
        k = back(p.read(p.words(b)), [t[1] for t in talk])
        if k < messages:
            break
    return k


def lose(wave, rng):
    """One line does not make one of its pulses"""
    out = [list(x) for x in wave]
    line = 1 << rng.choice([i for i in range(4) if len({v >> i & 1 for _, v in wave}) > 1])
    flips = [i for i in range(1, len(out)) if (out[i][1] ^ out[i - 1][1]) & line]
    if len(flips) < 2:
        return wave
    k = rng.randrange(len(flips) - 1)
    for i in range(flips[k], flips[k + 1]):
        out[i][1] ^= line
    return [tuple(x) for x in out]


def spike(wave, rng):
    """One line jumps for 0.05 to 0.5 us"""
    line, i = 1 << rng.choice([i for i in range(4) if len({v >> i & 1 for _, v in wave}) > 1]), rng.randrange(len(wave))
    n, v = wave[i]
    long = min(n - 2, rng.randrange(3, 30))
    if long < 1:
        return wave
    at = rng.randrange(1, n - long)
    return wave[:i] + [(at, v), (long, v ^ line), (n - at - long, v)] + wave[i + 1:]


def unplugged(wave, rng):
    """The plug goes in in the middle of a message: before that all lines are high"""
    k = rng.randrange(1, len(wave))
    return [(n, 15) for n, _ in wave[:k]] + wave[k:]


def cut(wave, rng):
    """The sender stops in the middle and lets go of the lines"""
    return wave[:rng.randrange(1, len(wave))] + wave[-1:]


ACCIDENTS = {"lost pulse": lose, "spike": spike, "plugged in": unplugged, "cut off": cut}


def work(job):
    name, engine, seed, limit, part, parts = job
    p = PROGRAMS[name]
    b = p.board()
    fresh, out, worst = b.sim.snapshot(), collections.Counter(), {}
    rng = random.Random(f"{name}{engine}{seed}")
    if engine in ACCIDENTS:
        for i in range(limit // parts):
            k = trial(p, b, fresh, f"{name}{engine}{seed}/{part}/{i}", spoil=ACCIDENTS[engine])
            out[k] += 1
            worst.setdefault(k, (part, i))
        return name, engine, out, worst, 0
    total = 0
    for i, (state, total) in enumerate(states(p, engine, limit, rng)):
        if i % parts == part:
            k = trial(p, b, fresh, f"{seed}/{i}", engine, state)
            out[k] += 1
            worst.setdefault(k, state)
    return name, engine, out, worst, total


def table(names, limit, seed, jobs, accidents=True, states_=True):
    todo = []
    for n in names:
        for what in ([*PROGRAMS[n].engines] if states_ else []) + (list(ACCIDENTS) if accidents else []):
            m = limit if what not in ACCIDENTS else min(limit, 1000)
            todo += [(n, what, seed, m, i, 8) for i in range(8)]
    all_ = {}
    with multiprocessing.Pool(jobs) as pool:
        for i, (name, what, out, worst, total) in enumerate(pool.imap_unordered(work, todo)):
            print(f"{i + 1} of {len(todo)}", end="\r", file=sys.stderr, flush=True)
            a = all_.setdefault((name, what), [collections.Counter(), {}, total])
            a[0] += out
            for k, w in worst.items():
                a[1].setdefault(k, w)
    return all_


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", default=list(PROGRAMS))
    ap.add_argument("--states", type=int, default=2000)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    all_ = table(a.names or list(PROGRAMS), a.states, a.seed, a.jobs)
    for (name, what), (out, worst, total) in sorted(all_.items(), key=lambda x: (list(PROGRAMS).index(x[0][0]), str(x[0][1]))):
        n = sum(out.values())
        what = f"engine {what}, {'all' if n == total else n} of {total} states" if total else what
        print(f"{name:16s} {what:38s} right again after", ", ".join(f"{k if k < LONG else 'NEVER'}: {v}" for k, v in sorted(out.items())))
        if LONG in out:
            print("        for example", worst[LONG])


if __name__ == "__main__":
    main()
