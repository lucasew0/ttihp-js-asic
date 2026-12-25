"""BRAAVOS lab: register map, trace format and small helpers for the recorder, player and fault injector.

See docs/lab.md. A trace is a list of (delta_clocks, levels): the 8 channels take `levels`,
`delta_clocks` after the previous entry.
"""

from .regs import glob

TRACE_BASE, TRACE_WORDS = 0x0400, 1024

LAB = 0xC0
(L_CMD, L_CLEAR, _, L_POST, L_SEL, _, _, _, L_MA_LEV, L_MA_EDGE, L_MB_LEV, L_MB_EDGE,
 L_RSEQ, L_RSEQ_N, L_RSEQ_D) = range(LAB, LAB + 15)
L_FSEQ, L_FSEQ_N, L_FSEQ_D, L_FACT, L_FPINS, L_FWIDTH = range(LAB + 16, LAB + 22)
L_PADDR, L_PLEN, L_PPINS, L_POD, L_IRQEN = range(LAB + 24, LAB + 29)
L_STAT, L_WPTR, L_TRIG, L_LEVELS, L_FCOUNT = LAB, LAB + 1, LAB + 2, LAB + 3, LAB + 16

# L_CMD bits
REC, REC_STOP, LOAD, GO, PLAY_STOP, ARM, CLEAR, SOFT = (1 << i for i in range(8))
# L_STAT bits
(S_REC_DONE, S_PLAY_DONE, S_FAULT, S_LOST, _, S_RECORDING, S_TRIGGERED, S_WRAPPED, S_PLAY_ON, S_PLAY_RUN,
 S_FAULT_ON, S_FAULT_ARMED, S_TRIG_ARMED) = (1 << i for i in range(13))

# Channel sources beyond the pins of regs.py (uio 0-7, uo 8-13, ui 16-20)
SRC_ZERO, SRC_FAULT, SRC_PLAY = 14, 21, 22
def src_running(e): return 24 + e
def src_error(e): return 28 + e

# Events
EV_ALWAYS, EV_A, EV_B, EV_SOFT, EV_FAULT, EV_TRIG, EV_TIMER, EV_FAULT_END = range(8)
def ev_tx_bit(e): return 8 + e
def ev_tx_stuff(e): return 12 + e
def ev_rx_bit(e): return 16 + e
def ev_error(e): return 20 + e
def ev_collision(e): return 24 + e
def ev_reflex(e): return 28 + e

# Faults
NONE, LOW, HIGH, INVERT, RELEASE, HOLD, FLIP_BITS, BAD_STUFF = range(8)


def seq(after=EV_ALWAYS, count=0, of=EV_ALWAYS, delay=0, repeat=False, restart=False):
    """Three sequencer registers: after event `after`, `count` times event `of`, `delay` clocks, fire."""
    if count and after == of and restart:
        raise ValueError("restart on the counted event would never finish")
    return [after | (of << 5) | (int(repeat) << 10) | (int(restart) << 11), count, delay]


def match(levels=None, rise=(), fall=()):
    """Two matcher registers. levels: {channel: 0 or 1}; rise/fall: channels, any of them hits."""
    mask = sum(1 << c for c in (levels or {}))
    val = sum(1 << c for c, v in (levels or {}).items() if v)
    return [(mask << 8) | val, (sum(1 << c for c in rise) << 8) | sum(1 << c for c in fall)]


def channels(sources):
    s = list(sources) + [SRC_ZERO] * (8 - len(sources))
    return [s[i] | (s[i + 1] << 8) for i in range(0, 8, 2)]


def act(kind, engine=0, play=False):
    return kind | (engine << 3) | (int(play) << 5)


def decode(words, base=0):
    """Words in time order -> [(time, levels)], time counted from the first level word, plus the list
    index of each entry's word."""
    out, idx, t, gap = [], [], 0, 0
    for i, w in enumerate(words):
        d, low = w >> 8, w & 0xFF
        if d == 0:
            if low == 0:
                break
            gap += 255 * low
            continue
        t = 0 if not out else t + gap + d
        gap = 0
        out.append((t, low))
        idx.append(base + i)
    return out, idx


def encode(trace):
    """[(delta, levels)] -> words, the same ones the recorder writes."""
    words = []
    for delta, lev in trace:
        assert delta >= 1
        spans, d = divmod(delta - 1, 255)
        while spans > 255:
            words.append(255)
            spans -= 255
        if spans:
            words.append(spans)
        words.append(((d + 1) << 8) | lev)
    return words


def unroll(mem, wptr, wrapped):
    """Memory image -> words in time order and their addresses."""
    n = len(mem)
    order = [(wptr + i) % n for i in range(n)] if wrapped else list(range(wptr))
    return [mem[a] for a in order], order


def lab(reg):
    return glob(reg)
