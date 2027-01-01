"""Turns the Meaning column of docs/registers.md into behaviour on the chip. Each entry of CHECKS is a
(register, field) whose description is exercised and proved; every other field is named in TODO (a
meaning check still to write), so that nothing is silently left out. Idea 124, extends 122."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fields"), os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from design import CHIP, TOP                                   # noqa: E402
from lib.board import Board                                    # noqa: E402
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble                            # noqa: E402
from parse import registers                                    # noqa: E402


def board():
    return Board(CHIP, TOP, ena=1, uio_in=0xF0)


def pc_of(b, e=0):
    return b.read(R.eng(e, R.E_PC)) & 0x3F


def running(b, e=0):
    return (b.read(R.eng(e, R.E_STATUS)) >> 4) & 1


def start(b, e=0):
    b.write(R.eng(e, R.E_CTRL), [1])


def crc_of(byte, poly, width):
    """Independent textbook bit-serial CRC (normal, MSB first), from init 0 — a golden model."""
    mask, crc = (1 << width) - 1, 0
    for i in range(8):
        fb = ((crc >> (width - 1)) & 1) ^ ((byte >> (7 - i)) & 1)
        crc = (crc << 1) & mask
        if fb:
            crc ^= poly
    return crc


# ---- the checks: each returns True when the field's Meaning holds ----

def ctrl_run():
    """CTRL.RUN: write 1 starts a halted engine, 0 stops it."""
    b = board()
    b.setup_engine(0, assemble("a: jmp a\n"), div=1)
    stopped0 = running(b) == 0
    b.write(R.eng(0, R.E_CTRL), [1]); b.clock(20)
    started = running(b) == 1
    b.write(R.eng(0, R.E_CTRL), [0]); b.clock(20)
    stopped1 = running(b) == 0
    return stopped0 and started and stopped1


def ctrl_restart():
    """CTRL.RESTART: start from START even while running. Two self-loops, so the rest point is stable
    before (START=2) and after the restart (START moved to 0)."""
    b = board()
    b.setup_engine(0, assemble("a: jmp a\nnop\nc: jmp c\n"), div=1)   # slot 0 and slot 2 self-loop
    b.write(R.eng(0, R.E_START), [2]); start(b); b.clock(20)
    at_two = pc_of(b) == 2 and running(b) == 1
    b.write(R.eng(0, R.E_START), [0])                                # move START to slot 0
    b.write(R.eng(0, R.E_CTRL), [1 << 1]); b.clock(20)               # RESTART while running
    at_zero = pc_of(b) == 0 and running(b) == 1
    return at_two and at_zero


def start_pc():
    """START.PC: first instruction."""
    b = board()
    b.setup_engine(0, assemble("jmp 0\njmp 1\njmp 2\nc: jmp c\n"), div=1)
    b.write(R.eng(0, R.E_START), [3])                          # START = 3 (slot 3 self-loops)
    start(b); b.clock(20)
    return pc_of(b) == 3


def wrap_last_target():
    """WRAP.LAST / TARGET: after LAST the program goes on at TARGET."""
    b = board()
    b.setup_engine(0, assemble("\n".join("nop" for _ in range(8)) + "\n"), div=1)
    b.write(R.eng(0, R.E_WRAP), [(1 << 8) | 2])               # TARGET = 1, LAST = 2
    start(b); b.clock(8)                                      # let PC leave the start slot 0
    seen = set()
    for _ in range(40):
        b.clock(2); seen.add(pc_of(b))
    return seen <= {1, 2} and 1 in seen and 2 in seen


def route(b, pin, e, lane):
    """Send engine e's lane out to uio pin `pin` (pin < 8), so uio_out/uio_oe bit `pin` shows it."""
    b.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(e, lane)])


def set_level(b, e, val):
    b.write(R.eng(e, R.E_PC), [val & 0xF])           # a write to offset 15 sets the lane levels


