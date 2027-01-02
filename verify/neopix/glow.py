"""FIRST, SIMPLE VERSION of idea 137. It shows four fixed colours, sent once, and its bit times (417/833 ns) suit the
older WS2812B only -- not the WS2812B-V5 (a 0 high must be <=380 ns) nor the SK6812 (a 1 high must be <=750 ns).
ambient.py is the faithful version: a computer sends live colours over a serial line (Adalight) and the chip drives a
whole strip of up to ~200 LEDs, with bit times inside all three data sheets at once; strip.py is the strict receiver
that knows the three data sheets (neopixel.py here is the lenient first judge, WS2812B windows only, and its levels()
reads an undriven pin as low). Kept as the simple demonstration that the bit-engine makes a WS2812 line.

The chip drives a WS2812 / NeoPixel addressable-LED strip, by program alone, on its own 60 MHz. No chip change.

WS2812B -- the "NeoPixel" -- is the single most common addressable RGB LED: one data wire, a chain of LEDs,
each eating its own 24 bits (GREEN, RED, BLUE, 8 bits each, MSB first) and passing the rest on. There is no clock --
every bit is 1.25 us and carries its value in how long the wire stays HIGH: a 0 is a short high (~0.4 us) then low,
a 1 a long high (~0.8 us) then low. A gap of more than ~50 us low latches the colours and starts the next frame.

The chip's bit-engine is made for exactly this. One instruction, `out l0 tsr`, puts one OSR bit on the lane and holds
it for one tick; with the fractional divider a tick is 25 clocks = 0.4167 us, so THREE ticks make one 1.25 us bit.
Each data bit becomes three levels -- high, then the data bit, then low -- so a 0 is high for one tick (0.417 us, in
the datasheet's 0.25-0.55 us window for a 0's high) and a 1 is high for two ticks (0.833 us, in the 0.65-0.95 us
window for a 1's high), both inside spec at the true clock (the 129/133 "wrong clock" trap is guarded: neopixel.py
judges in nanoseconds). Autopull refills the lane from the queue every 16 ticks, so the wire is a seamless burst.

The byte-engine turns the pixels into that level stream once, into a buffer (the lane idle meanwhile, which the strip
reads as the latch), 72 levels a pixel (3 bytes x 8 bits x 3 levels). Then it streams the buffer into the queue and,
when the pixels are sent, pushes zeros for ever -- the wire stays low, the >50 us latch that shows the frame. A real
strip would light up; here an independent receiver, neopixel.py, reads the wire back.

Sim only: an ideal two-level pin, no level shifter to 5 V, no LED. WS2812B latch >50 us (newer -V5 parts want ~280 us).
Credit: the WS2812B datasheet (Worldsemi) and cpldcpu's WS2812 timing analysis.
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

CLOCK = 60_000_000
BIT_NS = 1250.0                                                 # 800 kHz: 1.25 us a bit
TICK = round(CLOCK * BIT_NS / 3 / 1e9 * 256)                    # a third of a bit in 256ths of a clock: 6400 = 25 clocks

LINE = """
.wrap_target
        out l0 tsr             ; one OSR bit -> the lane, one tick = a third of a WS2812 bit
.wrap
"""

# Four pixels, GREEN / RED / BLUE each 0..255 (what a real strip would show; the judge knows to expect these).
PIXELS = [(0x00, 0xFF, 0x00),   # red
          (0x00, 0x00, 0xFF),   # blue
          (0x80, 0x40, 0x20),   # a dim warm white
          (0xFF, 0xFF, 0xFF)]   # white
BYTES = [c for px in PIXELS for c in px]                        # G,R,B,G,R,B,... MSB first on the wire
NBYTES = len(BYTES)
NLEV = NBYTES * 8 * 3                                           # three levels a bit
NWORDS = (NLEV + 15) // 16                                      # queue words (16 levels each), last one zero-padded

VARS = ("WIDX", "BYTEIDX", "BITLEFT", "CURBYTE", "SIDX")
TABLE = "PIX:\n" + "\n".join(f"        .word {v}" for v in BYTES)
BUFFER = "BUF:\n" + "\n".join(["        .word 0"] * NWORDS)
PROGRAM = "\n".join(["        b go", TABLE, *[f"{n}: .word 0" for n in VARS], BUFFER]) + f"""
go:     ldi r4, 0               ; r4 the word being built, r5 its free places (levels, MSB first)
        ldi r5, 16
        st r0, [r0+WIDX]
        st r0, [r0+BYTEIDX]

outer:  ld r1, [r0+BYTEIDX]     ; one strip byte -> 8 bits -> 24 levels
        ld r1, [r1+PIX]
        st r1, [r0+CURBYTE]
        ldi r1, 8
        st r1, [r0+BITLEFT]
inner:  ldi r3, 1               ; high third (always 1)
        call emit
        ld r1, [r0+CURBYTE]     ; middle third = the data bit (MSB first)
        shri r1, 7
        andi r1, 1
        mov r3, r1
        call emit
        ldi r3, 0               ; low third (always 0)
        call emit
        ld r1, [r0+CURBYTE]     ; shift to the next bit
        shli r1, 1
        andi r1, 255
        st r1, [r0+CURBYTE]
        ld r1, [r0+BITLEFT]
        addi r1, r1, -1
        st r1, [r0+BITLEFT]
        bne inner
        ld r1, [r0+BYTEIDX]
        addi r1, r1, 1
        st r1, [r0+BYTEIDX]
        cmpi r1, {NBYTES}
        bne outer

        st r0, [r0+SIDX]        ; stream the buffer once, then push zeros for ever (the >50 us latch)
stream: ld r2, [r0+SIDX]
        cmpi r2, {NWORDS}
        bcs sendbuf             ; SIDX < NWORDS: more buffer to send
        ldi r1, 0
        b push
sendbuf:ld r1, [r2+BUF]
        addi r2, r2, 1
        st r2, [r0+SIDX]
push:   in r3, {R.E_STATUS}
        andi r3, 64             ; wait while the queue is full
        bne push
        out r1, {R.E_TXFIFO}
        b stream

emit:   shli r4, 1              ; append the level in r3 to the word, MSB first; store it when 16 are in
        or r4, r3
        addi r5, r5, -1
        bne eret
        ld r1, [r0+WIDX]
        st r4, [r1+BUF]
        addi r1, r1, 1
        st r1, [r0+WIDX]
        ldi r4, 0
        ldi r5, 16
eret:   ret
"""


def firmware(change=None):
    text = PROGRAM
    if change:
        assert text.count(change[0]) == 1, change
        text = text.replace(*change)
    return byteasm.assemble(text)


class Glow:
    """The chip driving a WS2812 strip. `wire` is [(ns, level)] of the pin; `levels()` samples it per chip clock."""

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
        b.write(R.glob(R.G_CTRL), [0x101])                      # byte-engine (0x100) + bit-engine 0 (0x1)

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
        """The pin sampled once per chip clock over the whole run (None -> 0, the idle low).
        Padded with the last level out to the current sim time, so a trailing latch (a long low with no
        further transition to mark its end) is represented."""
        out, prev, t = [], 0, 0
        for ns, v in s.wire[1:]:
            n = round(ns * CLOCK / 1e9)
            out += [prev] * (n - t)
            t, prev = n, (0 if v is None else v)
        out += [prev] * (s.b.n - t)
        return out
