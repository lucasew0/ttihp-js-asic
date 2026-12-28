"""A whole SPI sensor: single reads, runs of registers, and writes, with an answer that begins half a clock after the address.

The first byte is R/W, a bit for runs (not looked at), and six address bits; every further byte belongs to the next register. That is the
ADXL345 and many others. As in ../bet, the byte-engine hands over the answers of the four registers that are still possible when two address
bits are missing. For the bytes after the first it has time to wait. Three things have to agree in the memory for that, and a write
changes all three: the answers in turn (HIGH, LOW), and each register with the one behind it (PAIR)."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, CLOCK_NS, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

SCK, MOSI, CS, MISO = 0, 1, 2, 3        # lanes
IN, OUT = 0, 1                          # engines
HIGH, LOW, PAIR, MAY, SPREAD, CODE = 15, 31, 48, 113, 177, 193      # places in the SRAM; HIGH and LOW are within reach of [r+n]

# Words of 2, 4, 2, 8, 8, ... bits: R/W and run; four address bits; the last two; data. An interrupt when chip select goes high, wherever that is.
LISTEN = """
start:  clr rx
        wait low l2
        ld y 1
        ld x 1
        jmp low
.wrap_target
        ld x 7
low:    jmp pin l2 end
        jmp pin l0 low
high:   jmp pin l2 end
        jmp !pin l0 high
        in l1
        jmp x-- low
        push
        clr rx
        jmp y-- four
.wrap
four:   ld x 3
low4:   jmp pin l2 end
        jmp pin l0 low4
high4:  jmp pin l2 end
        jmp !pin l0 high4
        in l1
        jmp x-- low4
        push
        clr rx
        ld x 1
        jmp low
end:    irq
        jmp start
"""

# The byte-engine starts this program twice after each transaction. The first start empties the queue, the second one the shift register.
ANSWER = """
        pull
        pull
        pull
        pull
        wait low l2
        ld x 5
a:      wait rise l0
        jmp x-- a
        ld x 7
        wait rise l0
        jmp pin l1 two
        wait rise l0
        jmp pin l1 s1
        jmp s0
two:    wait rise l0
        jmp !pin l1 s2
s3:     out l2 tsr                      ; a lane without a pin: thrown away
s2:     out l2 tsr
s1:     out l2 tsr
s0:     wait low l0
        out l3 tsr
        wait rise l0
        jmp x-- s3
        pull block                      ; what is left of the four is thrown away
.wrap_target
        wait low l0                     ; the registers after the first
        out l3 tsr
        wait rise l0
.wrap
"""

SENSOR = f"""
RX     = {R.eng(IN, R.E_RXFIFO) & 0xFF}
STAT   = {R.eng(IN, R.E_STATUS) & 0xFF}
FLAG   = {R.eng(IN, R.E_FLAGS) & 0xFF}
TX     = {R.eng(OUT, R.E_TXFIFO) & 0xFF}
START  = {R.eng(OUT, R.E_CTRL) & 0xFF}
        ldi  r5, 15
idle:   waitev 0x41
        in   r6, RX
        waitev 0x41
        in   r1, RX
        ld   r3, [r1+HIGH]              ; the race: four registers, bit by bit in turn
        out  r3, TX
        ld   r3, [r1+LOW]
        out  r3, TX
        waitev 0x41
        in   r2, RX
        in   r3, FLAG
        andi r3, 8
        bne  end
        shli r1, 2
        add  r1, r2                     ; the register
        andi r6, 2
        beq  write
        li   r2, PAIR
        add  r1, r2
        ld   r3, [r1+1]
        out  r3, TX
        ld   r3, [r1+3]
        out  r3, TX
        addi r1, r1, 5
run:    waitev 0x41
        in   r3, RX
        in   r3, FLAG
        andi r3, 8
        bne  end
        waitev 0x41
        in   r3, RX
        in   r3, FLAG
        andi r3, 8
        bne  end
        ld   r3, [r1]
        out  r3, TX
        addi r1, r1, 2
        b    run

write:  waitev 0x41
        in   r3, STAT
        andi r3, 0x20
        beq  end
        in   r3, RX
        li   r2, MAY
        add  r2, r1
        ld   r2, [r2]
        cmpi r2, 0
        beq  next                       ; read only
        li   r2, PAIR
        add  r2, r1
        ld   r4, [r2-1]                 ; second half of the pair before
        shri r4, 8
        shli r4, 8
        or   r4, r3
        st   r4, [r2-1]
        ld   r4, [r2]                   ; first half of its own
        andi r4, 0xFF
        mov  r6, r3
        shli r6, 8
        or   r4, r6
        st   r4, [r2]
        mov  r4, r1                     ; one bit in four of two words
        andi r4, 3
        li   r6, 0x8888
        shr  r6, r4
        mov  r2, r1
        shri r2, 2
        mov  r5, r3
        shri r5, 4
        li   r7, SPREAD
        add  r5, r7
        ld   r5, [r5]
        shr  r5, r4
        ld   r7, [r2+HIGH]
        or   r7, r6
        xor  r7, r6
        or   r7, r5
        st   r7, [r2+HIGH]
        andi r3, 15
        li   r7, SPREAD
        add  r3, r7
        ld   r3, [r3]
        shr  r3, r4
        ld   r7, [r2+LOW]
        or   r7, r6
        xor  r7, r6
        or   r7, r3
        st   r7, [r2+LOW]
        ldi  r5, 15
