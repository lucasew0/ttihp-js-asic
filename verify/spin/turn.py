"""The same wheel at full speed: the bit-engine keeps the position itself, and the host reads it whenever it likes.

One bit-engine follows the two wires from state to state, counts X down at every step forward and Y down at every step back.
Both are 8 bits wide and can be read while it runs, so Y - X is the position modulo 256. The byte-engine only
has to look more often than every 128 steps; it turns this into a signed 16-bit position in a word of memory (POS).

What `wheel.py` does otherwise: its byte-engine decodes every sample, which is right only from about 220 clocks a step on. It
hands every new position to the mailbox, which keeps the oldest four if the host is away. And it takes for granted that the
wheel stands at A = B = 0 at the start."""

import wheel
from wheel import CHIP, TOP, Board, R, bits, byts

POS = 1
FOLLOW = """
.wrap_target
s00:    jmp  pin l0 m10             ; A rose: a step back
        jmp  !pin l1 s00
        jmp  x-- s01                ; B rose: a step forward
        ld   x 255                  ; x-- stops at 0, so the way from 0 to 255 is taken by hand
s01:    jmp  !pin l1 m00
        jmp  !pin l0 s01
        jmp  x-- s11
        ld   x 255
s11:    jmp  !pin l0 m01
        jmp  pin l1 s11
        jmp  x-- s10
        ld   x 255
s10:    jmp  pin l1 m11
        jmp  pin l0 s10
        jmp  x-- s00
        ld   x 255
.wrap
m10:    jmp  y-- s10
        ld   y 255
        jmp  s10
m00:    jmp  y-- s00
        ld   y 255
        jmp  s00
m01:    jmp  y-- s01
        ld   y 255
        jmp  s01
m11:    jmp  y-- s11
        ld   y 255
        jmp  s11
"""
# r2 is the position, its low eight bits always agree with Y - X - r1; the way there is the short one.
# r1: what Y - X was at the start, when the engine had found out at which code the wheel stands.
WIDEN = f"""
        b    start
pos:    .word 0
start:  ldi  r5, 128
        ldi  r2, 0
        in   r3, {R.E_PC}
        in   r1, {R.E_YCNT}
        shri r3, 8
        shri r1, 8
        sub  r1, r3
loop:   in   r3, {R.E_PC}           ; X in bits 15 to 8
        in   r4, {R.E_YCNT}         ; Y in bits 15 to 8
        shri r3, 8
        shri r4, 8
        sub  r4, r3
        sub  r4, r1
        sub  r4, r2
        add  r4, r5
        andi r4, 255
        add  r2, r4
        sub  r2, r5
        st   r2, [r0+{POS}]
        b    loop
"""


class Wheel:
    def __init__(self, start=0, program=WIDEN):
        """`start`: the code A B at which the wheel stands"""
        self.b = b = Board(CHIP, TOP, uio_in=0, ena=1)
        self.code = start
        self.pins(start)
        b.setup_engine(0, bits(FOLLOW), 1, 0, 0, 0, lanein0=R.lane_in(R.ui(wheel.A_UI), R.ui(wheel.B_UI)))
        b.write(0, byts(program)[0])
        b.write(POS, [0])
        b.write(R.glob(R.G_CTRL), 0x101)
        b.clock(60)

    def pins(self, code):
        self.b.ui = self.b.ui & ~0b11 | (code >> 1) << wheel.A_UI | (code & 1) << wheel.B_UI

    def turn(self, steps):
        """steps: (+1 or -1, clocks until the next one)"""
        cycle = wheel.quad.CYCLE
        for d, clocks in steps:
            self.code = cycle[(cycle.index(self.code) + d) % 4]
            self.pins(self.code)
            self.b.clock(clocks)

    def position(self, wait=120):
        self.b.clock(wait)
        p = wheel._rd(self.b, POS)
        return p - 0x10000 if p >= 0x8000 else p
