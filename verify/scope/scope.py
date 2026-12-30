"""The chip as an oscilloscope: what an ordinary input pin can't see, it learns by moving the level at which it sees.

Pin SLOW gives pulses, a resistor and a capacitor make a steady voltage of them. Two more resistors mix it with the wire's voltage, and pin SENSE looks at the
mixture. The higher the steady voltage, the lower the wire's voltage at which SENSE changes. For each of 47 steps of it the chip waits for the wire's edge
and then looks 64 times. Rows below each other are a picture of the curve. 16 curves lie on top of each other: a point can have been seen always, never or
sometimes, as on an oscilloscope with an eye diagram.

Engine 1 waits for the edge and looks, engine 3 makes the pulses, the byte-engine moves the level and keeps the picture. Engine 0 is
needed only once, when the chip measures its own parts, and engine 2 not at all."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, *(os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach"))]

from design import CHIP, TOP  # noqa: E402  (first: it sets the paths)
from lib.board import CLOCK_NS, Board, R  # noqa: E402

from braavos.bitasm import assemble as bitasm  # noqa: E402
from braavos.byteasm import assemble as byteasm  # noqa: E402

LOOK, SENSE, SLOW = 0, 1, 7
STEPS, TURN = 47, 192                   # steps of the level, clocks of one pulse of SLOW
TIMES = 16                              # curves on top of each other

PULSES = """
.wrap_target
        set  l0=1
        ld   x 0
up:     jmp  x-- up
        set  l0=0
        ld   x 0
down:   jmp  x-- down
.wrap
"""
CURVE = """
        {edge}
.wrap_target
        in   l0
.wrap
"""
OWN = {"low": "set l0=0\n", "high": "set l0=1\n", "both": "set l0=1\nld x 255\na: jmp x-- a\nset l0=0\nld x 255\nb: jmp x-- b\n"}
# (not `wait rise`: that compares with the last level the engine has seen, before it was stopped, and may see an edge that is long over)
# The level before the edge must be seen twice, 8 clocks or more apart: a noisy edge the other way can look like one
EDGES = dict(rise="wait low l1 [{n}]\nwait low l1\nwait high l1", fall="wait high l1 [{n}]\nwait high l1\nwait low l1", free="nop")

FIRMWARE = """
        b    main
EDGE:   .word 1                         ; 0 when no edge came for 65 ms
DOWN:   .word 0                         ; 1: from the highest step to the lowest
SETTLE: .word {settle}                      ; 8 clocks each
LEFT:   .word 0
SEEN:   .word 0
main:   ldi  r5, 0
        ld   r2, [r0+SETTLE]            ; the first step is a long way
        shli r2, 2
        b    set
step:   ld   r2, [r0+SETTLE]
set:    mov  r3, r5
        ld   r1, [r0+DOWN]
        cmpi r1, 0
        beq  up
        ldi  r3, {last}
        sub  r3, r5
up:     mov  r4, r3                     ; r4: the step
        shli r3, 2
        li   r1, {ldx}
        add  r1, r3
        li   r6, {store}
        st   r1, [r6+1]
        li   r1, {ldx}+{rest}
        sub  r1, r3
        st   r1, [r6+4]
settle: addi r2, r2, -1
        bne  settle
        shli r4, 2
        li   r6, MAP
        add  r6, r4                     ; r6: the four words of this step that were seen at least once, 192 further those seen always
        ldi  r7, 192
        add  r7, r6
        ldi  r4, 4
        ldi  r1, 0
        addi r2, r1, -1
clear:  st   r1, [r6]
        st   r2, [r7]
        addi r6, r6, 1
        addi r7, r7, 1
        addi r4, r4, -1
        bne  clear
        ldi  r1, {times}
        st   r1, [r0+LEFT]
again:  addi r6, r6, -4
        addi r7, r7, -4
        ldi  r1, 1
        out  r1, CTRL1
        ldi  r2, 0
wait:   in   r1, STATUS1                ; until four words are there
        shri r1, 13
        bne  full
        addi r2, r2, 1
        bne  wait
        st   r0, [r0+EDGE]
        halt
full:   out  r0, CTRL1
        ldi  r4, 4