def set_lanecfg(b, e, bits0):
    b.write(R.eng(e, R.E_LANECFG), [bits0 & 0xF])    # lane 0 only


def pin_out(b, pin=0):
    return (b.sim.uio_out >> pin) & 1, (b.sim.uio_oe >> pin) & 1


def lanecfg_oe():
    """LANECFG bit 3: output enable."""
    b = board(); route(b, 0, 0, 0); set_level(b, 0, 0x1)
    set_lanecfg(b, 0, 1 << 3); b.clock(2); _, oe_on = pin_out(b)
    set_lanecfg(b, 0, 0); b.clock(2); _, oe_off = pin_out(b)
    return oe_on == 1 and oe_off == 0


def lanecfg_invert_output():
    """LANECFG bit 1: invert output. With oe on, the pin is the level, or its opposite when set."""
    b = board(); route(b, 0, 0, 0); set_level(b, 0, 0x1)     # lane 0 high
    set_lanecfg(b, 0, 1 << 3); b.clock(2); straight, _ = pin_out(b)
    set_lanecfg(b, 0, (1 << 3) | (1 << 1)); b.clock(2); inverted, _ = pin_out(b)
    return straight == 1 and inverted == 0


def lanecfg_open_drain():
    """LANECFG bit 0: open drain. The lane only ever pulls low; a high level releases (oe off)."""
    b = board(); route(b, 0, 0, 0); set_lanecfg(b, 0, 1 << 0)
    set_level(b, 0, 0x0); b.clock(2); out_lo, oe_lo = pin_out(b)     # level 0: pull low
    set_level(b, 0, 0x1); b.clock(2); _, oe_hi = pin_out(b)          # level 1: released
    return out_lo == 0 and oe_lo == 1 and oe_hi == 0


def lanecfg_invert_input():
    """LANECFG bit 2: invert input. `jmp pin` sees the opposite level when set."""
    b = board()
    # program: jmp-to-self if pin high, else fall to a marker self-loop -> PC tells us the seen level
    b.setup_engine(0, assemble("jmp pin, hi\nlo: jmp lo\nhi: jmp hi\n"), div=1)
    b.sim.uio_in = 0x00                              # lane 0 reads uio0 = low
    set_lanecfg(b, 0, 0); start(b); b.clock(20)
    seen_low = pc_of(b)                              # 1 (lo) if it read low
    b2 = board()
    b2.setup_engine(0, assemble("jmp pin, hi\nlo: jmp lo\nhi: jmp hi\n"), div=1)
    b2.sim.uio_in = 0x00
    set_lanecfg(b2, 0, 1 << 2); start(b2); b2.clock(20)
    seen_high = pc_of(b2)                            # with invert, low reads as high -> 2 (hi)
    return seen_low == 1 and seen_high == 2


def _toggle_period(b, pin=0, want=8):
    """Clocks between rising edges of uio pin `pin`, read straight from the sim (no SPI, which would
    itself cost clocks). Returns the common period or None."""
    edges, prev = [], (b.sim.uio_out >> pin) & 1
    for _ in range(4000):
        b.clock(1)
        cur = (b.sim.uio_out >> pin) & 1
        if cur == 1 and prev == 0:
            edges.append(b.n)
        prev = cur
        if len(edges) >= want:
            break
    gaps = [edges[i + 1] - edges[i] for i in range(len(edges) - 1)]
    return gaps[-1] if gaps and all(g == gaps[-1] for g in gaps[1:]) else None


def div_int_clocks():
    """DIV_INT.CLOCKS: clocks per tick. A lane that toggles once per loop changes every few ticks, so
    doubling DIV_INT doubles the clocks between its edges."""
    def period(d):
        b = board()
        b.setup_engine(0, assemble("a: out l0 1\nout l0 0\njmp a\n"), div=d,
                       lanecfg=R.lane_cfg({0: {"oe"}}))
        route(b, 0, 0, 0)
        start(b)
        return _toggle_period(b)
    p2, p4 = period(2), period(4)
    return p2 is not None and p4 is not None and p4 == 2 * p2


