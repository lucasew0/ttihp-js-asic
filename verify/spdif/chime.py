"""FIRST, SIMPLE VERSION of idea 135. It plays a buffer of four frames in a loop: this is right biphase-mark code, but
not yet a whole S/PDIF signal -- a block start (preamble B) must come once in 192 frames, not every fourth, and the
192 channel-status bits between two of them must say what is on the line. sound.py is the faithful version (a
microphone in, the optical cable out, true 192-frame blocks with real channel status); receiver.py is the strict
receiver that refuses this looping buffer. Kept as the simple demonstration of the line code.

The chip as an S/PDIF transmitter, by program alone, on its own 60 MHz. No chip change.

Engine 0 is the line: one instruction, `out l0 tsr`, puts one OSR bit on the lane and holds it for one half-cell, and
the fractional divider makes that half-cell exactly the biphase rate (fs * 128; 6.144 MHz at 48 kHz, 4.096 MHz at
32 kHz). With autopull it takes a fresh 16-bit word from the queue every 16 half-cells, so the pin is a seamless
biphase-mark stream.

The byte-engine can't weave biphase bits fast enough to feed a four-word queue in real time, so it does the weaving
once. At start -- the lane idle, which a receiver skips -- it builds the whole repeating waveform into a buffer: for
each subframe an 8-cell preamble (matched to the running level), then 28 data slots (a 24-bit audio field with a 16-bit
sample in its top, then V, U, C and an even-parity bit), each slot two half-cells by the biphase-mark rule (a boundary
transition always, a mid-cell transition for a 1). The even-parity bit leaves the running level the same at every
subframe boundary, so the buffer loops with no seam. Then it streams the buffer round and round into the queue with a
tight loop that easily keeps pace. Channel A then B make a frame; the first subframe carries preamble B (block +
channel A), the rest M (channel A) and W (channel B). The audio is a fixed table, so the test knows what to expect.
V=U=C=0 here; richer channel status is left for later. Sim only: an ideal two-level pin.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board                                     # noqa: E402
from design import CHIP, TOP                                    # noqa: E402

from braavos import byteasm                                     # noqa: E402
from braavos import regs as R                                   # noqa: E402
from braavos.bitasm import assemble as basm                     # noqa: E402

CLOCK, FS = 60_000_000, 48_000
TICK = round(CLOCK * 256 / (FS * 128))                          # a half-cell in 256ths of a clock: 2500 at 48 kHz

LINE = """
.wrap_target
        out l0 tsr             ; one OSR bit -> the lane, one tick = one half-cell
.wrap
"""

# A small loop of samples the chip sends on both channels, so the judge knows what to expect.
AUDIO_A = [0x0000, 0x4000, -0x4000 & 0xFFFF, 0x1234]
AUDIO_B = [0xFFFF, 0x2468, 0xDCBA, 0x1357]
FRAMES = len(AUDIO_A)
WORDS = FRAMES * 8                                             # 8 queue words a frame (two subframes x 64 half-cells)

PRE_B, PRE_M, PRE_W = 0xE8, 0xE2, 0xE4                         # 11101000, 11100010, 11100100 (first half-cell = bit 7)

VARS = ("LVL", "IDX", "FIRST", "CNT", "WIDX", "LINK", "BITS", "LEFT", "PAR", "TMP")
TABLE = "\n".join([f"A_{i}: .word {v}" for i, v in enumerate(AUDIO_A)] + [f"B_{i}: .word {v}" for i, v in enumerate(AUDIO_B)])
BUFFER = "BUF:\n" + "\n".join(["        .word 0"] * WORDS)
PROGRAM = "\n".join(["        b go", TABLE, *[f"{n}: .word 0" for n in VARS], BUFFER]) + f"""
go:     ldi r4, 0               ; r4 the word being built, r5 its free places (half-cells, MSB first)
        ldi r5, 16
        st r0, [r0+WIDX]        ; where the next built word goes in BUF
        st r0, [r0+LVL]
        st r0, [r0+IDX]
        ldi r1, 1
        st r1, [r0+FIRST]
        ldi r1, {FRAMES}        ; build this many frames into BUF, the lane idle meanwhile
        st r1, [r0+CNT]

build:  ld r1, [r0+FIRST]       ; channel A: preamble B on the very first subframe, else M
        cmpi r1, 0
        beq useM
        st r0, [r0+FIRST]
        ldi r2, {PRE_B}
        b preA
useM:   ldi r2, {PRE_M}
preA:   call pre
        ld r1, [r0+IDX]         ; sample A at A_0 + IDX
        ld r1, [r1+A_0]
        call body
        ldi r2, {PRE_W}         ; channel B: preamble W
        call pre
        ld r1, [r0+IDX]
        ld r1, [r1+B_0]
        call body
        ld r1, [r0+IDX]         ; next sample
        addi r1, r1, 1
        st r1, [r0+IDX]
        ld r1, [r0+CNT]
        addi r1, r1, -1
        st r1, [r0+CNT]
        bne build

        st r0, [r0+WIDX]        ; stream BUF round and round into the queue
stream: ld r2, [r0+WIDX]
        ld r1, [r2+BUF]
