"""A remote control with four buttons, by program alone, on the chip's own 60 MHz: the NEC code on a real 38 kHz carrier.

Engine 0 makes the carrier and the silence alike. One bit is one period of the carrier: a 1 is a flash of a third of it, a 0 is none.
So a burst always begins and ends with a whole flash, and the pin is driven at every moment, low in the pauses.
The byte-engine writes the message as such bits, 38 to a millisecond, and has no moment to keep: the queue holds 1.7 ms.
A turn is 4104 bits, 108 ms: the message, or if the button is still held NEC's short repeat (9 ms, 2.25 ms, a burst), then silence.
Engine 1 reads the buttons (to ground, with pull-ups) at ui0 to ui3 when it is started."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board                                     # noqa: E402  (also finds the firmware that belongs to the chip)
from design import CHIP, TOP                                   # noqa: E402

from braavos import byteasm                                    # noqa: E402
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble as basm                    # noqa: E402

CLOCK, CARRIER = 60_000_000, 38_000
TICK = round(CLOCK * 256 / CARRIER / 24)                       # a period is 24 ticks; 256ths of a clock
FLASHES = """
.wrap_target
        out l0 tsr [7]          ; 8 ticks of light, or not
        set l0=0 [7]            ; 16 ticks dark; without a next word it stays so
        nop [7]
.wrap
"""
BUTTONS = """
        in l0
        in l1
        in l2
        in l3
        push
        halt
"""
LOOK, APART = 400, 200                                         # periods before the end of a turn: the looks at the buttons
TURN = 4104                                                     # periods from one message to the next, 108 ms
LEAD, WAIT, AGAIN, BURST, ZERO, ONE = 342, 171, 86, 21, 22, 64  # 9 ms, 4.5 ms, 2.25 ms, 562.5 us, 562.5 us, 1687.5 us

NAMES = ("KEY", "LOOK1", "LOOK2", "BITS", "LEFT", "LINK")     # KEY: the button that is being sent, 1 to 4, or 0
PROGRAM = "\n".join(["        b go", "KEYS:", *["        .word 0"] * 8, *[f"{n}: .word 0" for n in NAMES]]) + f"""
go:     ldi r4, 0               ; r4, r5: the word that is being filled, and its free places
        ldi r5, 16
idle:   call pause              ; a button counts if it is down twice, 4 ms apart
        call read
        st r2, [r0+KEY]
        cmpi r2, 0
        beq idle
        call pause
        call read
        ld r1, [r0+KEY]
        sub r1, r2
        bne idle
send:   li r6, {TURN}            ; r6: what is left of this turn
        li r2, {LEAD}
        call light
        ldi r2, {WAIT}
        call dark
        ld r1, [r0+KEY]
        add r1, r1
        ld r1, [r1+KEYS_2]      ; the address
        call sixteen
        ld r1, [r0+KEY]
        add r1, r1
        ld r1, [r1+KEYS_1]      ; the command, and turned over in the second byte
        ldi r2, 255
        xor r2, r1
        shli r2, 8
        or r1, r2
        call sixteen
        b end
again:  li r6, {TURN}            ; still held: the short repeat
        li r2, {LEAD}
        call light
        ldi r2, {AGAIN}
        call dark
end:    ldi r2, {BURST}
        call light
        mov r2, r6              ; silence, with two looks at the buttons before it is over
        li r1, {LOOK + APART}
        sub r2, r1
        call dark
        call read
        st r2, [r0+LOOK1]
        ldi r2, {APART}
        call dark
        call read
        st r2, [r0+LOOK2]
        mov r2, r6
        call dark
        ld r1, [r0+KEY]         ; let go only if both looks say so
        ld r2, [r0+LOOK1]
        ld r3, [r0+LOOK2]
        sub r2, r1
        beq again
        sub r1, r3
        beq again
        cmpi r3, 0
        beq flush
        ld r2, [r0+LOOK1]       ; another one, if both say so
        sub r2, r3
        bne flush
        st r3, [r0+KEY]
        b send
flush:  cmpi r5, 16             ; a word only leaves when it is full
        beq idle
        ldi r2, 1
        call dark
        b flush

sixteen: st r7, [r0+LINK]       ; the bits of r1, the lowest first
        ldi r2, 16
