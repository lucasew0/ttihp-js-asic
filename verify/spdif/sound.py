"""A microphone at one end, an optical cable at the other: the chip as a sound converter, without a computer.

Engine 1 is the master of an ordinary I2S converter or digital microphone: it makes the bit clock and the word select, and takes 16 bits of
each side. Engine 0 is the S/PDIF line, one bit of the queue for each half-cell. Both run from the same divider, one exactly twice as fast as the
other, so what comes in and what goes out can never drift apart. The byte-engine turns samples into the line code as they come.

It has 625 clocks for a sample at 48 kHz. What makes that easy:
- a table of 256 words holds the sixteen half-cells of every byte, written for a line that was low before. If it was high, the word is turned over;
- a subframe has an even number of ones, so the line is low again after each. The preambles are constants, and the last half-cell
  is always low: cutting it to 0 *is* the parity bit, nobody has to count.

A block has 192 frames. Its first begins with the preamble B, all others with M, and its 192 status bits say: consumer, PCM, copying
allowed, left or right, the sampling rate, 16 bits."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board, R  # isort: skip     (also finds the firmware that belongs to the chip)
from braavos import byteasm
from braavos.bitasm import assemble as basm
from design import CHIP, TOP

OUT, BCLK, WS, SD = 0, 1, 2, 0                                  # uio0, uio1, uio2, ui0
TICKS = {32_000: 1875, 44_100: 1361, 48_000: 1250}              # half a half-cell, in 256ths of a clock of 60 MHz; 44.1 kHz becomes 44.085
CODE = {32_000: 3, 44_100: 0, 48_000: 2}

LINE = """
.wrap_target
        out l0 tsr
.wrap
"""
HALF = """
        set l1={ws} side 0      ; word select moves with the falling clock, one bit before the sample begins
        ld x 15
        nop side 1 [1]
in{ws}:    nop side 0 [1]
        in l2 side 1            ; the rising clock: a bit, highest first
        jmp x-- in{ws}
        nop side 0              ; fifteen more bits that nobody takes
        ld y 13
        nop side 1 [1]
no{ws}:    nop side 0 [1]
        nop side 1
        jmp y-- no{ws}
"""
MICROPHONE = ".wrap_target\n" + HALF.format(ws=0) + HALF.format(ws=1) + ".wrap\n"

PROGRAM = """
        b start
LINK:   .word 0
FRAME:  .word 0                 ; 0 to 191
LEFT:   .word 0                 ; status bits still to come
RIGHT:  .word 0
REST:   .word 2                 ; that many silent samples first: the head start of the queue
ONES:   .word 0xFFFF
B:      .word 0xE8CC            ; preamble and four empty bits
M:      .word 0xE2CC
W:      .word 0xE4CC
LOW:    .word {left}            ; the status: bits 0 to 15, 16 to 31, 32 to 47, the rest is 0
        .word {leftrate}
        .word {bits}
start:  ldi r5, 1
        shli r5, 8              ; where the table begins
frame:  ld r2, [r0+FRAME]
        mov r1, r2
        andi r1, 15
        bne same                ; every 16 frames the next word of the status
        mov r1, r2
        shri r1, 4
        ldi r3, 0
        cmpi r1, 3
        bcc none
        ld r3, [r1+LOW]
none:   st r3, [r0+LEFT]
        cmpi r1, 1
        bne both
        ldi r1, 0x30            ; channel 2 instead of 1
        xor r3, r1
both:   st r3, [r0+RIGHT]
same:   ld r6, [r0+M]
        cmpi r2, 0
        bne notb
        ld r6, [r0+B]
notb:   addi r2, r2, 1
        cmpi r2, 192
        bne inside
        ldi r2, 0
inside: st r2, [r0+FRAME]
        ld r4, [r0+LEFT]
        call half
        shri r4, 1
        st r4, [r0+LEFT]
        ld r6, [r0+W]
        ld r4, [r0+RIGHT]
        call half
        shri r4, 1
        st r4, [r0+RIGHT]
        b frame

half:   st r7, [r0+LINK]        ; r6 the first word, r4 bit 0 the status bit
        ldi r2, 0
        ld r1, [r0+REST]
        beq wait
        addi r1, r1, -1
        st r1, [r0+REST]
        b have
wait:   in r1, {status}
        andi r1, 32
        beq wait
        in r2, {sample}
have:   mov r1, r6
        call put
        mov r1, r2              ; bits 0 to 3
        shli r1, 12
        shri r1, 8
        or r1, r5
        ld r1, [r1]
        mov r6, r1
        call put
        mov r1, r2              ; bits 4 to 11
        shri r1, 4
        andi r1, 255
        or r1, r5
        ld r1, [r1]
        andi r6, 1              ; how the line stood
        beq low1
        ld r3, [r0+ONES]
        xor r1, r3
