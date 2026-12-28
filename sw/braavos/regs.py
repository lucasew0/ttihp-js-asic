"""BRAAVOS register map (host addresses). See docs/architecture.md section 7."""

SRAM_BASE = 0x0000
SRAM_B_BASE = 0x0200    # second memory, data only
BANK_BASE = 0x4000      # engine e's program store is at BANK_BASE + e*STORE_WORDS
STORE_WORDS = 32
CSR_BASE = 0x8000

# Bit-engine CSR offsets (engine e at CSR_BASE + e*0x20)
E_CTRL, E_START, E_WRAP, E_DIV_INT, E_DIV_FRAC, E_SHIFT, E_CODE, E_LANECFG = range(8)
E_LANEIN0, E_LANEIN1, E_SSCFG, E_STATUS, E_TXFIFO, E_RXFIFO, E_FLAGS, E_PC = range(8, 16)
E_REFLEX = 16           # slot s: +2s mask/match, +2s+1 control
E_YCNT, E_LANES = 24, 25

# E_SSCFG: side-set lane + these
SS_DIFF = 4             # OUT drives the neighbour lane (0 and 1, 2 and 3) with the opposite level
SS_DPLL_HALF = 8        # an edge restarts the tick with half a tick: one tick per sample, taken between edges
SS_GENTLE = 8 | 16      # half mode, but an edge moves the tick by a quarter of what it is off: for shaky edges. Needs
                        # FRAC_HALF_IN and E_DIV_INT of 15 at most
SS_GENTLER = 8 | 16 | 32    # by an eighth
MAX_DIV_HALF = 43690    # largest E_DIV_INT in half mode: one and a half ticks must fit in 16 bits

# E_DIV_FRAC: the fraction in bits 7:0, and
FRAC_HALF_IN = 1 << 13  # also read the pins on the falling clock edge


def check_divider(div, frac=0, sscfg=0):
    """Refuse the slow settings at which the 16-bit divider overflows and one tick lasts a single clock.

    Values as written to E_DIV_INT, E_DIV_FRAC and E_SSCFG. A program that writes these registers itself while
    its engine runs has to keep to the same rule."""
    if any(type(v) is not int or not 0 <= v <= 0xFFFF for v in (div, frac, sscfg)):
        raise ValueError("register values are whole numbers from 0 to 65535")     # a write would cut them to 16 bits
    if div == 0xFFFF and frac & 0xFF:
        raise ValueError("divider 65535 with a fraction overflows")
    if frac & FRAC_HALF_IN and div >= 32767:
        raise ValueError("HALF_IN needs a divider below 32767")
    if sscfg & SS_DPLL_HALF and div > MAX_DIV_HALF:
        raise ValueError("half mode needs a divider of at most 43690")
    if sscfg & 16 and not (sscfg & SS_DPLL_HALF and frac & FRAC_HALF_IN and div <= 15):
        raise ValueError("gentle clock recovery needs half mode, HALF_IN and a divider of at most 15")


# Global CSRs
G_CTRL, G_ID, G_PINSEL = 0x80, 0x81, 0x82
CRC0, CRC1 = 0x90, 0xA0
MBOX, MBOX_STAT, HOST_IRQ, BE_STAT, GUARD, TIMER, TWIN = 0xB0, 0xB1, 0xB2, 0xB3, 0xB4, 0xB8, 0xBA      # GUARD: one for each engine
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
