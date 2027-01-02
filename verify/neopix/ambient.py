"""The light behind a screen: a computer sends colours over an ordinary serial line, the chip drives the LED strip.

The computer speaks Adalight, the format of Adafruit's LEDstream that Hyperion, Prismatik and WLED know: "Ada", number of LEDs less one (high, low byte), their
XOR with 0x55, then red, green, blue of every LED. Nothing else is needed, no driver and no other processor.

Engine 0 reads the serial line. Engine 1 makes the bits for the LEDs out of plain data, 15 ticks of 5 clocks each:

    high 4 ticks (333 ns) | the bit, 4 ticks | low 7 ticks (583 ns)        so a 0 is 333 + 917 ns, a 1 is 667 + 583 ns

which is inside the data sheets of WS2812B, WS2812B-V5 and SK6812 at the same time (see strip.py). It looks whether there is a bit before it goes
high, so an empty queue leaves the wire low.

The byte-engine puts two words of twelve bits into the memory for each LED and starts the strip when a picture is complete and the strip has rested for
300 us. The next picture may come in while the last one still goes out: it does not overtake, since the strip is as quick as the serial line at 1 Mbaud. (With
200 LEDs and pictures without a pause the line may be 1 % fast; at 1.5 % one picture of 27 was torn.) A picture that comes too soon waits for the end
of the rest, unless the next one has begun by then; so the last one is always shown. Headers with a wrong check are skipped.

About 200 LEDs fit into the memory. A serial byte is not checked for its stop bit. A strip at 5 V wants a level shifter: the pin gives 3.3 V."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board, R  # isort: skip     (also finds the firmware that belongs to the chip)
from braavos import byteasm
from braavos.bitasm import assemble as basm
from design import CHIP, TOP

SERIAL, WIRE = 0, 0                                             # ui0, uio0
REST_US = 380                                                   # from the last word into the queue: up to 75 us are still to be sent

READ = """
.wrap_target
        wait fall l0 resync     ; two ticks a bit from here on
        ld x 7
        nop
b:      in l0
        jmp x-- b
.wrap
"""
LEDS = """
.wrap_target
        wait txavail
        set l0=1 [3]
        out l0 tsr [3]
        set l0=0 [6]
.wrap
"""
PROGRAM = """
        b start
CNT:    .word 0                 ; LEDs still to come
END:    .word 0                 ; where the picture ends
WAITS:  .word 0                 ; a picture waits for the strip
RESTED: .word 0
T0:     .word 0                 ; when the last word went into the queue
NEED:   .word {rest}
start:  ldi r4, 0               ; r4 to r6: words still to send
        ldi r6, 0
        in r1, {timer}
        st r1, [r0+T0]
        ldi r5, first           ; r5: what the next byte is
loop:   in r1, {status}
        andi r1, 32
        beq idle
        in r1, {byte}
        jr r5

idle:   mov r7, r4
        sub r7, r6
        beq still
        in r1, {queue}
        andi r1, 64
        bne loop
        ld r1, [r4]
        out r1, {send}
        addi r4, r4, 1
        in r1, {timer}
        st r1, [r0+T0]
        st r0, [r0+RESTED]
        b loop
still:  ld r1, [r0+RESTED]
        bne ready
        in r1, {timer}
        ld r7, [r0+T0]
        sub r1, r7
        ld r7, [r0+NEED]
        sub r1, r7
        bcs loop
        ldi r1, 1
        st r1, [r0+RESTED]
        b loop
ready:  ld r1, [r0+WAITS]
        beq loop
        st r0, [r0+WAITS]
        ldi r4, BUF
        ld r6, [r0+END]
        b loop

again:  ldi r5, first
first:  cmpi r1, 65             ; A
        bne loop
        ldi r5, second
        b loop
second: cmpi r1, 100            ; d
        bne again
        ldi r5, third
        b loop
third:  cmpi r1, 97             ; a
        bne again
        ldi r5, high
        b loop
high:   ldi r2, 0x55
        xor r2, r1
        shli r1, 8
        st r1, [r0+CNT]
        ldi r5, low
jloop:  b loop
low:    xor r2, r1
        ld r7, [r0+CNT]
        add r7, r1
        addi r7, r7, 1
        st r7, [r0+CNT]
        ldi r5, check
        b jloop
