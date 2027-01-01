"""Golden model of the whole chip: the models of its blocks, wired as in docs/architecture.md.

`Glue` is what the top level itself does (bus, address map, crossbar, read pipeline). `Chip` adds
the blocks and runs a clock at a time from the pins."""

from dataclasses import dataclass, field

from lib.sym import choose, pick
from model import engine as E
from model.byte_engine import ByteEngine
from model.engine import bit, field_
from model.feeder import Feeder
from model.host import HostPort
from model.parts import Crc, Fifo

CHIP_ID = 0xC401
SRAM, PROGRAMS, REGISTERS = 0, 1, 2         # top two address bits
# Registers outside the engines
G_CTRL, G_ID, PINSEL, CRC0, CRC1 = 0x80, 0x81, 0x82, 0x90, 0xA0
MAILBOX, MAILBOX_STATUS, HOST_IRQ, BYTE_STATUS, GUARDS, TIMER, TWIN, FEEDER = 0xB0, 0xB1, 0xB2, 0xB3, 0xB4, 0xB8, 0xBA, 0xC0
PINS = 14                                   # uio[7:0], then uo[5:0]


@dataclass
class Glue:
    ui1: int = 0            # two-stage input synchronisers
    ui2: int = 0
    uio1: int = 0
    uio2: int = 0
    ui_early: int = 0       # what the falling edge heard, half a clock before ui1: for the guards, and a clock on for the engines
    uio_early: int = 0
    ui_early2: int = 0
    uio_early2: int = 0
    pinsel: list = field(default_factory=lambda: [0] * PINS)
    pins: tuple = (0, 0, 0)     # what the pins show: uio_out, uio_oe, uo[5:0]
    byte_run: int = 0
    byte_reset: int = 0
    g_start: int = 0
    g_stop: int = 0
    host_irq: int = 0
    timer: int = 0
    # guards, one per engine: settings, lanes, whether the lanes are held off their pins, restart
    guard: list = field(default_factory=lambda: [0] * 4)
    guard_lanes: list = field(default_factory=lambda: [0] * 4)
    guard_on: list = field(default_factory=lambda: [0] * 4)
    guard_go: list = field(default_factory=lambda: [0] * 4)
    # twins: pair 0 is engines 0 and 1, pair 1 engines 2 and 3
    twin_on: int = 0
    twin_hold: int = 0
    twin_new: int = 0
    twin_differ: int = 0
    twin_read: int = 0      # the copy's register, a clock after the original's was read
    twin_reading: int = 0   # pair whose registers these are, one bit each
    twin_why: list = field(default_factory=lambda: [0, 0])
    # SRAM command register
    ram_on: int = 0
    ram_write: int = 0
    ram_addr: int = 0
    ram_data: int = 0
    # read pipeline: a read returns two clocks after its request
    store_addr: int = 0
    from_store: int = 0
    read1: int = 0
    read2: int = 0
    from_ram1: int = 0
    from_ram2: int = 0
    by_byte1: int = 0
    by_byte2: int = 0
    by_feeder1: int = 0
    by_feeder2: int = 0
    value1: int = 0
    value2: int = 0

    # -- pins ----------------------------------------------------------------------------------
    def drive(self, outs, oes):
        """(uio_out, uio_oe, uo[5:0]) from the lanes of the four engines"""
        out = oe = 0
        for p in range(PINS):
            sel = self.pinsel[p]
            on, eng, lane = bit(sel, 4), field_(sel, 2, 2), sel & 3
            out = out | ((on & bit(choose(outs, eng), lane)) << p)
            oe = oe | ((on & bit(choose(oes, eng), lane)) << p)
        # an output-only pin that is let go shows the pulled-up level
        used = sum(bit(self.pinsel[8 + k], 4) << k for k in range(6))
        o, e = field_(out, 8, 6), field_(oe, 8, 6)
        return out & 255, oe & 255, (o & e) | ((e ^ 63) & used)

    def next_pins(self, outs, oes):
        """What the pins will show, taken after `watch` and before the clock. outs, oes: the lanes of the engines after what their
        programs do in this clock. The settings are the ones before this clock's register write, so the pins see a write one
        clock later than the inside of the chip does."""
        reset = [self.twin_reset(k) for k in range(4)]
        return self.drive([pick(r, 15, x) for r, x in zip(reset, outs)],
                          [pick(r, 0, x & (self.held(k) ^ 15)) for k, (r, x) in enumerate(zip(reset, oes))])

    def lanes(self, select, uo, sums=0):
        """The four lane inputs of an engine; sources: uio 0-7, uo 8-13, the checksums are right 14-15, ui[4:0] 16-20, else 0"""
        return self.selected(select, self.uio2, uo | (sums << 6), self.ui2)

    def lanes_earlier(self, select, uo, sums=0):
        """The same half a clock before. The chip hears its own output-only pins on whole clocks only."""
        return self.selected(select, self.uio_early2, uo | (sums << 6), self.ui_early2)

    @staticmethod
    def selected(select, uio, uo, ui):
        source = uio | (uo << 8) | ((ui & 31) << 16)
        return sum(bit(source, field_(select, 5 * k, 5)) << k for k in range(4))

    # -- guards --------------------------------------------------------------------------------
    def held(self, k):
        """Lanes of engine k that a guard has taken off their pins; a copy listens to its original's guard."""
        at = self.answers_to(k)
        return pick(choose(self.guard_on, at) == 1, choose(self.guard_lanes, at), 0)

    def starts(self, k):
        at = self.answers_to(k)
        return (self.g_start >> at) & 1 | choose(self.guard_go, at)

    def watch(self, uo, running):
        """A clock of the four guards; `running`: is each engine at work?"""
        source = self.uio_early | (uo << 8) | ((self.ui_early & 31) << 16)
        for k in range(4):
            s, was = self.guard[k], self.guard_on[k]
            hit = bit(s, 6) & (bit(source, s & 31) ^ bit(s, 5) ^ 1)
            self.guard_on[k] = hit | (bit(s, 6) & bit(s, 7) & was)
            self.guard_go[k] = hit & bit(s, 8) & (was ^ 1) & running[k]

    # -- twins ---------------------------------------------------------------------------------
    def answers_to(self, k):
        """The engine number under which engine k is written, started and popped: a copy uses its original's."""
        return k ^ bit(self.twin_on, k >> 1) if k & 1 else k

    def twin_reset(self, k):
        return bit(self.twin_new, k >> 1) | (bit(self.twin_hold, k >> 1) & bit(self.twin_differ, k >> 1))

    def compare(self, b, engines):
        """engines: for each its (pins, everything else that leaves it, register at this address, words received)"""
        a, reads = b.addr & 255, b.valid & (b.we ^ 1) & pick(b.addr >> 14 == REGISTERS, 1, 0)
        was_reading, self.twin_reading, new = self.twin_reading, 0, self.twin_new
        unlike = pick(self.value1 == self.twin_read, 0, 1)
        for p in range(2):
            (pins, rest, _, words), other = engines[2 * p], engines[2 * p + 1]
            stale = pick(a & 31 == 13, 1, 0) & pick(words == 0, 1, 0)   # an empty queue shows what was there before
            self.twin_reading |= (reads & pick(a >> 5 == 2 * p, 1, 0) & (stale ^ 1) & (bit(new, p) ^ 1)) << p
            why = pick(pins == other[0], 0, 1) | (pick(rest == other[1], 0, 1) << 1) | ((bit(was_reading, p) & unlike) << 2)
            first = bit(self.twin_on, p) & (bit(self.twin_differ, p) ^ 1) & pick(why == 0, 0, 1)
            self.twin_why[p] = pick(bit(new, p), 0, pick(first, why, self.twin_why[p]))
            self.twin_differ = pick(bit(new, p), self.twin_differ & (3 ^ (1 << p)), self.twin_differ | (first << p))
        self.twin_read = pick(bit(a, 6), engines[3][2], engines[1][2])

    # -- bus -----------------------------------------------------------------------------------
    def bus(self, host, byte, feeder):
        """The access of this clock: the host goes first, then the byte-engine. `feeder`: (req, we, addr, data, look, place)"""
        h, e = host.req, byte.req
        req, *third, look, place = feeder
        we, addr, data = (pick(h, a, pick(e, b, c)) for a, b, c in
                          zip((host.we, host.addr, host.data), (byte.we, byte.addr, byte.data), third))
        return Access(h | e | req, we, addr, data, h, h & host.spec, req & ((h | e) ^ 1), look, place)

    def read_register(self, b, blocks):
        a = b.addr & 255
        if a < 0x80:
            return blocks.engine_read(field_(a, 5, 2), a & 31)
        if a == G_CTRL:
            return blocks.running() | (self.byte_run << 8)
        if a == G_ID:
            return CHIP_ID
        for p in range(PINS):
            if a == PINSEL + p:
                return self.pinsel[p]
        if a >> 3 == CRC0 >> 3:
            return blocks.crc_read(0, a & 7)
        if a >> 3 == CRC1 >> 3:
            return blocks.crc_read(1, a & 7)
        if a == MAILBOX:
            return blocks.mailbox_head(b.by_host | b.by_feeder)      # the feeder only gets here with a memory address
        if a == MAILBOX_STATUS:
            to_byte, to_host = blocks.mailbox_levels()
            return (to_byte | (to_host << 3) | (pick(to_byte != 0, 1, 0) << 6) | (pick(to_host != 0, 1, 0) << 7))
        if a == HOST_IRQ:
            return self.host_irq
        if a == BYTE_STATUS:
            return blocks.byte_pc() | (self.byte_run << 9)
        for k in range(4):
            if a == GUARDS + k:
                return self.guard[k] | (self.guard_on[k] << 9) | (self.guard_lanes[k] << 12)
        if a == TWIN:
            return (self.twin_on | (self.twin_hold << 4) | (self.twin_differ << 8) | (self.twin_why[0] << 10) | (self.twin_why[1] << 13))
        if a == TIMER:
            return self.timer
        if a >> 4 == FEEDER >> 4:
            return blocks.feeder_read(a & 15)
        return 0

    def read_data(self, ram_out):
        return pick(self.from_ram2, ram_out, self.value2)

    def clock(self, ui, uio, b, value, store_word, byte_halted, falling=None):
        """value: the register read by this access. store_word: from the program store at store_addr. falling: (ui, uio) on
        the falling edge before this one; without it the pins stand still for whole clocks."""
        self.ui_early2, self.uio_early2 = self.ui_early, self.uio_early
        self.ui_early, self.uio_early = falling or (self.ui1, self.uio1)
        self.ui1, self.ui2 = ui, self.ui1
        self.uio1, self.uio2 = uio, self.uio1
        area = b.addr >> 14
        self.value2 = pick(self.from_store, store_word, self.value1)
        self.value1 = value
        self.read1, self.read2 = b.valid & (b.we ^ 1) | b.look, self.read1
        self.from_ram1, self.from_ram2 = pick(area == SRAM, 1, 0) | b.look, self.from_ram1
        self.by_byte1, self.by_byte2 = (b.by_host | b.by_feeder | b.look) ^ 1, self.by_byte1
        self.by_feeder1, self.by_feeder2 = b.by_feeder | b.look, self.by_feeder1
        self.store_addr, self.from_store = b.addr & 127, pick(area == PROGRAMS, 1, 0)
        on_bus = b.valid & pick(area == SRAM, 1, 0)
        self.ram_on, self.ram_write = on_bus | b.look, on_bus & b.we
        self.ram_addr, self.ram_data = pick(b.look == 1, b.place, b.addr & 511), b.data
        self.timer = (self.timer + 1) & 0xFFFF
        self.byte_run = self.byte_run & (byte_halted & (self.byte_reset ^ 1) ^ 1)
        self.g_start = self.g_stop = self.byte_reset = self.twin_new = 0
        if b.writes_register():
            a, v = b.addr & 255, b.data
            if a == G_CTRL:
                self.g_start, self.g_stop, self.byte_reset = v & 15, field_(v, 4, 4), bit(v, 10)
                self.byte_run = pick(bit(v, 9), 0, self.byte_run | bit(v, 8))
            self.pinsel = [pick(a == PINSEL + p, v & 31, old) for p, old in enumerate(self.pinsel)]
            self.host_irq = pick(a == HOST_IRQ, v & 1, self.host_irq)
            self.timer = pick(a == TIMER, v, self.timer)
            for k in range(4):
                mine = a == GUARDS + k
                self.guard[k], self.guard_lanes[k] = pick(mine, v & 511, self.guard[k]), pick(mine, v >> 12, self.guard_lanes[k])
                self.guard_on[k] = pick(mine, 0, self.guard_on[k])
            if a == TWIN:
                self.twin_new = self.twin_on | (v & 3)
                self.twin_on, self.twin_hold = v & 3, field_(v, 4, 2)