s1:     st r2, [r0+LEFT]
        st r1, [r0+BITS]
        ldi r2, {BURST}
        call light
        ldi r2, {ZERO}
        ld r1, [r0+BITS]
        andi r1, 1
        beq s2
        ldi r2, {ONE}
s2:     call dark
        ld r1, [r0+BITS]
        shri r1, 1
        ld r2, [r0+LEFT]
        addi r2, r2, -1
        bne s1
        ld r7, [r0+LINK]
        ret

light:  ldi r3, 1               ; r2 periods with a flash
        b more
dark:   ldi r3, 0               ; r2 periods without
more:   shli r4, 1
        or r4, r3
        addi r5, r5, -1
        bne m2
full:   in r1, {R.E_STATUS}     ; wait for room in the queue
        andi r1, 64
        bne full
        out r4, {R.E_TXFIFO}
        ldi r5, 16
m2:     addi r6, r6, -1
        addi r2, r2, -1
        bne more
        ret

read:   ldi r2, 3               ; engine 1 looks at the buttons -> r2: the first that is down, 1 to 4, or 0
        out r2, {0x20 + R.E_CTRL}
r1:     in r1, {0x20 + R.E_STATUS}
        andi r1, 32
        beq r1
        in r1, {0x20 + R.E_RXFIFO}
        ldi r2, 0
        andi r1, 15
        beq r3
r2:     addi r2, r2, 1
        mov r3, r1
        shri r1, 1
        andi r3, 1
        beq r2
r3:     ret

pause:  ldi r3, 8               ; 4 ms
p1:     out r0, {R.TIMER}
p2:     in r1, {R.TIMER}
        shri r1, 15
        beq p2
        addi r3, r3, -1
        bne p1
        ret
"""


def firmware(change=None):
    """`change`: (old, new), a planted mistake"""
    text = PROGRAM
    if change:
        assert text.count(change[0]) == 1, change
        text = text.replace(*change)
    first = byteasm.assemble(text, consts=dict(KEYS_1=0, KEYS_2=0))[1]["KEYS"]
    return byteasm.assemble(text, consts=dict(KEYS_1=first - 1, KEYS_2=first - 2))


def address(low, high=None):
    """one byte, then the chip sends it turned over as well; or two, as NEC's extended code has it"""
    return low | (low ^ 255 if high is None else high) << 8


class Handset:
    """The chip on a bench with four buttons. `keys`: (address, command) of each. What the pin does is in `wire`: [(ns, level or None if nobody drives it)]"""

    def __init__(s, keys, change=None, flashes=None, tick=TICK, pin=0):
        s.b = b = Board(CHIP, TOP, ena=1)
        s.pin, s.wire = pin, [(0.0, None)]
        b.ui = 15
        b.setup_engine(0, basm(flashes or FLASHES), div=tick >> 8, frac=tick & 255, shift=R.shift_cfg(16, 0, False, False, True, False), lanecfg=R.lane_cfg({0: {"oe"}}))
        up = {"inv_in"}                                         # a button that is down reads 1
        b.setup_engine(1, basm(BUTTONS), div=1, shift=R.shift_cfg(0, 4, False, True, False, False), lanecfg=R.lane_cfg({n: up for n in range(4)}),
                       lanein0=R.lane_in(16, 17), lanein1=R.lane_in(18, 19))
        words, s.at = firmware(change)
        b.write(0, words)
        b.write(s.at["KEYS"], [w for a, c in keys for w in (a, c)])
        b.write(R.eng(0, R.E_PC), [0])                          # the lane rests low before the pin sees it
        b.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(0, 0)])
        s.look()
        b.write(R.glob(R.G_CTRL), [0x101])

    def look(s):
        v = (s.b.sim.uio_out >> s.pin & 1) if s.b.sim.uio_oe >> s.pin & 1 else None
        if v != s.wire[-1][1]:
            s.wire.append((s.b.ns, v))

    def run(s, ms, down=()):
        """that long with these buttons (0 to 3) down"""
        sim, end = s.b.sim, s.b.n + round(ms * CLOCK / 1000)
        s.b.ui = 15 & ~sum(1 << k for k in down)
        sim.ui_in = s.b.spi | s.b.ui
        while s.b.n < end:
            s.b.n += sim.quiet(end - s.b.n)
            s.look()
        return s.wire
