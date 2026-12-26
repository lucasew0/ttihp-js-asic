"""BRAAVOS register map (host addresses). See docs/architecture.md section 7."""

SRAM_BASE = 0x0000
BANK_BASE = 0x4000      # engine e's program store is at BANK_BASE + e*STORE_WORDS
STORE_WORDS = 32
CSR_BASE = 0x8000

# Bit-engine CSR offsets (engine e at CSR_BASE + e*0x20)
E_CTRL, E_START, E_WRAP, E_DIV_INT, E_DIV_FRAC, E_SHIFT, E_CODE, E_LANECFG = range(8)
E_LANEIN0, E_LANEIN1, E_SSCFG, E_STATUS, E_TXFIFO, E_RXFIFO, E_FLAGS, E_PC = range(8, 16)
E_REFLEX = 16           # slot s: +2s mask/match, +2s+1 control
E_YCNT, E_LANES, E_TRAP, E_TLIM, E_CFG2, E_ELAPSED = range(24, 30)

# E_SSCFG: side-set lane + these
SS_DIFF = 4             # OUT drives the neighbour lane (0 and 1, 2 and 3) with the opposite level
SS_DPLL_HALF = 8        # an edge restarts the tick with half a tick: one tick per sample, taken between edges
SS_PACE_RISE, SS_PACE_FALL, SS_PACE_BOTH = 16, 32, 48   # the ticks are edges of lane CODE[13:12], not the divider's
MAX_DIV_HALF = 43690    # largest E_DIV_INT in half mode: one and a half ticks must fit in 16 bits

# Global CSRs
G_CTRL, G_ID, G_PINSEL = 0x80, 0x81, 0x82
CRC0, CRC1 = 0x90, 0xA0
MBOX, MBOX_STAT, HOST_IRQ, BE_STAT, TIMER = 0xB0, 0xB1, 0xB2, 0xB3, 0xB8
SIGNALS, CELL = 0xB9, 0xE0  # cell n: CELL + 2n table, CELL + 2n + 1 inputs
CHIP_ID = 0xC401

# Pin numbers for the crossbar
def uio(i): return i
def uo(i): return 8 + i
def ui(i): return 16 + i          # input sources only

# Lane input sources: uio 0-7, uo loopback 8-13, ui 16-20
LOOP_UO = uo


def eng(e, off):
    return CSR_BASE + e * 0x20 + off


def glob(off):
    return CSR_BASE + off


def shift_cfg(tx_bits=8, rx_bits=8, tx_lsb=True, rx_lsb=True, autopull=True, autopush=True):
    return ((tx_bits & 15) | ((rx_bits & 15) << 4) | (int(tx_lsb) << 8) | (int(rx_lsb) << 9)
            | (int(autopull) << 10) | (int(autopush) << 11))


def code_cfg(tx="raw", rx="raw", stuff_n=5, ones_only=False, tx_stuff=False, rx_destuff=False,
             manchester_thomas=False, dpll=False, dpll_lane=0):
    c = {"raw": 0, "nrzi": 1, "manchester": 2}
    return (c[tx] | (c[rx] << 2) | (((stuff_n - 1) & 7) << 4) | (int(ones_only) << 7)
            | (int(tx_stuff) << 8) | (int(rx_destuff) << 9) | (int(manchester_thomas) << 10)
            | (int(dpll) << 11) | ((dpll_lane & 3) << 12))


def lane_cfg(lanes):
    """lanes: dict lane -> set of flags {'od', 'inv_out', 'inv_in', 'oe'}"""
    v = 0
    for l, flags in lanes.items():
        n = (1 if "od" in flags else 0) | (2 if "inv_out" in flags else 0) \
            | (4 if "inv_in" in flags else 0) | (8 if "oe" in flags else 0)
        v |= n << (4 * l)
    return v


def lane_in(sel0=0, sel1=0):
    return (sel0 & 31) | ((sel1 & 31) << 8)


def pinsel(engine, lane):
    return 0x10 | (engine << 2) | lane


def reflex(count, mask, match, value, irq=False):
    return [(mask << 8) | match, (count & 31) | (int(value) << 5) | (int(irq) << 6) | 0x80]


def cell(n): return 21 + n        # logic cell outputs and signal flags as input sources
def sig(n): return 25 + n


def pin_cell(n):
    """Pin select value: drive the pin from logic cell n."""
    return 0x30 | n


def trap_cfg(target, lane=None, timeout=False, signal=None):
    return ((target & 63) | (0 if lane is None else 0x100 | lane << 6) | (int(timeout) << 9)
            | (0 if signal is None else 0x1000 | signal << 10))


def cfg2(unit=1, mark_on_wait=False, free=False, long=False):
    """unit: clocks per time step (1, 16, 256) or "tick". long: up to 64 words, the neighbour stays halted."""
    return {1: 0, 16: 1, 256: 2, "tick": 3}[unit] | (int(mark_on_wait) << 2) | (int(free) << 3) | (int(long) << 4)


def cell_words(fn, a, b, delay="a"):
    """Table and input words for one cell. fn(a, b, before, out) with `before` = input `delay` a clock ago."""
    table = 0
    for i in range(16):
        if fn(i & 1, (i >> 1) & 1, (i >> 2) & 1, i >> 3):
            table |= 1 << i
    return [table, a | (b << 5) | (int(delay == "b") << 10)]