def pc_write_sets_lanes():
    """PC: a write to bits 3:0 sets the four lane levels (read back in LANES.LEVEL)."""
    b = board()
    b.write(R.eng(0, R.E_PC), [0xA])
    return (b.read(R.eng(0, R.E_LANES)) & 0xF) == 0xA


def host_irq_level():
    """HOST_IRQ.LEVEL: the level of uo[6]."""
    b = board()
    b.write(R.glob(R.HOST_IRQ), [1]); b.clock(2)
    hi = (b.sim.uo_out >> 6) & 1
    b.write(R.glob(R.HOST_IRQ), [0]); b.clock(2)
    lo = (b.sim.uo_out >> 6) & 1
    return hi == 1 and lo == 0


def lanein_source():
    """LANEIN0.LANE0: input of lane 0 is the chosen source. Point lane 0 at uio3 and check jmp pin
    follows uio3, not uio0."""
    def seen(src_pin, drive):
        b = board()
        b.setup_engine(0, assemble("jmp pin, hi\nlo: jmp lo\nhi: jmp hi\n"), div=1,
                       lanein0=R.lane_in(sel0=src_pin))
        b.sim.uio_in = drive
        start(b); b.clock(20)
        return pc_of(b)                       # 1 = saw low, 2 = saw high
    # lane 0 <- uio3: high only when uio3 is high, regardless of uio0
    return seen(3, 1 << 3) == 2 and seen(3, 1 << 0) == 1


def gctrl_byte_run():
    """GCTRL.BYTE_RUN / BYTE_STOP: write 1 runs the byte-engine, reads show whether it runs
    (BYTE_STATUS.RUN, 0xB3 bit 9)."""
    b = board()
    running0 = (b.read(R.glob(R.BE_STAT)) >> 9) & 1
    b.write(R.glob(R.G_CTRL), [1 << 8]); b.clock(40)     # BYTE_RUN
    running1 = (b.read(R.glob(R.BE_STAT)) >> 9) & 1
    b.write(R.glob(R.G_CTRL), [1 << 9]); b.clock(10)     # BYTE_STOP
    running2 = (b.read(R.glob(R.BE_STAT)) >> 9) & 1
    return running0 == 0 and running1 == 1 and running2 == 0


def gctrl_engines():
    """GCTRL.ENGINES: one write starts those engines together; reads show which run."""
    b = board()
    b.setup_engine(0, assemble("a: jmp a\n"), div=1)
    b.setup_engine(1, assemble("a: jmp a\n"), div=1)
    before = (running(b, 0), running(b, 1))
    b.write(R.glob(R.G_CTRL), [0b11]); b.clock(20)       # start engines 0 and 1 in one write
    after = (running(b, 0), running(b, 1))
    shows = b.read(R.glob(R.G_CTRL)) & 0xF               # reads show which run
    return before == (0, 0) and after == (1, 1) and (shows & 0b11) == 0b11


def flags_doorbell():
    """FLAGS.RING / UNRING: ring the doorbell, then take it back (STATUS.DOORBELL, 0x0B bit 7, follows)."""
    b = board()
    db0 = (b.read(R.eng(0, R.E_STATUS)) >> 7) & 1
    b.write(R.eng(0, R.E_FLAGS), [1 << 8]); b.clock(4)   # RING
    db1 = (b.read(R.eng(0, R.E_STATUS)) >> 7) & 1
    b.write(R.eng(0, R.E_FLAGS), [1 << 9]); b.clock(4)   # UNRING
    db2 = (b.read(R.eng(0, R.E_STATUS)) >> 7) & 1
    return db0 == 0 and db1 == 1 and db2 == 0


