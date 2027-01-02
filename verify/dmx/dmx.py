"""Idea 139, the chip firmware: a DMX512 (ANSI E1.11) stage-lighting transmitter, by program alone, at 60 MHz.

DMX512 is the controller line of theatre and club lighting: one wire carries up to 512 channels, 8 bits each, to a
chain of dimmers and fixtures. On the wire it is asynchronous serial at EXACTLY 250 kbit/s (4 us a bit), idle HIGH,
and every frame is a long BREAK (line low), a Mark-After-Break (high), then one async byte a slot -- START bit low,
8 data bits LSB first, 2 STOP bits high -- the first slot a START CODE (0x00 = standard dimmer data), then the channels.

The chip's bit-engine is made for exactly this: `out l0 tsr` puts one OSR bit on the lane and holds it one tick, and
the fractional divider makes a tick 240 clocks = 4.000 us at 60 MHz (0 ppm: 250 kHz divides 60 MHz exactly). So one
level a tick IS one DMX bit time. The byte-engine turns the channel table into the whole frame's levels once, into a
buffer (the lane idle-low meanwhile, which a receiver reads as a very long first break), then streams the buffer round
and round -- the frame repeats for ever, as a real DMX line does. No tight timing: a queue word is 16 ticks = 64 us.

This FIRST, SIMPLE version drives a handful of channels whose table and buffer sit in the low 32 words the signed
6-bit `[r0+off]` offset reaches (the same limit as the WS2812 driver, idea 137); reaching all 512 channels needs a
base register, a faithful follow-up. An independent receiver, dmxreceiver.py, reads the wire back and judges it in
nanoseconds against the spec, so a sender that took its bit time from the wrong clock is refused.

Sim only: an ideal two-level logic pin, no RS-485 line driver, no fixture. Credit: ANSI E1.11 (DMX512-A); the DMX512
packet structure as documented by Wikipedia, SparkFun and ETC.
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
BIT_NS = 4000.0                                                 # 250 kbit/s: 4 us a bit
TICK = round(CLOCK * BIT_NS / 1e9 * 256)                        # a bit in 256ths of a clock: 61440 = 240 clocks, 0 frac
BREAK_TICKS = 23                                                # ~92 us low (spec min 88 us)
MAB_TICKS = 3                                                   # ~12 us high (spec min 8 us)

LINE = """
.wrap_target
        out l0 tsr             ; one OSR bit -> the lane, one tick = one DMX bit time (4 us)
.wrap
"""

# A handful of channels, the start code first. A real rig would set these live; the judge expects exactly these.
START_CODE = 0x00
CHANNELS = [255, 0, 128, 64, 200, 16, 99, 1]
SLOTS = [START_CODE] + CHANNELS
NSLOTS = len(SLOTS)
NLEV = BREAK_TICKS + MAB_TICKS + NSLOTS * 11                    # levels in one frame (11 a slot: start+8+2 stop)
NWORDS = (NLEV + 15) // 16                                      # queue words, 16 levels each; last padded high

VARS = ("WIDX", "SLOTIDX", "BITLEFT", "CURBYTE", "CNT", "SIDX")
TABLE = "SLOTS:\n" + "\n".join(f"        .word {v}" for v in SLOTS)
BUFFER = "BUF:\n" + "\n".join(["        .word 0"] * NWORDS)
PROGRAM = "\n".join(["        b go", TABLE, *[f"{n}: .word 0" for n in VARS], BUFFER]) + f"""
go:     ldi r4, 0               ; r4 the word being built, r5 its free places (levels, MSB first)
        ldi r5, 16
        st r0, [r0+WIDX]

        ldi r1, {BREAK_TICKS}   ; BREAK: a long low
        st r1, [r0+CNT]
brk:    ldi r3, 0
        call emit
        ld r1, [r0+CNT]
        addi r1, r1, -1
        st r1, [r0+CNT]
        bne brk

        ldi r1, {MAB_TICKS}     ; MARK AFTER BREAK: high
        st r1, [r0+CNT]
mab:    ldi r3, 1
        call emit
        ld r1, [r0+CNT]
        addi r1, r1, -1
        st r1, [r0+CNT]
        bne mab

        st r0, [r0+SLOTIDX]     ; each slot: an async byte
slot:   ld r1, [r0+SLOTIDX]
        ld r1, [r1+SLOTS]
        st r1, [r0+CURBYTE]
        ldi r3, 0               ; START bit (low)
        call emit
        ldi r1, 8               ; 8 DATA bits, LSB first
        st r1, [r0+BITLEFT]
dbit:   ld r1, [r0+CURBYTE]
        andi r1, 1
        mov r3, r1
        call emit
        ld r1, [r0+CURBYTE]
        shri r1, 1
        st r1, [r0+CURBYTE]
        ld r1, [r0+BITLEFT]
        addi r1, r1, -1
        st r1, [r0+BITLEFT]
        bne dbit
        ldi r3, 1               ; 2 STOP bits (high)
        call emit
        ldi r3, 1
        call emit
        ld r1, [r0+SLOTIDX]
        addi r1, r1, 1
        st r1, [r0+SLOTIDX]
        cmpi r1, {NSLOTS}
        bne slot

pad:    cmpi r5, 16             ; flush the partial last word with highs (a legal mark before the next break)
        beq streamst
        ldi r3, 1
        call emit
        b pad

streamst:
        st r0, [r0+SIDX]        ; stream the frame round and round for ever
stream: ld r2, [r0+SIDX]
        cmpi r2, {NWORDS}
        bcs sendbuf             ; SIDX < NWORDS: more of the frame to send
        st r0, [r0+SIDX]        ; reached the end: loop back to the break
        b stream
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


class Dmx:
    """The chip driving a DMX512 line. `levels()` gives the pin sampled once per chip clock over the whole run."""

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
        """The pin sampled once per chip clock over the whole run (None -> 0, the idle low),
        padded with the last level out to the current sim time."""
        out, prev, t = [], 0, 0
        for ns, v in s.wire[1:]:
            n = round(ns * CLOCK / 1e9)
            out += [prev] * (n - t)
            t, prev = n, (0 if v is None else v)
        out += [prev] * (s.b.n - t)
        return out


if __name__ == "__main__":
    import dmxreceiver as D

    d = Dmx()
    us = (NLEV * 2 + 200) * BIT_NS / 1000.0                     # about two frames
    d.run(us)
    lev = d.levels()
    print("levels:", len(lev), "NLEV:", NLEV, "NWORDS:", NWORDS, "TICK:", TICK)
    frs = list(D.frames(lev))
    print("frames found:", len(frs))
    for fr in frs:
        print("  start code", fr[0], "channels", fr[1:])