low1:   mov r6, r1
        call put
        mov r1, r4              ; bits 12 to 15, good, no user bit, status, parity
        andi r1, 1
        shli r1, 6
        shri r2, 12
        or r1, r2
        or r1, r5
        ld r1, [r1]
        andi r6, 1
        beq low2
        ld r3, [r0+ONES]
        xor r1, r3
low2:   shri r1, 1              ; the line ends low: that is the parity
        shli r1, 1
        call put
        ld r7, [r0+LINK]
        ret

put:    in r3, {queue}
        andi r3, 64
        bne put
        out r1, {send}
        ret
"""


def table():
    out = []
    for byte in range(256):
        word, level = 0, 0
        for i in range(8):
            for flip in (1, byte >> i & 1):
                level ^= flip
                word = word << 1 | level
        out.append(word)
    return out


def image(fs, text=PROGRAM):
    """-> the words of the memory"""
    text = text.format(left=0x0004, leftrate=0x0010 | CODE[fs] << 8, bits=0x0002,
                       status=R.eng(1, R.E_STATUS) & 255, sample=R.eng(1, R.E_RXFIFO) & 255, queue=R.E_STATUS, send=R.E_TXFIFO)
    words, _ = byteasm.assemble(text)
    assert len(words) <= 256, len(words)
    return words + [0] * (256 - len(words)) + table()


class Microphone:
    """An I2S converter as its data sheets describe it: looks at the word select when the clock rises, and after the next falling
    clock sends the sample that belongs to the new side, highest bit first, 24 bits, then zeros. `late`: ns from the falling clock to its data."""

    def __init__(s, sound, late=60.0):
        s.sound, s.late, s.ws, s.word, s.left, s.sent, s.rises, s.falls = sound, late, None, 0, 0, [], [], []

    def rise(s, ns, ws):
        s.rises.append(ns)
        if ws != s.ws:
            if s.ws is not None or ws == 0:
                v = s.sound(len(s.sent)) & 0xFFFFFF
                s.sent.append((ws, v))
                s.word, s.left = v, 24
            s.ws = ws

    def fall(s, ns):
        s.falls.append(ns)
        s.left -= 1
        return s.word >> s.left & 1 if s.left >= 0 else 0


class Converter:
    """The chip between a microphone and the cable"""

    def __init__(s, sound, fs=48_000, text=PROGRAM, line=LINE, microphone=MICROPHONE, late=60.0, tick=None):
        s.b = b = Board(CHIP, TOP, uio_in=0, ena=1)
        t = tick or TICKS[fs]
        b.setup_engine(0, basm(line), div=2 * t >> 8, frac=2 * t & 255, shift=R.shift_cfg(0, 0, False, False, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        b.setup_engine(1, basm(microphone), div=t >> 8, frac=t & 255, shift=R.shift_cfg(0, 0, False, False, False, True), sscfg=0,
                       lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}), lanein1=R.lane_in(R.ui(SD)))
        b.write(0, image(fs, text))
        for e in (0, 1):
            b.write(R.eng(e, R.E_PC), [0])                       # the lanes rest low
        for pin, e, lane in ((OUT, 0, 0), (BCLK, 1, 0), (WS, 1, 1)):
            b.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(e, lane)])
        s.mic, s.wire, s.todo, s.was = Microphone(sound, late), [(b.ns, 0)], [], 0
        b.every_clock.append(s.look)                             # the engines already run while the host ends its command
        b.write(R.glob(R.G_CTRL), [0x103])
        b.every_clock.pop()

    def look(s, sim):
        b = s.b
        while s.todo and s.todo[0][0] <= b.n:
            b.host.set_input(SD, s.todo.pop(0)[1])
        sim.ui_in = b.spi | b.ui
        pins, oe = sim.uio_out, sim.uio_oe
        v = pins >> OUT & 1 if oe >> OUT & 1 else None
        if v != s.wire[-1][1]:
            s.wire.append((b.ns, v))
        clock = pins >> BCLK & 1
        if clock != s.was:
            s.was = clock
            if clock:
                s.mic.rise(b.ns, pins >> WS & 1)
            else:
                s.todo.append((b.n + round(s.mic.late * .06), s.mic.fall(b.ns)))

    def run(s, us):
        b, sim = s.b, s.b.sim
        end = b.n + round(us * 60)
        s.look(sim)
        while b.n < end:
            b.n += sim.quiet(max(1, (min(end, s.todo[0][0]) if s.todo else end) - b.n))
            s.look(sim)
        return s