check:  cmpi r1, 0
        xor r2, r1
        bne again
        st r0, [r0+WAITS]
        ldi r3, BUF
        ldi r5, red
        b jloop
red:    mov r2, r1
        ldi r5, green
        b jloop
green:  shli r1, 4              ; green and half of red, lowest twelve bits
        mov r7, r2
        shri r7, 4
        or r1, r7
        shli r2, 8              ; the rest of red and blue
        ldi r5, blue
        mov r7, r3              ; the memory ends at 512: what is beyond isn't kept
        shri r7, 9
        bne jloop
        st r1, [r3]
        b jloop
blue:   or r1, r2
        mov r7, r3
        shri r7, 9
        bne full
        st r1, [r3+1]
        addi r3, r3, 2
full:   ldi r5, red
        ld r1, [r0+CNT]
        addi r1, r1, -1
        st r1, [r0+CNT]
        bne jloop
        ldi r5, first
        st r3, [r0+END]
        ldi r1, 1
        st r1, [r0+WAITS]
        b jloop
"""


def image(text=PROGRAM):
    """-> memory, how many LEDs fit"""
    consts = {"rest": REST_US * 60, "timer": R.TIMER & 255, "status": R.E_STATUS, "byte": R.E_RXFIFO, "queue": R.eng(1, R.E_STATUS) & 255, "send": R.eng(1, R.E_TXFIFO) & 255}
    text = text.format(**consts)
    n = len(byteasm.assemble(text + "\nBUF: .word 0")[0]) - 1
    n += n & 1
    words, _ = byteasm.assemble(text + f"\nBUF = {n}")
    return words + [0] * (512 - len(words)), (512 - n) // 2


def picture(leds):
    """What the computer sends for [(red, green, blue)]."""
    n = len(leds) - 1
    return b"Ada" + bytes([n >> 8, n & 255, n >> 8 ^ n & 255 ^ 0x55]) + bytes(c for led in leds for c in led)


def serial(data, baud, start=0, pause=lambda: 0):
    """-> [(ns, level)], ns at the end"""
    line, level, t = [], 1, start
    for byte in data:
        for k, v in enumerate([0] + [byte >> i & 1 for i in range(8)] + [1]):
            if v != level:
                line.append((t + k * 1e9 / baud, v))
                level = v
        t += 10e9 / baud + pause()
    return line, t


class Ambient:
    """The chip between a serial line and a strip. `wire` is what the strip gets: [(ns, level, None while nobody drives it)]"""

    def __init__(s, baud=1_000_000, text=PROGRAM, leds=LEDS, div=5, read=READ):
        s.b = b = Board(CHIP, TOP, uio_in=0, ena=1)
        b.ui = 1 << SERIAL
        half = round(60e6 * 256 / (2 * baud))
        b.setup_engine(0, basm(read), div=half >> 8, frac=half & 255, shift=R.shift_cfg(0, 8, False, True, False, True), lanein0=R.lane_in(R.ui(SERIAL)))
        b.setup_engine(1, basm(leds), div=div, shift=R.shift_cfg(12, 0, False, False, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        words, s.room = image(text)
        b.write(0, words)
        b.write(R.eng(1, R.E_PC), [0])                           # the wire rests low
        b.write(R.glob(R.G_PINSEL) + WIRE, [R.pinsel(1, 0)])
        b.write(R.glob(R.G_CTRL), [0x103])
        s.wire = []
        s.look()

    def look(s):
        v = s.b.sim.uio_out >> WIRE & 1 if s.b.sim.uio_oe >> WIRE & 1 else None
        if not s.wire or v != s.wire[-1][1]:
            s.wire.append((s.b.ns, v))

    def run(s, line, until):
        """line: [(ns from now, level)]"""
        b, sim, t0 = s.b, s.b.sim, s.b.n
        todo = [(t0 + round(t * .06), v) for t, v in line]
        end, k = t0 + round(until * .06), 0
        while b.n < end:
            while k < len(todo) and todo[k][0] <= b.n:
                b.host.set_input(SERIAL, todo[k][1])
                k += 1
            sim.ui_in = b.spi | b.ui
            b.n += sim.quiet(max(1, (min(end, todo[k][0]) if k < len(todo) else end) - b.n))
            s.look()
        return s
