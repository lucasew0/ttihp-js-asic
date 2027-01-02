"""ADAT Lightpipe sender, 48 kHz.

The host works out the levels of the wire once, as a ring of memory, and the chip repeats the ring for ever:
feeder channel 0 carries the words to engine 0, and engine 0 shifts out one bit per tick of 4 + 226/256 clocks, which is
60 MHz / 12.288 MHz exactly. Nothing is left to the host after `start`.

The ring holds the table twice, because a table with an odd number of 1 bits comes back upside down (NRZI). The feeder's rings
are 2^n words long, and a table of three rows is 768 bits: it goes in words of 12 bits instead of 16, and 2 x 768 bits are 128 words."""

from braavos import regs as R
from braavos.bitasm import assemble

PINS = {"OPT": "uo0"}

PROGRAM = """
.wrap_target
        out l0 tsr              ; one cell, the next word comes by autopull
.wrap
"""

DIV, FRACTION = 4, 226          # 60 / 12.288 = 4.8828125 = 4 + 226/256
HALF_OUT = 1 << 8               # DIV_FRAC bit 8: edges on half clocks
FEEDER0 = R.glob(0xC0)
ENDLESS, RUN = 1 << 3, 1 << 7

state = {"user": 0, "rows": [[0] * 8]}


def frame(user, row):
    """The 256 bits of a frame, the first one first"""
    bits = [0] * 10 + [1] + [user >> i & 1 for i in (3, 2, 1, 0)] + [1]
    for sample in row:
        for shift in range(20, -1, -4):
            bits += [sample >> (shift + i) & 1 for i in (3, 2, 1, 0)] + [1]
    return bits


def ring(user, rows):
    """(words, bits in a word): the levels of the table sent twice, from low on. The lane is inverted, so 1 is dark"""
    level, levels = 0, []
    for bit in [b for row in rows for b in frame(user, row)] * 2:
        level ^= bit
        levels.append(level)
    size = 12 if len(rows) == 3 else 16
    words = [sum((1 - v) << i for i, v in enumerate(levels[k:k + size])) for k in range(0, len(levels), size)]
    return words, size


def shift(size):
    return R.shift_cfg(tx_bits=size & 15, tx_lsb=True, autopull=True, autopush=False)


def load(host):
    state.update(user=0, rows=[[0] * 8])
    p = assemble(PROGRAM)
    host.write(R.BANK_BASE, p.words)
    # START, WRAP, DIV_INT, DIV_FRAC, SHIFT, CODE, LANECFG. The lane's level after reset is 1, which inverted is low
    host.write(R.eng(0, R.E_START), [p.start, p.wrap_target << 8 | p.wrap, DIV, FRACTION | HALF_OUT, shift(16), 0,
                                     R.lane_cfg({0: {"oe", "inv_out"}})])
    host.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))


def do(host, command, *args):
    if command == "set_user":
        state["user"] = args[0]
    elif command == "set_table":
        state["rows"] = [list(row) for row in args[0]]
    elif command == "start":
        words, size = ring(state["user"], state["rows"])
        host.write(R.SRAM_BASE, words)
        host.write(R.eng(0, R.E_SHIFT), shift(size))
        host.write(FEEDER0 + 1, 0)                                                  # ADDR
        host.write(FEEDER0, ENDLESS | (len(words).bit_length() - 2) << 4 | RUN)     # a ring of 2^(n+1) words, to engine 0
        host.write(R.glob(R.G_CTRL), 1)                                             # the queue is full by now