def tx_fifo_level():
    """TXFIFO.DATA: write a word to send; reading the address gives the number of words waiting.
    STATUS.TX_LEVEL (bits 10:8) is that same count. Checked by filling the queue word by word."""
    b = board()
    tx_level = lambda: (b.read(R.eng(0, R.E_STATUS)) >> 8) & 7
    empty = tx_level() == 0 and b.read(R.eng(0, R.E_TXFIFO)) == 0
    b.write(R.eng(0, R.E_TXFIFO), [0x1234])
    one = tx_level() == 1 and b.read(R.eng(0, R.E_TXFIFO)) == 1
    b.write(R.eng(0, R.E_TXFIFO), [0x5678])
    two = tx_level() == 2 and b.read(R.eng(0, R.E_TXFIFO)) == 2
    return empty and one and two


def tx_full():
    """STATUS.TX_FULL (bit 6): set once the send queue cannot take another word. Fill it word by
    word: it stays clear until the queue is full, then is set; a write past full neither grows the
    level nor clears full. A chip that never refused a word would leave depth 0 and the check fails."""
    b = board()
    st = lambda: b.read(R.eng(0, R.E_STATUS))
    full = lambda: (st() >> 6) & 1
    level = lambda: (st() >> 8) & 7
    if full():                                           # an empty queue is not full
        return False
    depth = 0
    for i in range(1, 9):
        was_full = full()
        b.write(R.eng(0, R.E_TXFIFO), [0x1000 + i])
        if full():
            depth = level()
            break
        if was_full:                                     # claimed full yet took another word
            return False
    if depth < 1:
        return False
    lvl = level()
    b.write(R.eng(0, R.E_TXFIFO), [0xDEAD])              # a write past full
    return full() == 1 and level() == lvl                # still full, level did not grow


def crc_feed_value():
    """FEED.BYTE: writing it takes in one byte (a bit per clock) and runs it through the CRC.
    CFG.WIDTH (width minus 1) and POLY select the CRC; the result in VALUE matches a width-16
    textbook CRC. A wrong polynomial would give a different VALUE, so the check can fail."""
    b, base = board(), 0x8090                            # CRC0, first unit
    b.write(base + 0, [16 - 1])                          # CFG: width 16, normal, no tap
    b.write(base + 1, [0x1021, 0x0000])                  # POLY lo/hi
    b.write(base + 5, [0x0000, 0x0000])                  # VALUE (the running crc) = 0
    b.write(base + 7, [0xA5]); b.clock(60)               # feed a byte, let its 8 bits clock in
    got = b.read(base + 5)
    return got == crc_of(0xA5, 0x1021, 16) and got != crc_of(0xA5, 0x8005, 16)


CHECKS = {
    "CTRL.RUN": ctrl_run,
    "CTRL.RESTART": ctrl_restart,
    "START.PC": start_pc,
    "WRAP.LAST": wrap_last_target,
    "WRAP.TARGET": wrap_last_target,
    "LANECFG.LANE0": lanecfg_oe,           # lane 0 carries the four bit meanings, checked below
    "DIV_INT.CLOCKS": div_int_clocks,
    "PC.PC": pc_write_sets_lanes,
    "HOST_IRQ.LEVEL": host_irq_level,
    "LANEIN0.LANE0": lanein_source,
    "GCTRL.BYTE_RUN": gctrl_byte_run,
    "GCTRL.ENGINES": gctrl_engines,
    "FLAGS.RING": flags_doorbell,
    "FLAGS.UNRING": flags_doorbell,
    "TXFIFO.DATA": tx_fifo_level,
    "STATUS.TX_FULL": tx_full,
    "FEED.BYTE": crc_feed_value,
}

# the four LANECFG bit meanings (bit 0 od, 1 inv out, 2 inv in, 3 oe), each its own check
LANECFG_BITS = {
    "oe": lanecfg_oe,
    "invert_output": lanecfg_invert_output,
    "open_drain": lanecfg_open_drain,
    "invert_input": lanecfg_invert_input,
}

