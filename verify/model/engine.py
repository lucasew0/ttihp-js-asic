"""Golden model of one bit-engine, one call of `step` per clock.

Plain Python, written from docs/architecture.md sections 4 and 5, structured by instruction and not
like the Verilog. It is used three ways: Hypothesis fuzzes the chip against it, prove/engine.py runs
the same code on symbolic values to prove that the Verilog agrees for every state and input, and
the mutation run counts what each of those catches.

`fixes=False` is the chip at v0.1-baseline (a477263); True adds stuffed bits as long as the loop,
half-mode clock recovery, the differential Manchester fix and flags that survive a clear.
`half_pins=True` is a chip with half-clock pins. The model has the inputs on half clocks and the registers; what the
outputs do on the falling edge is `half/`."""

from dataclasses import dataclass, field

from lib.sym import pick

JMP, WAIT, OUT, IN, SET, LD, CTL, NOP = range(8)
NRZI, MANCHESTER = 1, 2
FIFO_DEPTH = 4


@dataclass
class Config:
    start: int = 0
    wrap_top: int = 63
    wrap_bot: int = 0
    div_int: int = 1
    div_frac: int = 0
    shift: int = 0
    code: int = 0
    lane: int = 0
    in0: int = 0
    in1: int = 0
    in2: int = 0
    in3: int = 0
    ss: int = 0
    half_out: int = 0       # half-clock pins: kept here, used by the pin cells only
    late_lanes: int = 0
    half_in: int = 0        # inputs on half clocks
    rf_mask: list = field(default_factory=lambda: [0] * 4)
    rf_match: list = field(default_factory=lambda: [0] * 4)
    rf_ctl: list = field(default_factory=lambda: [0] * 4)


@dataclass
class State:
    run: int = 0
    pc: int = 0
    delay: int = 0          # ticks left of the current instruction
    half: int = 0           # 1: in the second half of a Manchester bit
    held_bit: int = 0       # Manchester TX: line bit and whether it is a stuffed one
    held_stuff: int = 0
    first_half: int = 0     # Manchester RX: level seen in the first half
    x: int = 0
    y: int = 0
    tsr: int = 0
    rsr: int = 0
    tx_cnt: int = 0
    rx_cnt: int = 0
    lanes: int = 15
    tx_run: int = 0         # equal bits in a row, for stuffing
    rx_run: int = 0
    tx_last: int = 0
    rx_last: int = 0
    rx_level: int = 1       # NRZI RX: level of the previous bit
    hit: int = 0
    hit_value: int = 1
    collision: int = 0
    error: int = 0
    irq: int = 0
    doorbell: int = 0
    starved: int = 0        # an OUT waits for data
    bad_sum: int = 0        # a checksum bit was not as expected since the last CRCINIT rx
    late: int = 0           # data came for an OUT that had been waiting
    div: int = 1            # clocks to the next tick
    frac: int = 0
    lin_d: int = 0          # lanes one clock ago
    tx_gap: int = 0         # ticks since the last coded bit, for the length of a stuffed one
    tx_wait: int = 0        # the last gap between two of them
    tx_seen: int = 0        # a coded bit came before, and nothing stalled since
    tx_timed: int = 0       # tx_wait holds a gap
    rx_gap: int = 0
    rx_wait: int = 0
    rx_seen: int = 0
    rx_timed: int = 0


@dataclass
class Fifos:
    """What the engine sees of its FIFOs."""
    tx_head: int = 0
    tx_empty: int = 1
    rx_full: int = 0
    tx_sum: int = 0         # the next bit of the checksum, from the CRC units
    rx_sum: int = 0


@dataclass
class Actions:
    tx_pop: int = 0
    rx_push: int = 0
    rx_data: int = 0
    tx_crc: tuple = (0, 0)        # (valid, bit)
    rx_crc: tuple = (0, 0)
    crc_init_tx: int = 0
    crc_init_rx: int = 0
    resync: int = 0
    tx_sum: int = 0             # a bit of the checksum was used
    rx_sum: int = 0
    keep: int = 0               # bit 0 for what was sent, bit 1 for what was received
    undo: int = 0
    events: int = 0             # flags raised in this clock: reflex, collision, error, IRQ