word:   in   r1, RX1
        ld   r2, [r6]
        or   r2, r1
        st   r2, [r6]
        ld   r2, [r7]
        and  r2, r1
        st   r2, [r7]
        addi r6, r6, 1
        addi r7, r7, 1
        addi r4, r4, -1
        bne  word
flush:  in   r1, STATUS1                ; a fifth word may have been on its way
        andi r1, 0x20
        beq  clean
        in   r1, RX1
        b    flush
clean:  ld   r1, [r0+LEFT]
        addi r1, r1, -1
        st   r1, [r0+LEFT]
        bne  again
        addi r5, r5, 1
        cmpi r5, {steps}
        bne  step
        halt
"""
MAP = 128


def image(settle=1350):
    pulses = bitasm(PULSES).words
    text = FIRMWARE.format(settle=settle, last=STEPS - 1, steps=STEPS, times=TIMES, ldx=pulses[1], rest=TURN - 6, store=R.BANK_BASE + 3 * R.STORE_WORDS)
    text = text.replace(f"{pulses[1]}+{TURN - 6}", str(pulses[1] + TURN - 6))
    code, names = byteasm(text, origin=0, consts=dict(MAP=MAP, CTRL1=R.eng(1, 0) & 255, STATUS1=R.eng(1, R.E_STATUS) & 255, RX1=R.eng(1, R.E_RXFIFO) & 255))
    assert len(code) <= MAP
    return code, names


class Picture:
    """Which of the 64 moments were seen above the level, step by step: [at least once], [always] as bits, the first moment is bit 0"""

    def __init__(self, once, always, tick):
        self.once, self.always, self.tick = once, always, tick          # tick: ns between two looks

    def __str__(self):
        return "\n".join("".join(".-#"[(a >> i & 1) + (b >> i & 1)] for i in range(64)) for a, b in zip(self.once, self.always))


class Scope(Board):
    def __init__(self, wire, chip=CHIP, settle=1350):
        super().__init__(chip, TOP, uio_in=0, ena=1)
        self.w = wire
        self.code, self.names = image(settle)
        self.write(R.glob(R.G_CTRL), 0x210)
        self.write(0, self.code)
        self.setup_engine(3, bitasm(PULSES), div=1, lanecfg=R.lane_cfg({0: {"oe"}}))
        self.write(R.eng(3, R.E_PC), [0])
        self.write(R.glob(R.G_PINSEL + SLOW), [R.pinsel(3, 0)])
        self.write(R.eng(3, 0), [1])

    def run(self, clocks):
        self.w.run(self.sim, clocks, self.n * CLOCK_NS, LOOK, SENSE, SLOW)
        self.n += clocks

    def curve(self, edge="rise", div=1, down=False, chip=None):
        """-> Picture, or None if there was no edge. `chip`: what the chip itself does with the wire, see OWN (engine 0)"""
        self.write(R.glob(R.G_PINSEL + LOOK), [R.pinsel(0, 0) if chip else 0])
        self.write(R.eng(0, 0), [0])
        if chip:
            self.setup_engine(0, bitasm(OWN[chip]), div=1, lanecfg=R.lane_cfg({0: {"oe"}}))
            self.write(R.eng(0, R.E_PC), [0])
            self.write(R.eng(0, 0), [1])
        self.write(R.glob(R.G_CTRL), 0x200)
        self.write(R.glob(R.G_CTRL), 0x400)              # from the beginning
        self.write(R.eng(1, 0), [0])
        self.setup_engine(1, bitasm(CURVE.format(edge=EDGES[edge].format(n=min(7, 7 // div)))), div=div, shift=R.shift_cfg(rx_bits=0, rx_lsb=True),
                          lanein0=R.lane_in(R.uio(SENSE), R.uio(LOOK)))
        self.write(R.eng(1, R.E_PC), [0])
        self.write(self.names["EDGE"], [1, int(down)])
        self.write(R.glob(R.G_CTRL), 0x100)
        self.sim.ui_in = self.spi
        while True:
            self.run(20000)
            if not self.read(R.glob(R.BE_STAT)) >> 9 & 1:
                break
        if not self.read(self.names["EDGE"]):
            return None
        words = self.read(MAP, 192 + 4 * STEPS)
        rows = [sum(words[k * 4 + j] << 16 * j for j in range(4)) for k in range(48 + STEPS)]
        return Picture(rows[:STEPS], rows[48:], div * CLOCK_NS)