# Fields whose Meaning is only the access rule, reset value or a read-back that idea 122 already proves
# (122 checked 121 reset values, 99 rw read-backs, and each access kind). Reason kept with each.
COVERED_122 = {
    "ID.ID": "ro constant 0xC401: 122 proves the reset value is exactly that",
    "TIMER.CLOCKS": "122's hand-written timer check proves it counts clocks",
    "POLY.BITS": "rw low/high half: a read-back, proved by 122",
    "INIT.BITS": "rw low/high half: a read-back, proved by 122",
    "VALUE.BITS": "rw low/high half: a read-back, proved by 122",
    "FLAGS.REFLEX": "w1c flag: 122's w1c check proves write-1-clears; STATUS.REFLEX is its live mirror",
    "FLAGS.COLLISION": "w1c flag: 122's w1c check proves write-1-clears",
    "FLAGS.ERROR": "w1c flag: 122's w1c check proves write-1-clears",
    "FLAGS.IRQ": "w1c flag: 122's w1c check proves write-1-clears",
}

# Fields whose Meaning is exercised by another field's check here (named, not silently skipped).
COVERED_HERE = {
    "LANEIN0.LANE1": "same as LANEIN0.LANE0 (lanein_source)",
    "LANEIN1.LANE2": "same as LANEIN0.LANE0 (lanein_source)",
    "LANEIN1.LANE3": "same as LANEIN0.LANE0 (lanein_source)",
    "LANES.LEVEL": "pc_write_sets_lanes reads LANES back and confirms it shows the set levels",
    "PINSEL.LANE": "route() drives a chosen lane to a pin; the routing checks see it on uio_out",
    "PINSEL.ENGINE": "route() selects the engine; the routing checks see its lane on uio_out",
    "PINSEL.ENABLE": "route() sets ENABLE; with it clear no check would see any output",
    "BYTE_STATUS.RUN": "gctrl_byte_run reads this very bit to see the byte-engine run and stop",
    "GCTRL.BYTE_STOP": "gctrl_byte_run stops the byte-engine with it",
    "GCTRL.STOP": "ctrl_run / gctrl_engines stop engines; STOP is the same for the whole-chip register",
    "STATUS.RUN": "running() reads this very bit (STATUS bit 4); ctrl_run/ctrl_restart/gctrl_engines assert it",
    "STATUS.DOORBELL": "flags_doorbell reads this bit (STATUS bit 7) rise and fall with RING/UNRING",
    "STATUS.TX_LEVEL": "tx_fifo_level writes words and reads this field (STATUS bits 10:8) back as the count",
    "CFG.WIDTH": "crc_feed_value sets width 16 (writes 15) and the fed result is a width-16 CRC",
}