@dataclass
class Access:
    valid: int
    we: int
    addr: int
    data: int
    by_host: int
    spec: int
    by_feeder: int
    look: int = 0                           # the feeder reads the memory at `place`, beside the bus
    place: int = 0

    def writes_register(self):
        return self.valid & self.we & pick(self.addr >> 14 == REGISTERS, 1, 0)

    def reads_register(self):
        """A read that counts: one fetched ahead has no side effect."""
        return self.valid & (self.we ^ 1) & (self.spec ^ 1) & pick(self.addr >> 14 == REGISTERS, 1, 0)

    def writes_program(self, k):
        """Engine k's program store; the 128 words are not repeated through the rest of the area."""
        return self.valid & self.we & pick(self.addr >> 5 == (PROGRAMS << 9) | k, 1, 0)


def greet(tx, rx, to_byte, to_host, irq, byte_runs, host_irq):
    """What the host hears before its data, four bytes: how many words each queue holds, and in two bits how the mailbox stands"""
    room = pick(to_byte == 4, 0, pick(to_byte <= 1, 3, 2))
    waiting = pick(to_host == 4, 3, to_host)
    two = lambda top, levels: (top << 6) | (levels[1] << 3) | levels[0]
    return (two(room, tx[:2]) << 24) | (two((irq << 1) | byte_runs, tx[2:]) << 16) | (two(waiting, rx[:2]) << 8) | two(host_irq, rx[2:])


