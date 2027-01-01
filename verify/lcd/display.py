"""The chip shows on an ordinary 16 x 2 character display (HD44780, 4-bit bus) what a device says on a wire, without a computer.

The byte-engine alone drives the six wires: a write to register 0x0F of a bit-engine sets its four lane levels. So the display
takes no bit-engine program, no queue and no tick. D4 to D7 are the lanes of engine 0 and RS and E two lanes of engine 1. An engine
whose lanes hold the display's wires can still listen, since a listener drives nothing. Here engine 0 does both.

The byte-engine keeps the pauses of the data sheet with room for the slowest display: 40 ms before the first word, 4.1 ms, 0.1 ms,
then 53 us after each character (37 us at 270 kHz, longer at 190 kHz) and 2.2 ms after clearing."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../meaning"), os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from check import board, route                                 # noqa: E402  (finds the package braavos, too)
from braavos import byteasm                                    # noqa: E402
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble                            # noqa: E402

RS, E, IN = 4, 5, 0                                             # uio4, uio5, and the device on ui0

PROGRAM = """
        b start
KEEP:   .word 0                 ; an address in brackets reaches word 31 at most
BACK:   .word 0
HOME:   .word 0
LOW:    .word 0
UP:     .word 0
HEAD:   .word RING              ; letters that wait: the next free place, and the first one not shown yet
TAIL:   .word RING
start:  ldi r5, 50              ; ---- start-up. 50 ms
wake:   li r1, MS
        call wait
        addi r5, r5, -1
        bne wake
        ldi r6, 0               ; RS = 0
        ldi r2, 3
        call nibble
        ldi r5, 5               ; more than 4.1 ms
kick:   li r1, MS
        call wait
        addi r5, r5, -1
        bne kick
        ldi r2, 3
        call nibble             ; and its own 53 us
        li r1, SHORT
        call wait
        ldi r2, 3
        call nibble
        ldi r2, 2               ; from here on 4 bits
        call nibble
        ldi r2, 0x28            ; two lines
        call byte
        ldi r2, 0x08            ; off
        call byte
        ldi r2, 0x01            ; clear
        call byte
        ldi r5, 3               ; more than 2.2 ms
empty:  li r1, MS
        call wait
        addi r5, r5, -1
        bne empty
        ldi r2, 0x06            ; to the right
        call byte
        ldi r2, 0x0C            ; on
        call byte
        ldi r4, 0               ; column
        ldi r5, 0x80            ; where the line begins

next:   ldi r1, 1               ; ---- a character of the device
        call wait
        ld r1, [r0+TAIL]
        ld r2, [r0+HEAD]
        sub r2, r1
        beq next
        ld r2, [r1]
        addi r1, r1, 1
        li r3, END
        sub r3, r1
        bne taken
        li r1, RING
taken:  st r1, [r0+TAIL]
        cmpi r2, 13
        beq next
        cmpi r2, 10
        bne show
        call other
        b next
show:   cmpi r4, 16
        bne fits
        st r2, [r0+KEEP]
        call other
        ld r2, [r0+KEEP]
fits:   ldi r6, 1
        call byte
        addi r4, r4, 1
        b next

other:  st r7, [r0+BACK]        ; ---- blanks to the end of this line, then the other one
blank:  cmpi r4, 16
        beq full
        ldi r6, 1
        ldi r2, 32
        call byte
        addi r4, r4, 1
        b blank
full:   ldi r1, 0x40
        xor r5, r1
        ldi r6, 0
        mov r2, r5
        call byte
        ldi r4, 0
        ld r7, [r0+BACK]
        ret

byte:   st r7, [r0+HOME]        ; ---- r2 as two nibbles, r6 = RS
        st r2, [r0+LOW]
        shri r2, 4
        call strobe
        ld r2, [r0+LOW]
        call strobe
        li r1, SHORT
        call wait
        ld r7, [r0+HOME]
        ret
nibble: st r7, [r0+HOME]
        call strobe
        li r1, SHORT
        call wait
        ld r7, [r0+HOME]
        ret
strobe: st r7, [r0+UP]
        out r6, CTRL_PINS       ; RS, E low
        out r2, DATA_PINS
        mov r3, r6
        addi r3, r3, 2
        nop
        out r3, CTRL_PINS       ; E high
        ldi r1, HIGH
        call wait
        out r6, CTRL_PINS       ; E low: the display takes it
        ldi r1, HIGH
        call wait
        ld r7, [r0+UP]
        ret
wait:   out r0, TIMER           ; ---- r1 clocks or a little more. Keeps r0, r4 to r7, and the letters that come meanwhile
poll:   in r2, STATUS
        andi r2, 0x20
        beq none
        in r2, RXFIFO
        ld r3, [r0+HEAD]
        st r2, [r3]
        addi r3, r3, 1
        li r2, END
        sub r2, r3
        bne store
        li r3, RING
store:  st r3, [r0+HEAD]
none:   in r2, TIMER
        sub r2, r1
        bcs poll
        ret
"""

NUMBERS = dict(MS=60000, SHORT=3200, HIGH=30, TIMER=0xB8, RING=0x100, END=0x200, DATA_PINS=R.E_PC, CTRL_PINS=0x20 + R.E_PC, STATUS=R.E_STATUS, RXFIFO=R.E_RXFIFO)

LISTEN = """
next:   wait fall l0 resync     ; a start bit, eight ticks a bit
        nop [7]
        nop [1]                 ; the first bit's middle is 12 ticks behind the edge
        ld y 7
bit:    in l0 [6]
        jmp y-- bit
.wrap
"""


def start(baud, b=None, text=PROGRAM, **change):
    """The chip with its programs, running. After this the host has nothing more to do"""
    b = b or board()
    b.ui = 1
    lanes = R.lane_cfg({i: {"oe"} for i in range(4)})
    div = round(60e6 / baud / 8 * 256)
    b.setup_engine(0, assemble(LISTEN), div=div >> 8, frac=div & 255, shift=R.shift_cfg(), lanecfg=lanes, lanein0=R.lane_in(R.ui(IN)))
    b.write(R.eng(1, R.E_LANECFG), [lanes])
    for e in (0, 1):
        b.write(R.eng(e, R.E_PC), [0])                          # all lanes low before they reach the pins
    for pin in range(6):
        route(b, pin, pin >> 2, pin & 3)
    b.write(0, byteasm.assemble(text, consts={**NUMBERS, **change})[0])
    b.write(R.glob(R.G_CTRL), [0x501])
    return b


def watch(b, edges, end):
    """Clock to `end`, with the device's line as in `edges` [(clock, level)]. Returns the changes of the six wires [(ns, rs, e, data)]"""
    s, out, last, edges = b.sim, [], None, list(edges)
    while b.n < end:
        while edges and edges[0][0] <= b.n:
            b.ui = edges.pop(0)[1]
        s.ui_in = b.spi | b.ui
        b.n += s.quiet(max(1, min(end, edges[0][0] if edges else end) - b.n))
        w = s.uio_out
        if w != last:
            last = w
            out.append((b.n * 50 / 3, w >> RS & 1, w >> E & 1, w & 15))
    return out


def uart(text, at, baud, gap=0):
    """What the device sends: [(clock, level)], eight bits, no parity, one stop bit. `gap`: bits of rest between characters"""
    out, t = [], at
    for c in text.encode("latin-1"):
        for k, v in enumerate([0] + [c >> i & 1 for i in range(8)] + [1]):
            out.append((round(t + k * 60e6 / baud), v))
        t += (10 + gap) * 60e6 / baud
    return out, round(t)