next:   addi r1, r1, 1
        b    write

end:    out  r5, START
        out  r5, FLAG
        out  r5, START
left:   in   r3, STAT                   ; bytes that came in too fast
        andi r3, 0x20
        beq  idle
        in   r3, RX
        b    left
"""


def spread(v):
    return sum((v >> i & 1) << 4 * i + 3 for i in range(4))


def image(registers, writable):
    """The SRAM from HIGH on. Behind register 63 comes register 0."""
    assert len(registers) == 64
    r = list(registers) + list(registers[:3])
    turn = [[sum(spread(r[g + i] >> shift & 15) >> i for i in range(4)) for g in range(0, 64, 4)] for shift in (4, 0)]
    pair = [r[a] << 8 | r[a + 1] for a in range(65)]
    code, _ = basm(SENSOR, origin=CODE, consts=dict(HIGH=HIGH, LOW=LOW, PAIR=PAIR, MAY=MAY, SPREAD=SPREAD))
    before = r[63] << 8 | r[0]
    return turn[0] + turn[1] + [before] + pair[:65] + \
        [int(a in writable) for a in range(64)] + [spread(n) for n in range(16)] + code


def setup(b, registers, writable, mode=3, control=0x100):
    data = image(registers, writable)
    b.write(R.SRAM_BASE, basm(f"li r7, {CODE}\njr r7")[0])
    b.write(R.SRAM_BASE + HIGH, data)
    pins = dict(lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2), R.ui(4)))
    flip = {"inv_in"} if mode in (1, 2) else set()          # then data is taken on the rising edge in every mode
    b.setup_engine(IN, assemble(LISTEN), div=1, shift=R.shift_cfg(rx_lsb=False, autopull=False, autopush=False),
                   lanecfg=R.lane_cfg({SCK: flip}), **pins)
    b.setup_engine(OUT, assemble(ANSWER), div=1, shift=R.shift_cfg(tx_bits=16, tx_lsb=False, autopush=False),
                   lanecfg=R.lane_cfg({SCK: flip, MISO: {"oe"}}), **pins)
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(OUT, MISO))
    b.write(R.glob(R.G_CTRL), control | 1 << IN | 1 << OUT)
    b.clock(50)


def update(b, registers, first, values):
    """The host puts new measurements into the registers from `first` on, between two transactions. `registers` is its own copy."""
    registers[first:first + len(values)] = values
    data = image(registers, ())
    lo, hi = first // 4, (first + len(values) - 1) // 4
    for part in (0, 16):
        b.write(R.SRAM_BASE + HIGH + part + lo, data[part + lo:part + hi + 1])
    at = PAIR - 1 + first
    b.write(R.SRAM_BASE + at, data[at - HIGH:at - HIGH + len(values) + 1])


def sensor(registers, writable=(), mode=3, control=0x100):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = 1 << 2 | mode >> 1
    setup(b, registers, writable, mode, control)
    return b


def transfer(b, sent, period, rng, mode=3, setup=6.0, pause=1000.0, duty=.5, bits=None):
    """One transaction of whole bytes, or of `bits` bits, at any phase of the chip's clock. Returns the bytes after the first; a byte
    is None if one of its bits moved less than `setup` ns before the edge that takes it, or in the third of a bit after it."""
    n = 8 * len(sent) if bits is None else bits
    word = [v >> 7 - i & 1 for v in sent for i in range(8)]
    begin = b.ns + rng.uniform(0, CLOCK_NS)
    first = begin + max(period, 100.0)
    takes, end = [first + i * period for i in range(n)], first + (n - 1) * period + period * duty + 5
    idle, half = mode >> 1, mode & 1
    got, levels, i = [], [], 0
    while b.ns < end + pause:
        t = b.ns + CLOCK_NS
        phase = (t - first) / period + (1 - duty if half else 0)            # half: data is taken on the way back to idle
        active = 0 <= phase < n and phase % 1 < (1 - duty if half else duty)
        k = int((t - first + period * (1 - duty)) / period) if t > first else 0
        low = begin <= t < end
        b.ui = (idle ^ active) | (word[k] if low and k < n else rng.getrandbits(1)) << 1 | (not low) << 2
        b.clock()
        levels.append((b.ns, b.sim.uo_out & 1))
        while i < n and b.ns >= takes[i] + period / 3:
            seen = {v for s, v in levels if takes[i] - setup - CLOCK_NS < s <= takes[i] + period / 3}
            got.append(seen.pop() if len(seen) == 1 else None)
            i += 1
        while levels[0][0] < b.ns - period:
            levels.pop(0)
    out = [got[j:j + 8] for j in range(8, len(got) - 7, 8)]
    return [None if None in x else int("".join(map(str, x)), 2) for x in out]


def read(b, address, count, period, rng, **k):
    return transfer(b, [0x80 | (count > 1) << 6 | address] + [rng.getrandbits(8) for _ in range(count)], period, rng, **k)


def write(b, address, values, period, rng, **k):
    transfer(b, [(len(values) > 1) << 6 | address, *values], period, rng, **k)