class Chip:
    def __init__(self, fixes=False, search=0, ahead=0):
        self.fixes, self.search, self.ahead = fixes, search, ahead     # search: CRC1 can look for a flipped bit; ahead: the byte-engine can fetch ahead
        self.reset_pipe = [1, 1]
        self.ram, self.ram_out = [0] * 512, 0
        self.known = {}
        self.programs = [[0] * 32 for _ in range(4)]
        self.pending = [None] * 4               # a program word becomes readable a clock late
        self.reset()

    def reset(self):
        """Everything but the program memories and the input synchronisers."""
        old = getattr(self, "glue", None)
        self.glue = Glue()
        if old:
            for n in ("ui1", "ui2", "uio1", "uio2", "ui_early", "uio_early", "ui_early2", "uio_early2", "store_addr", "from_store"):
                setattr(self.glue, n, getattr(old, n))
        self.engines = [E.Engine(self.fixes) for _ in range(4)]
        self.tx, self.rx = [Fifo() for _ in range(4)], [Fifo() for _ in range(4)]
        self.crcs = [Crc(), Crc(can_search=self.search)]
        self.to_byte, self.to_host = Fifo(), Fifo()
        self.host, self.byte, self.feeder = HostPort(), ByteEngine(), Feeder()

    # what Glue.read_register asks for
    def engine_read(self, k, a):
        return self.engines[k].read(a, self.tx[k].level, self.rx[k].level, self.rx[k].head)

    def running(self):
        return sum(e.s.run << k for k, e in enumerate(self.engines))

    def crc_read(self, k, a):
        return self.crcs[k].read(a)

    def mailbox_head(self, by_host):
        return (self.to_host if by_host else self.to_byte).head

    def mailbox_levels(self):
        return self.to_byte.level, self.to_host.level

    def feeder_read(self, a):
        return self.feeder.read(a)

    def byte_pc(self):
        return self.byte.pc

    def outputs(self):
        """(uo_out, uio_out, uio_oe)"""
        out, oe, uo = self.glue.pins
        return uo | (self.glue.host_irq << 6) | (self.host.miso << 7), out, oe

    def look_up(self, what, lanes):
        """`what` is Glue.drive or Glue.next_pins; most clocks change no pin. lanes: (levels, settings) for each engine"""
        g = self.glue
        key = (what.__name__, *lanes, *g.pinsel, *(g.held(k) for k in range(4)), g.twin_reset(0), g.twin_reset(2))
        if key not in self.known:
            if len(self.known) > 10000:
                self.known.clear()
            outs, oes = zip(*(E.lane_pins(*l) for l in lanes))
            self.known[key] = what(outs, oes if what == g.next_pins else [x & ~g.held(k) for k, x in enumerate(oes)])
        return self.known[key]

    def step(self, ui, uio, rst_n=1):
        g = self.glue
        uo = self.look_up(g.drive, [(e.s.lanes, e.cfg.lane) for e in self.engines])[2]     # what the chip hears of itself
        space = sum(int(f.level < 4) << k for k, f in enumerate(self.tx))
        avail = sum(int(f.level > 0) << k for k, f in enumerate(self.rx))
        free = (self.host.req | self.byte.req) ^ 1
        heads = [f.head & 511 for f in self.rx]
        b = g.bus(self.host, self.byte, self.feeder.access(free, space, avail, heads))
        take, clear, put = self.feeder.shortcuts(free, avail, heads)
        value = self.read_register(b)
        returned, by_byte, by_feeder, data = g.read2, g.by_byte2, g.by_feeder2, g.read_data(self.ram_out)
        word = [p[e.s.pc & 31 if e.s.run else g.store_addr & 31] for p, e in zip(self.programs, self.engines)]
        store_word = word[g.store_addr >> 5]
        events = (sum(int(f.level > 0) << k for k, f in enumerate(self.rx))
                  | (int(any(f.level < 4 for f in self.tx)) << 4) | (int(self.to_byte.level > 0) << 5)
                  | (int(any(e.s.irq for e in self.engines) or any(self.feeder.done) or g.twin_differ > 0) << 6) | (int(g.timer == 0xFFFF) << 7))
        a, wr, rd = b.addr & 255, b.writes_register(), b.reads_register()
        greeting = greet([f.level for f in self.tx], [f.level for f in self.rx], self.to_byte.level, self.to_host.level,
                         int(any(e.s.irq for e in self.engines)), g.byte_run, g.host_irq)

        self.feeder.step(wr and a >> 4 == FEEDER >> 4, a & 15, b.data, free, space, avail, heads, returned & by_feeder, data,
                         tx_level=[f.level for f in self.tx], rx_level=[f.level for f in self.rx])

        # engines and their FIFOs
        taps, seen = [], []
        running = [e.s.run for e in self.engines]
        tx_sum, rx_sum = (self.crcs[0].sums()[i] | self.crcs[1].sums()[i] for i in (0, 1))
        sums = self.crcs[0].match | (self.crcs[1].match << 1)
        for k, e in enumerate(self.engines):
            sel = e.cfg.in0 | (e.cfg.in1 << 5) | (e.cfg.in2 << 10) | (e.cfg.in3 << 15)
            at = g.answers_to(k)
            mine = a >> 5 == at
            tx, rx = self.tx[k], self.rx[k]
            state = (e.s.pc, e.s.run, e.s.irq, tx.level, rx.level, rx.head & 511 if rx.level else 0)
            pins, register, words = (e.lane_out(), sel), self.engine_read(k, a & 31), rx.level
            act = e.step(word[k], g.lanes(sel, uo, sums), E.Fifos(tx.head, int(tx.level == 0), int(rx.level == 4), tx_sum >> at & 1, rx_sum >> at & 1),
                         wr & mine, a & 31, b.data, g.starts(k), (g.g_stop >> at) & 1)
            answer = put >> at & 1
            tx.step((wr and mine and a & 31 == 12) or answer, data if answer else b.data, act.tx_pop, clear >> at & 1 | act.undo & 1)
            rx.step(act.rx_push, act.rx_data, (rd and mine and a & 31 == 13) or take >> at & 1, act.undo >> 1)
            taps.append(act)
            crc = [v for t in (act.tx_crc, act.rx_crc) for v in (t[0], t[0] & t[1])] + [act.crc_init_tx, act.crc_init_rx]
            seen.append((pins, state + (*crc, act.tx_sum, act.rx_sum, act.keep, act.undo), register, words))
        g.watch(uo, running)
        g.pins = self.look_up(g.next_pins, [e.leaving for e in self.engines])
        resets = [g.twin_reset(k) for k in range(4)]
        g.compare(b, seen)
        for k in range(4):
            if resets[k]:
                self.engines[k] = E.Engine(self.fixes)
                self.tx[k].step(0, 0, 0, clear=1)
                self.rx[k].step(0, 0, 0, clear=1)
        mask = lambda f: sum(f(t) << k for k, t in enumerate(taps))
        self.feeder.said = tuple(mask(f) for f in (lambda t: t.keep & 1, lambda t: t.keep >> 1, lambda t: t.undo & 1, lambda t: t.undo >> 1))
        for k, c in enumerate(self.crcs):
            c.step((mask(lambda t: t.tx_crc[0]), mask(lambda t: t.tx_crc[1])),
                   (mask(lambda t: t.rx_crc[0]), mask(lambda t: t.rx_crc[1])),
                   mask(lambda t: t.crc_init_tx), mask(lambda t: t.crc_init_rx),
                   wr and a >> 3 == (CRC0, CRC1)[k] >> 3, a & 7, b.data, mask(lambda t: t.tx_sum), mask(lambda t: t.rx_sum))
        box = a == MAILBOX
        self.to_byte.step(wr and box and b.by_host, b.data, rd and box and not b.by_host)
        self.to_host.step(wr and box and not b.by_host, b.data, rd and box and b.by_host)

        # program stores and SRAM
        for k in range(4):
            if self.pending[k]:
                i, v = self.pending[k]
                self.programs[k][i] = v
            self.pending[k] = (b.addr & 31, b.data) if b.writes_program(g.answers_to(k)) else None
        if g.ram_on:
            if g.ram_write:
                self.ram[g.ram_addr] = g.ram_data
            else:
                self.ram_out = self.ram[g.ram_addr]

        halted, byte_reset, run = self.byte.halted, g.byte_reset, g.byte_run
        sck, csn, mosi = bit(g.ui2, 7), bit(g.ui2, 6), bit(g.ui2, 5)
        grant = self.byte.req & (b.by_host ^ 1)
        self.host.step(sck, csn, mosi, returned & ((by_byte | by_feeder) ^ 1), data, greeting)
        if byte_reset:
            self.byte = ByteEngine()
        else:
            others = self.ahead and g.ram_on and g.ram_write and not g.by_byte1
            self.byte.step(run, grant, returned & by_byte, data, events, g.ram_addr if others else None)
        g.clock(ui, uio, b, value, store_word, halted)
        resetting, self.reset_pipe = self.reset_pipe[1], [rst_n ^ 1, self.reset_pipe[0]]
        if resetting:
            self.reset()

    def read_register(self, b):
        return self.glue.read_register(b, self)