swait:  in r3, {R.E_STATUS}
        andi r3, 64
        bne swait
        out r1, {R.E_TXFIFO}
        addi r2, r2, 1
        cmpi r2, {WORDS}
        bne sk
        ldi r2, 0
sk:     st r2, [r0+WIDX]
        b stream

pre:    st r7, [r0+LINK]        ; r2 = 8 preamble half-cells, MSB first; invert them if the running level is 1
        ld r1, [r0+LVL]
        cmpi r1, 0
        beq p0
        ldi r1, 255
        xor r2, r1
        andi r2, 255
p0:     ldi r6, 8               ; counter in r6 (emit keeps r2, r3, r6)
p1:     mov r3, r2
        shri r3, 7
        andi r3, 1              ; r3 = the top half-cell
        st r3, [r0+LVL]         ; the running level is the half-cell just sent
        call emit
        shli r2, 1
        andi r2, 255
        addi r6, r6, -1
        bne p1
        ld r7, [r0+LINK]
        ret

body:   st r7, [r0+LINK]        ; r1 = 16-bit sample; lay down slots 4..31
        st r1, [r0+BITS]
        st r0, [r0+PAR]
        ldi r3, 8               ; slots 4..11: aux, eight zero bits
        st r3, [r0+LEFT]
b0:     ldi r1, 0
        call databit
        ld r3, [r0+LEFT]
        addi r3, r3, -1
        st r3, [r0+LEFT]
        bne b0
        ldi r3, 16              ; slots 12..27: the 16-bit sample, LSB first (its MSB ends in slot 27)
        st r3, [r0+LEFT]
b1:     ld r1, [r0+BITS]
        call databit            ; databit takes bit 0 of r1
        ld r1, [r0+BITS]
        shri r1, 1
        st r1, [r0+BITS]
        ld r3, [r0+LEFT]
        addi r3, r3, -1
        st r3, [r0+LEFT]
        bne b1
        ldi r1, 0               ; slot 28 V
        call databit
        ldi r1, 0               ; slot 29 U
        call databit
        ldi r1, 0               ; slot 30 C
        call databit
        ld r1, [r0+PAR]         ; slot 31 P: the even-parity bit over slots 4..31
        call databit
        ld r7, [r0+LINK]
        ret

databit: st r7, [r0+TMP]        ; bit 0 of r1 = the data bit; two half-cells by the biphase-mark rule, parity updated
        andi r1, 1
        mov r6, r1              ; keep the bit across the emits (emit keeps r6)
        ld r2, [r0+PAR]         ; parity ^= bit
        xor r2, r1
        andi r2, 1
        st r2, [r0+PAR]
        ld r3, [r0+LVL]         ; first half-cell: always a boundary transition
        ldi r2, 1
        xor r3, r2
        andi r3, 1
        call emit               ; emits r3
        xor r3, r6              ; second half-cell: transition again for a 1
        andi r3, 1
        st r3, [r0+LVL]         ; the running level is the last half-cell
        call emit
        ld r7, [r0+TMP]
        ret

emit:   shli r4, 1              ; append the half-cell in r3 to the word, MSB first; store it when 16 are in
        or r4, r3
        addi r5, r5, -1
        bne eret
        ld r1, [r0+WIDX]
        st r4, [r1+BUF]
        addi r1, r1, 1
        st r1, [r0+WIDX]
        ldi r5, 16
eret:   ret
"""


def firmware(change=None):
    text = PROGRAM
    if change:
        assert text.count(change[0]) == 1, change
        text = text.replace(*change)
    return byteasm.assemble(text)


class Chime:
    """The chip transmitting S/PDIF. `wire` is [(ns, level)] of the pin; `levels()` samples it per chip clock."""

    def __init__(s, change=None, line=None, tick=TICK, pin=0):
        s.b = b = Board(CHIP, TOP, ena=1)
        s.pin, s.wire = pin, [(0.0, None)]
        b.setup_engine(0, basm(line or LINE), div=tick >> 8, frac=tick & 255,
                       shift=R.shift_cfg(16, 0, False, False, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        words, s.at = firmware(change)
        b.write(0, words)
        b.write(R.eng(0, R.E_PC), [0])                          # the lane rests low before the pin sees it
        b.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(0, 0)])
        s.look()
        b.write(R.glob(R.G_CTRL), [0x101])                      # start the byte-engine (0x100) and bit-engine 0 (0x1)

    def look(s):
        v = (s.b.sim.uio_out >> s.pin & 1) if s.b.sim.uio_oe >> s.pin & 1 else None
        if v != s.wire[-1][1]:
            s.wire.append((s.b.ns, v))

    def run(s, us):
        sim, end = s.b.sim, s.b.n + round(us * CLOCK / 1_000_000)
        while s.b.n < end:
            s.b.n += sim.quiet(end - s.b.n)
            s.look()
        return s.wire

    def levels(s):
        """The pin sampled once per chip clock over the whole run, for spdif.decode (None -> 0, the idle low)."""
        out, prev, t = [], 0, 0
        for ns, v in s.wire[1:]:
            n = round(ns * CLOCK / 1e9)
            out += [prev] * (n - t)
            t, prev = n, (0 if v is None else v)
        return out