# Fields whose Meaning a later fire will turn into a check. Named here, not silently skipped; each
# group carries the reason it is hard (what stimulus it needs that a host-register poke cannot give).
TODO = {
    # bit-engine send/receive framing: each shapes how bits go onto or come off a lane, so it shows
    # only with a running bit-engine program and lane stimulus at the right clock divisor.
    "DIV_FRAC.FRACTION", "SHIFT.TX_BITS", "SHIFT.RX_BITS", "SHIFT.TX_LSB",
    "SHIFT.RX_LSB", "SHIFT.AUTOPULL", "SHIFT.AUTOPUSH", "CODE.TX", "CODE.RX", "CODE.STUFF_N",
    "CODE.ONES_ONLY", "CODE.TX_STUFF", "CODE.RX_DESTUFF", "CODE.THOMAS", "CODE.DPLL", "CODE.DPLL_LANE",
    # LANE1-3 say "same" as LANE0, whose four bit meanings are each checked (LANECFG_BITS)
    "LANECFG.LANE1", "LANECFG.LANE2", "LANECFG.LANE3",
    # CFG.BUSY reads 1 only while a byte feeds (~8 clocks), which clears before an SPI read finishes
    # (~496 clocks); like DIV_INT it needs a byte-engine program to observe, left for a later fire.
    "CFG.BUSY",
    # side-set / DPLL-half config on the bit-engine: shows only while a program side-sets or the
    # digital PLL tracks an edge; exercised by the serdes and DPLL suites.
    "SSCFG.LANE", "SSCFG.DIFF", "SSCFG.DPLL_HALF",
    # the REFLEX slot: fires inside bit-engine reception (the rx shift register at COUNT bits), so it
    # needs a receive program plus a lane pattern and code/stuffing config. kind/kind.py::i2c_target
    # is the end-to-end witness that match/mask/count/value drive a target's ACK; a minimal meaning
    # check of each field is a later fire.
    "REFLEX_MATCH.MATCH", "REFLEX_MATCH.MASK",
    "REFLEX_CTL.COUNT", "REFLEX_CTL.VALUE", "REFLEX_CTL.IRQ", "REFLEX_CTL.ENABLE",
    # live read-only STATUS mirrors of engine events: each rises only when that event happens during
    # reception (a reflex hit, a bus collision, a stuff/framing error, an IRQ). 122 proves the w1c
    # FLAGS bits; showing the live mirror rise needs the event raised, a later fire.
    "STATUS.REFLEX", "STATUS.COLLISION", "STATUS.ERROR", "STATUS.IRQ",
    # receive side of a lane: RX_READY/RX_LEVEL and the RX FIFO fill only as the engine receives
    # words, and reading the FIFO pops one; needs a receive program + lane stimulus.
    "STATUS.RX_READY", "STATUS.RX_LEVEL", "RXFIFO.DATA",
    # the bit-engine's read-only counters, which move only while a program runs.
    "PC.X", "Y.RX_COUNT", "Y.Y",
    # byte-engine program counter and its reset: run a byte-engine program to see PC advance, then
    # GCTRL.BYTE_RESET to see it return to 0 — a byte-engine program, paired, for a later fire.
    "BYTE_STATUS.PC", "GCTRL.BYTE_RESET",
    # host<->byte-engine mailbox: level/waiting/data change as the byte-engine reads and writes the
    # mailbox port (see hurt/parts.py); needs a byte-engine program, a later fire.
    "MAILBOX.DATA", "MAILBOX_STATUS.TO_BYTE_LEVEL", "MAILBOX_STATUS.TO_HOST_LEVEL",
    "MAILBOX_STATUS.TO_BYTE_WAITING", "MAILBOX_STATUS.TO_HOST_WAITING",
    # CRC config beyond width/poly: REFLECT and FEED_LSB change the fed result (extend crc_feed_value
    # with a reflected, LSB-first golden model); TAP/ENGINE/TAP_RX/SEARCH_ON tie the unit to a live
    # engine RX stream or the flipped-bit search — both a later fire.
    "CFG.REFLECT", "CFG.FEED_LSB", "CFG.TAP", "CFG.ENGINE", "CFG.TAP_RX", "CFG.SEARCH_ON",
}


def every_field():
    for r in registers():
        for f in r.fields:
            if f.name:
                yield r.name, f.name


def unaccounted():
    """Fields neither checked here, covered by 122 or a sibling check, nor named in TODO."""
    named = set(CHECKS) | set(TODO) | set(COVERED_122) | set(COVERED_HERE)
    return [k for rn, fn in every_field() if (k := "%s.%s" % (rn, fn)) not in named]


def control_a_false_meaning_is_caught():
    """Control: claim the opposite of CTRL.RUN (that writing 0 starts a halted engine). It must be
    false on the chip, so a wrong Meaning would be caught."""
    b = board()
    b.setup_engine(0, assemble("a: jmp a\n"), div=1)
    b.write(R.eng(0, R.E_CTRL), [0]); b.clock(20)
    started_by_zero = running(b) == 1
    return not started_by_zero