def field_(v, lo, width):
    return (v >> lo) & ((1 << width) - 1)


def bit(v, i):
    return (v >> i) & 1


def put(v, i, b, width=4):
    """v with bit i set to b"""
    one = (1 << i) & ((1 << width) - 1)
    return pick(b, v | one, v & (one ^ ((1 << width) - 1)))


def threshold(n):
    return pick(n == 0, 16, n)


def tx_word(cfg, word):
    """A FIFO word as it goes into the shift register: the first bit out is at the end that shifts."""
    lsb = bit(cfg.shift, 8)
    n = threshold(field_(cfg.shift, 0, 4))
    return pick(lsb, word, (word << ((16 - n) & 15)) & 0xFFFF)


def rx_word(cfg, rsr, count):
    """The `count` newest bits of the shift register, right-aligned."""
    n = pick(count > 16, 16, count)
    lsb = bit(cfg.shift, 9)
    return pick(lsb, rsr >> ((16 - n) & 31), rsr & (((1 << n) - 1) & 0xFFFF))


class Engine:
    extras = True           # checksum bits, KEEP and UNDO; a chip without them ignores those instruction bits

    def __init__(self, fixes=False, cfg=None, state=None, half_pins=False):
        self.fixes, self.half_pins = fixes, half_pins
        self.cfg = cfg or Config()
        self.s = state or State()

    # -- pins ----------------------------------------------------------------------------------
    def lane_in(self, wires):
        """Lane levels after the per-lane input inversion."""
        inv = sum(bit(self.cfg.lane, 4 * i + 2) << i for i in range(4))
        return wires ^ inv

    def lane_out(self):
        return lane_pins(self.s.lanes, self.cfg.lane)

    # -- time ----------------------------------------------------------------------------------
    def ticking(self):
        return self.s.div <= 1

    def advance_divider(self, lin, resync, running, earlier, resync_lane):
        s, cfg = self.s, self.cfg
        if not running:
            s.div, s.frac = 1, 0
            return
        whole = pick(cfg.div_int == 0, 1, cfg.div_int)
        lane = field_(cfg.code, 12, 2)
        edge = bit(cfg.code, 11) & (bit(lin, lane) ^ bit(s.lin_d, lane))
        tick = self.ticking()
        half_mode = self.fixes and bit(cfg.ss, 3)
        restart = pick(half_mode, whole >> 1, whole)
        if cfg.half_in and (resync or edge):
            # Time in 1/256 clocks since the edge. Where the pin had its new level half a clock ago already, the edge
            # came in the first half of the clock. A tick on this clock whose sample is that new level has
            # had its bit, so a whole tick more goes by.
            tick_length = (whole << 8) | cfg.div_frac
            at = pick(resync, resync_lane, lane)
            first = bit(earlier, at) ^ bit(lin, at) ^ 1
            left = pick(half_mode, tick_length >> 1, tick_length) + pick(first, 128, 256)
            had_its_bit = pick(tick, bit(s.frac, 7), 0) & first & (resync ^ 1)
            left = left + pick(had_its_bit, tick_length, 0)
            # Gentle: the tick moves only a quarter or an eighth of the way there, in 1/32 clocks and for ticks of
            # up to 15 clocks (the numbers are cut to the bits that those need)
            gentle = half_mode & bit(cfg.ss, 4) & (resync ^ 1)
            free = pick(tick, ((whole & 15) << 8) + s.frac + cfg.div_frac, ((((s.div & 15) - 1) & 31) << 8) | s.frac) >> 3
            off = (field_(left, 3, 10) - free) & 0x7FF
            far = pick(bit(off, 10), off | 0x3800, off)
            moved = (free + pick(bit(cfg.ss, 5), far >> 3, far >> 2)) & 0x3FF
            s.div = pick(gentle, moved >> 5, field_(left, 8, 16))
            s.frac = pick(gentle, (moved & 31) << 3, field_(left, 0, 8))
        elif resync:
            s.div, s.frac = restart, 0
        elif edge:
            # In half mode an edge on a tick is late: one and a half ticks to the next
            late = pick(half_mode, (whole + restart) & 0xFFFF, whole)
            s.div, s.frac = pick(tick, late, restart), 0
        elif tick:
            f = s.frac + cfg.div_frac
            s.div, s.frac = (whole + (f >> 8)) & 0xFFFF, f & 0xFF
        else:
            s.div = (s.div - 1) & 0xFFFF

    # -- instructions --------------------------------------------------------------------------
    def next_pc(self):
        s, cfg = self.s, self.cfg
        return pick(s.pc == cfg.wrap_top, cfg.wrap_bot, (s.pc + 1) & 63)

    def execute(self, instr, lin, fifo, sample):
        """One clock of the instruction. Changes the state and returns what leaves the engine. `sample` is what IN reads."""
        s, act = self.s, Actions()
        if not s.run:
            return act
        op = field_(instr, 13, 3)
        self.gaps = s.tx_gap, s.rx_gap
        if self.fixes and self.ticking():
            s.tx_gap = pick(s.tx_gap == 31, 31, s.tx_gap + 1)
            s.rx_gap = pick(s.rx_gap == 31, 31, s.rx_gap + 1)
        if s.delay != 0:
            if self.ticking():
                s.delay = (s.delay - 1) & 31
            return act
        if op == WAIT:                      # polls every clock, ticks do not matter
            self.op_wait(instr, lin, fifo, act)
            return act
        if not self.ticking():
            return act
        if op == JMP:
            self.op_jmp(instr, lin, fifo)
        elif op == LD:
            self.op_ld(instr)
        else:
            wire = s.lanes          # NRZI and the collision check use the level before any side-set
            if s.half == 0:
                self.side_set(instr)
            s.delay = field_(instr, 8, 3)
            if op == OUT:
                self.op_out(instr, fifo, act, wire)
            elif op == IN:
                self.op_in(instr, sample, fifo, act, wire)
            elif op == SET:
                mask, values = field_(instr, 4, 4), instr & 15
                s.lanes = (s.lanes & (mask ^ 15)) | (values & mask)
                s.pc = self.next_pc()
            elif op == CTL:
                self.op_ctl(instr, fifo, act)
            else:
                s.pc = self.next_pc()
        return act

    def stalled(self):
        """Time was lost, so the ticks up to the next coded bit say nothing about the loop."""
        if self.fixes:
            self.s.tx_seen = self.s.rx_seen = 0

    def side_set(self, instr):
        s, how, lane = self.s, field_(instr, 11, 2), field_(self.cfg.ss, 0, 2)
        if how != 0:
            level = pick(how == 3, bit(s.lanes, lane) ^ 1, how >> 1)
            s.lanes = put(s.lanes, lane, level)

    def op_jmp(self, instr, lin, fifo):
        s, cond = self.s, field_(instr, 8, 4)
        if cond == 0:
            true = 1
        elif cond == 1:
            true = pick(s.x != 0, 1, 0)
            s.x = pick(s.x != 0, (s.x - 1) & 255, 0)
        elif cond == 2:
            true = pick(s.y != 0, 1, 0)
            s.y = pick(s.y != 0, (s.y - 1) & 255, 0)
        elif cond == 3:
            true = bit(lin, field_(instr, 6, 2))
        elif cond == 4:
            true = s.hit
        elif cond == 5:
            true = s.collision
        elif cond == 6:
            true = self.tx_available(fifo)
        elif cond == 7:
            true = fifo.rx_full ^ 1
        elif cond == 8:
            true = s.error
        elif cond == 9:
            true = pick(s.tx_cnt == 0, 1, 0)
        elif cond == 10:
            true = s.doorbell
        elif cond == 11:
            true, s.late = s.late, 0            # asking clears it
        elif cond == 12:
            true = s.bad_sum
        else:
            true = 0
        s.pc = pick(true ^ bit(instr, 12), instr & 63, self.next_pc())

    def tx_available(self, fifo):
        return (fifo.tx_empty ^ 1) | pick(self.s.tx_cnt != 0, 1, 0)

    def op_wait(self, instr, lin, fifo, act):
        s, source = self.s, instr & 15
        lane, pol = field_(instr, 4, 2), bit(instr, 7)
        now, before = bit(lin, lane), bit(s.lin_d, lane)
        if source == 0:
            done = now ^ pol ^ 1
        elif source == 1:
            done = (now ^ before) & (now ^ pol ^ 1)
        elif source == 2:
            done = self.tx_available(fifo) ^ pol ^ 1
        elif source == 3:
            done = s.doorbell ^ pol ^ 1
        elif source == 4:
            done = s.hit ^ pol ^ 1
        else:
            done = 0
        if done:
            if s.half == 0:
                self.side_set(instr)
            if source <= 1:
                s.rx_level = now
            self.stalled()
            act.resync = bit(instr, 6)
            s.delay = field_(instr, 8, 3)
            s.pc = self.next_pc()

    def op_out(self, instr, fifo, act, wire):
        s, cfg = self.s, self.cfg
        lane, source = field_(instr, 6, 2), field_(instr, 4, 2)
        if source != 0:
            level = pick(source == 3, pick(s.hit, s.hit_value, 1), source >> 1)
            s.lanes = put(s.lanes, lane, level)
            s.pc = self.next_pc()
            return
        # the next data bit, through the coder
        checksum = instr & 1
        if s.half == 0:
            if bit(cfg.shift, 10) & (checksum ^ 1) and s.tx_cnt == 0:
                if fifo.tx_empty:
                    self.stalled()
                    s.starved = 1
                    s.delay = 0             # starved: the same instruction again at the next tick
                    return
                act.tx_pop = 1
                act.events = act.events | (s.starved << 4)
                s.late, s.starved = s.late | s.starved, 0
                s.tsr, s.tx_cnt = tx_word(cfg, fifo.tx_head), threshold(field_(cfg.shift, 0, 4))
            if self.fixes:
                s.tx_wait, s.tx_timed = pick(s.tx_seen, self.gaps[0], s.tx_wait), s.tx_timed | s.tx_seen
            data = pick(checksum, fifo.tx_sum, pick(bit(cfg.shift, 8), s.tsr & 1, s.tsr >> 15))
            ones_only = bit(cfg.code, 7)
            limit = field_(cfg.code, 4, 3) + 1
            stuffed = bit(cfg.code, 8) & pick(s.tx_run == limit, 1, 0)
            b = pick(stuffed, pick(ones_only, 0, s.tx_last ^ 1), data)
            s.tx_run = count_run(ones_only, s.tx_run, s.tx_last, b)
            s.tx_last = b
        else:
            b, stuffed = s.held_bit, s.held_stuff
        code = field_(cfg.code, 0, 2)
        other = lane ^ 1
        if code == MANCHESTER:
            # 802.3: a 1 is low then high. Thomas (polarity 1): the opposite
            level = b ^ s.half ^ bit(cfg.code, 10) ^ 1
            if s.half == 0:
                s.held_bit, s.held_stuff, s.half = b, stuffed, 1
                s.lanes = put(s.lanes, lane, level)
                if self.fixes:
                    s.lanes = pick(bit(cfg.ss, 2), put(s.lanes, other, level ^ 1), s.lanes)
                return
            s.half = 0
        elif code == NRZI:
            level = bit(wire, lane) ^ b ^ 1
            s.half = 0
        else:
            level = b
            s.half = 0
        s.lanes = put(s.lanes, lane, level)
        s.lanes = pick(bit(cfg.ss, 2), put(s.lanes, other, level ^ 1), s.lanes)
        if self.fixes:
            s.tx_seen, s.tx_gap = 1, 0
        if stuffed:
            if self.fixes:
                s.delay = pick(s.tx_timed, s.tx_wait, s.delay)
            return
        if checksum:                                    # the shift register stays as it is
            act.tx_sum = 1
            s.pc = self.next_pc()
            return
        act.tx_crc = (bit(instr, 3), b)
        s.tsr = pick(bit(cfg.shift, 8), s.tsr >> 1, (s.tsr << 1) & 0xFFFF)
        s.tx_cnt = pick(s.tx_cnt == 0, 0, (s.tx_cnt - 1) & 31)
        s.pc = self.next_pc()

    def op_in(self, instr, lin, fifo, act, wire):
        s, cfg = self.s, self.cfg
        lane = field_(instr, 6, 2)
        level = bit(lin, lane)
        mine = bit(cfg.lane, lane << 2) | bit(cfg.lane, (lane << 2) | 3)
        lost = mine & bit(wire, lane) & (level ^ 1)
        s.collision = s.collision | lost
        act.events = act.events | (lost << 1)
        b = level
        if bit(instr, 5):
            code = field_(cfg.code, 2, 2)
            second = pick(code == MANCHESTER, s.half, 0)
            if self.fixes:
                timed = s.rx_seen & (second ^ 1)
                s.rx_wait, s.rx_timed = pick(timed, self.gaps[1], s.rx_wait), s.rx_timed | timed
            if code == MANCHESTER:
                if s.half == 0:
                    s.first_half, s.half = level, 1
                    return
                s.half = 0
                flat = s.first_half ^ level ^ 1                     # no edge in the middle
                s.error = s.error | flat
                act.events = act.events | (flat << 2)
                b = level ^ bit(cfg.code, 10)
            else:
                if code == NRZI:
                    b = level ^ s.rx_level ^ 1
                    s.rx_level = level
            if self.fixes:
                s.rx_seen, s.rx_gap = 1, 0
            ones_only = bit(cfg.code, 7)
            limit = field_(cfg.code, 4, 3) + 1
            stuffed = bit(cfg.code, 9) & pick(s.rx_run == limit, 1, 0)
            wrong = stuffed & pick(ones_only, b, b ^ s.rx_last ^ 1)
            s.error = s.error | wrong
            act.events = act.events | (wrong << 2)
            s.rx_run = count_run(ones_only, s.rx_run, s.rx_last, b)
            s.rx_last = b
            if stuffed:
                if self.fixes:
                    s.delay = pick(s.rx_timed, s.rx_wait, s.delay)
                return
        if instr & 1:                                   # a bit of the checksum: compared, not stored
            act.rx_sum = 1
            s.bad_sum = s.bad_sum | (b ^ fifo.rx_sum)
            s.pc = self.next_pc()
            return
        # a data bit
        s.rsr = pick(bit(cfg.shift, 9), (s.rsr >> 1) | (b << 15), ((s.rsr << 1) | b) & 0xFFFF)
        s.rx_cnt = pick(s.rx_cnt == 31, 31, s.rx_cnt + 1)
        act.rx_crc = (bit(instr, 4), b)
        word = rx_word(cfg, s.rsr, s.rx_cnt)
        self.reflex(word & 255, act)
        if bit(cfg.shift, 11) and s.rx_cnt == threshold(field_(cfg.shift, 4, 4)):
            s.rx_cnt = 0
            self.push(word, fifo, act, 1)
        s.pc = self.next_pc()

    def reflex(self, byte, act):
        """The first enabled slot whose bit count and masked data match wins."""
        s, cfg = self.s, self.cfg
        hit, value, irq = 0, s.hit_value, 0
        for i in (3, 2, 1, 0):
            ctl = cfg.rf_ctl[i]
            fires = (bit(ctl, 7) & pick(field_(ctl, 0, 5) == s.rx_cnt, 1, 0)
                     & pick((byte & cfg.rf_mask[i]) == cfg.rf_match[i], 1, 0))
            hit, value = hit | fires, pick(fires, bit(ctl, 5), value)
            irq = pick(fires, bit(ctl, 6), irq)
        s.hit, s.hit_value, s.irq = s.hit | hit, value, s.irq | irq
        act.events = act.events | hit | (irq << 3)

    def push(self, word, fifo, act, lossy):
        """RX word to the FIFO; if it is full, a lossy push drops the word and flags an error."""
        if fifo.rx_full:
            self.s.error = self.s.error | lossy
            act.events = act.events | (lossy << 2)
            return False
        act.rx_push, act.rx_data = 1, word
        return True

    def op_ld(self, instr):
        s, source = self.s, field_(instr, 10, 2)
        if source == 0:
            v = instr & 255
        elif source == 1:
            v = rx_word(self.cfg, s.rsr, s.rx_cnt) & 255
        else:
            v = s.rx_cnt
        if bit(instr, 12):
            s.y = v
        else:
            s.x = v
        s.pc = self.next_pc()

    def op_ctl(self, instr, fifo, act):
        s, cfg = self.s, self.cfg
        sub, a, block = field_(instr, 4, 4), instr & 15, instr & 1
        if sub == 0:                                    # PULL
            if not fifo.tx_empty:
                act.tx_pop = 1
                s.tsr, s.tx_cnt = tx_word(cfg, fifo.tx_head), threshold(field_(cfg.shift, 0, 4))
            elif block:
                s.delay = 0
                self.stalled()
                return
        elif sub == 1:                                  # PUSH
            if self.push(rx_word(cfg, s.rsr, s.rx_cnt), fifo, act, block ^ 1):
                s.rx_cnt = 0
            elif block:
                s.delay = 0
                self.stalled()
                return
        elif sub == 2:                                  # IRQ
            s.irq = 1
            act.events = act.events | 8
        elif sub == 3:                                  # CLR
            s.hit = s.hit & (bit(a, 0) ^ 1)
            s.collision = s.collision & (bit(a, 1) ^ 1)
            s.error = s.error & (bit(a, 2) ^ 1)
            if bit(a, 3):
                s.rx_cnt = s.rsr = s.rx_run = 0
        elif sub == 4:                                  # CRC init
            act.crc_init_tx, act.crc_init_rx = bit(a, 0), bit(a, 1)
            s.bad_sum = s.bad_sum & (bit(a, 1) ^ 1)
        elif sub == 5:                                  # MODE
            cfg.code = (cfg.code & (0xFFFF ^ 0x300)) | ((a & 3) << 8)
            s.tx_run = s.rx_run = 0
        elif sub == 6:                                  # HALT
            s.run = 0
        elif sub == 8:                                  # KEEP
            act.keep = a & 3
        elif sub == 9:                                  # UNDO
            act.undo = a & 3
            s.tx_cnt, s.rx_cnt = pick(bit(a, 0), 0, s.tx_cnt), pick(bit(a, 1), 0, s.rx_cnt)
        s.pc = self.next_pc()

    # -- registers -----------------------------------------------------------------------------
    def start(self):
        s = self.s
        s.run, s.pc, s.delay, s.half = 1, self.cfg.start, 0, 0
        s.div, s.frac = 1, 0
        s.tx_cnt = s.rx_cnt = s.tx_run = s.rx_run = 0
        s.tx_seen = s.rx_seen = s.tx_timed = s.rx_timed = s.starved = 0

    def write(self, addr, v, events):
        """A register write; it wins over what the program does to the same register in that clock, except
        that a flag raised in that clock stays."""
        s, c = self.s, self.cfg
        if addr == 0:                       # handled by `control`
            pass
        elif addr == 1:
            c.start = v & 63
        elif addr == 2:
            c.wrap_top, c.wrap_bot = v & 63, field_(v, 8, 6)
        elif addr == 3:
            c.div_int = v
        elif addr == 4:
            c.div_frac = v & 255
            if self.half_pins:
                c.half_out, c.late_lanes, c.half_in = bit(v, 8), field_(v, 9, 4), bit(v, 13)
        elif addr == 5:
            c.shift = v & 0xFFF
        elif addr == 6:
            c.code = v & 0x3FFF
        elif addr == 7:
            c.lane = v
        elif addr == 8:
            c.in0, c.in1 = v & 31, field_(v, 8, 5)
        elif addr == 9:
            c.in2, c.in3 = v & 31, field_(v, 8, 5)
        elif addr == 10:
            c.ss = v & (63 if self.fixes else 7)
        elif addr == 14:                    # FLAGS: 1 clears; bit 8 rings the doorbell, 9 silences it
            events = events if self.fixes else 0            # v0.1 lost them
            s.hit = (s.hit & (bit(v, 0) ^ 1)) | bit(events, 0)
            s.collision = (s.collision & (bit(v, 1) ^ 1)) | bit(events, 1)
            s.error = (s.error & (bit(v, 2) ^ 1)) | bit(events, 2)
            s.irq = (s.irq & (bit(v, 3) ^ 1)) | bit(events, 3)
            s.late = (s.late & (bit(v, 4) ^ 1)) | bit(events, 4)
            s.doorbell = (s.doorbell | bit(v, 8)) & (bit(v, 9) ^ 1)
        elif addr == 15:
            s.lanes = v & 15
        elif 16 <= addr and addr < 24:
            for i in range(4):
                if addr == 16 + 2 * i:
                    c.rf_mask[i], c.rf_match[i] = v >> 8, v & 255
                elif addr == 17 + 2 * i:
                    c.rf_ctl[i] = v & 255

    def control(self, was_running, we, addr, v, g_start, g_stop):
        """Start and stop: CTRL bit 0 runs or stops, bit 1 restarts; the global strobes do the same."""
        ctrl = we & pick(addr == 0, 1, 0)
        if g_start | (ctrl & (bit(v, 1) | (bit(v, 0) & (was_running ^ 1)))):
            self.start()
        elif g_stop | (ctrl & (bit(v, 0) ^ 1)):
            self.s.run = 0

    def read(self, addr, tx_level, rx_level, rx_head):
        s, c = self.s, self.cfg
        flags = s.hit | (s.collision << 1) | (s.error << 2) | (s.irq << 3)
        if addr == 0:
            return s.run
        if addr == 1:
            return c.start
        if addr == 2:
            return c.wrap_top | (c.wrap_bot << 8)
        if addr == 3:
            return c.div_int
        if addr == 4:
            return c.div_frac | (c.half_out << 8) | (c.late_lanes << 9) | (c.half_in << 13)
        if addr == 5:
            return c.shift
        if addr == 6:
            return c.code
        if addr == 7:
            return c.lane
        if addr == 8:
            return c.in0 | (c.in1 << 8)
        if addr == 9:
            return c.in2 | (c.in3 << 8)
        if addr == 10:
            return c.ss
        if addr == 11:
            return (flags | (s.run << 4) | (pick(rx_level != 0, 1, 0) << 5)
                    | (pick(tx_level == FIFO_DEPTH, 1, 0) << 6) | (s.doorbell << 7)
                    | (tx_level << 8) | (rx_level << 11) | (s.late << 14))
        if addr == 12:
            return tx_level
        if addr == 13:
            return rx_head
        if addr == 14:
            return flags | (s.late << 4) | (s.doorbell << 9)
        if addr == 15:
            return s.pc | (s.x << 8)
        for i in range(4):
            if addr == 16 + 2 * i:
                return c.rf_match[i] | (c.rf_mask[i] << 8)
            if addr == 17 + 2 * i:
                return c.rf_ctl[i]
        if addr == 24:
            return s.rx_cnt | (s.y << 8)
        if addr == 25:
            return s.lanes
        return 0

    # -- one clock -----------------------------------------------------------------------------
    def step(self, instr, wires, fifo, we=0, addr=0, data=0, g_start=0, g_stop=0, earlier=0):
        """`earlier`: the wires half a clock before."""
        if not self.extras:
            instr = without_extras(instr)
        lin, lin_h = self.lane_in(wires), self.lane_in(earlier)
        # On half clocks IN reads a clock back, or half a clock where the tick was due in the second half
        sample = pick(self.cfg.half_in, pick(self.s.frac >= 128, lin_h, self.s.lin_d), lin)
        was_running = self.s.run
        act = self.execute(instr, lin, fifo, sample)
        self.advance_divider(lin, act.resync, was_running, lin_h, field_(instr, 4, 2))
        self.s.lin_d = lin
        self.control(was_running, we, addr, data, g_start, g_stop)
        self.leaving = self.s.lanes, self.cfg.lane      # for the pins, which see a register write a clock later
        if we:
            self.write(addr, data, act.events)
        return act


def lane_pins(lanes, cfg_lane):
    """(out, oe). Open drain: a 0 pulls low, a 1 lets go; the pin is never driven high."""
    out = oe = 0
    for i in range(4):
        level = bit(lanes, i)
        od = bit(cfg_lane, 4 * i)
        invert = bit(cfg_lane, 4 * i + 1)
        out = out | (pick(od, 0, level ^ invert) << i)
        oe = oe | (pick(od, level ^ 1, bit(cfg_lane, 4 * i + 3)) << i)
    return out, oe


def without_extras(instr):
    op = instr >> 13
    if op in (2, 3):
        return instr & 0xFFFE
    return instr | 0xF0 if op == 6 and field_(instr, 4, 4) in (8, 9) else instr


def count_run(ones_only, run, last, b):
    same = pick(b ^ last, 0, 1)
    longer = (run + 1) & 15
    return pick(ones_only, pick(b, longer, 0), pick(same, longer, 1))
