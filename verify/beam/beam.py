"""An oscilloscope with a monitor, and no computer: the chip draws the shape of a live signal on any old VGA screen.

It joins scope/ (ordinary pins that see voltages) with screen/ (a picture made while the beam runs). The four parts of scope/copper.py are at SENSE, LOOK and
SLOW; the monitor hangs on uio as usual (Tiny VGA Pmod). 64 points wide, 47 levels high.

  engine 3     makes the pulses that keep the monitor in step
  engine 0     shifts out the points of 432 lines
  engine 1     waits for the wire's edge and looks 64 times
  engine 2     makes the steady voltage that moves the level, a square wave to test the probe with, and reads the two buttons
  byte-engine  keeps the queues of the picture filled and works out the curve in between

Two buttons: MARK, held while the probe is at the test pin, puts dotted lines at 0 V and at the supply. BASE changes how long the picture is (1, 3, 16, 64 us).
A wire without edges is shown all the same, after 10 ms of waiting."""

import ctypes
import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, *(os.path.join(HERE, x) for x in ("..", "../fuzz", "../teach", "../scope", "../screen"))]

from design import CHIP, TOP  # noqa: E402  (first: it sets the paths)
from copper import D  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402

from braavos.bitasm import assemble as bitasm  # noqa: E402
from braavos.byteasm import assemble as byteasm  # noqa: E402

SENSE, LOOK, MARK, BASE = range(4)      # of ui
TEST, SLOW = 3, 2                       # of uo
HSYNC, VSYNC, COLOURS = 7, 3, (0, 1, 2, 4, 5, 6)                # of uio
STEPS, TURN, TIMES = 47, 208, 16
BASES = 1, 3, 15, 60                    # clocks from one look to the next
THICK, WIDE = 9, 22                     # lines of the screen for one step, clocks for one look
ROW_WORDS = 4
MAP = 512 - ROW_WORDS * (STEPS + 1)

SYNC = """
.wrap_target
        out  l1 tsr side 0 [7]
        nop  [6]
        set  l0=1 [7]
        ld   x 11
w:      nop  [6]
        jmp  x-- w
        nop  [4]
.wrap
"""
POINTS = """
.wrap_target
        wait fall l2
        ld   y {above}
skip:   wait fall l1
        jmp  y-- skip
        ld   y 215
line:   wait fall l1 resync
        ld   x {left}
in:     jmp  x-- in
        ld   x 63
point:  out  l0 tsr
        jmp  x-- point
        set  l0=0
        jmp  y-- line
        ld   y 215
more:   wait fall l1 resync
        ld   x {left}
in2:    jmp  x-- in2
        ld   x 63
point2: out  l0 tsr
        jmp  x-- point2
        set  l0=0
        jmp  y-- more
.wrap
"""
PULSES = """
.wrap_target
top:    set  l1=1 side ~
        ld   x 0
up:     jmp  x-- up
        set  l1=0
        ld   x 0
down:   jmp  x-- down
        jmp  pin l2 a
        set  l2=0
        jmp  b
a:      set  l2=1
        nop
b:      jmp  pin l3 c
        set  l3=0
        jmp  top
c:      set  l3=1
        nop
.wrap
"""
CURVE = """
        wait rise l1
.wrap_target
free:   in   l0
.wrap
"""

FIRMWARE = """
        b    main
SHOW:   .word MAP                       ; what the picture's queue gets next
THICK:  .word {thick}
VS:     .word 0
BEGIN:  .word 0
LEFT:   .word 0
PLACE:  .word 0                         ; of the step in the picture
HIGH:   .word 0                         ; the steps of the dashed lines, 0: none
LOW:    .word 0
TOP:    .word 0                         ; the first step at which anything was seen, and the last at which not always
BOTTOM: .word 0
OFFSET: .word {offset}                        ; the level of the first step
KEEP:   .word 0x1111                    ; what is left of the inner part of a filled area
WHICH:  .word 2                         ; time base
WAS:    .word 8                         ; the buttons before
DIVS:{divs}
ONCE:{four}
BEHIND: .word 0
ALWAYS:{four}
BEFORE: .word 0
BEFORE1: .word 0
BEFORE2: .word 0
BEFORE3: .word 0
PAST:   .word 0
PAST1:  .word 0
PAST2:  .word 0
PAST3:  .word 0
main:
; ------------------------------------------------------------------------------- once over all levels
sweep:  ldi  r5, 0
        li   r1, MAP
        st   r1, [r0+PLACE]
        st   r0, [r0+BEFORE]
        st   r0, [r0+BEFORE1]
        st   r0, [r0+BEFORE2]
        st   r0, [r0+BEFORE3]
        st   r0, [r0+PAST]
        st   r0, [r0+PAST1]
        st   r0, [r0+PAST2]
        st   r0, [r0+PAST3]
        out  r0, START1                 ; wait for an edge again
        in   r1, LANES2
        andi r1, 8
        ld   r2, [r0+WAS]
        st   r1, [r0+WAS]
        cmpi r1, 0
        beq  same
        cmpi r2, 0
        bne  same
        ld   r1, [r0+WHICH]
        addi r1, r1, 1
        andi r1, 3
        st   r1, [r0+WHICH]
same:   ld   r1, [r0+WHICH]
        ldi  r2, DIVS
        add  r2, r1
        ld   r2, [r2]
        out  r2, DIV1
        li   r3, UNDER                  ; as many short strokes below the picture
        st   r0, [r3+1]
        st   r0, [r3+2]
        st   r0, [r3+3]
        ldi  r4, 0x18
bar:    st   r4, [r3]
        addi r3, r3, 1
        addi r1, r1, -1
        bpl  bar
        st   r0, [r0+TOP]
        st   r0, [r0+BOTTOM]
        ldi  r3, 4                      ; the first step is a long way
        b    set
step:   ldi  r3, 1
set:    mov  r2, r5
        add  r2, r5
        add  r2, r5
        ld   r1, [r0+OFFSET]
        add  r2, r1
        li   r1, {ldx}
        add  r1, r2
        li   r4, {store}
        st   r1, [r4+1]
        li   r1, {rest}
        sub  r1, r2
        st   r1, [r4+4]
; the capacitor needs time
long:   in   r1, TIMER
        st   r1, [r0+BEGIN]
settle: jal  r6, feed
        in   r1, TIMER
        ld   r2, [r0+BEGIN]
        sub  r1, r2
        li   r2, {settle}
        sub  r1, r2
        bcs  settle
        addi r3, r3, -1
        bne  long
        ldi  r3, 4
        ldi  r4, ONCE
        ldi  r2, 0
        addi r1, r2, -1
clear:  st   r2, [r4]
        st   r1, [r4+5]
        addi r4, r4, 1
        addi r3, r3, -1
        bne  clear
        ldi  r1, {times}
        st   r1, [r0+LEFT]
; a curve
again:  ldi  r1, 1
        out  r1, CTRL1
        ldi  r3, 0
wait:   jal  r6, feed
        in   r1, STATUS1                ; until four words are there
        shri r1, 13
        bne  full
        addi r3, r3, 1
        mov  r1, r3
        shri r1, {patience}
        beq  wait
        out  r0, CTRL1                  ; no edge: then without one, until the picture is done
        ldi  r1, 1
        out  r1, START1
        b    again
full:   out  r0, CTRL1
        ldi  r4, ONCE
        ldi  r3, 4
word:   in   r1, RX1
        ld   r2, [r4]
        or   r2, r1
        st   r2, [r4]
        ld   r2, [r4+5]
        and  r2, r1
        st   r2, [r4+5]
        addi r4, r4, 1
        addi r3, r3, -1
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
; what is above this level, but not always above the one before
        jal  r6, feed
        ldi  r4, ONCE
        ld   r1, [r4]
        ld   r2, [r4+1]
        or   r1, r2
        ld   r2, [r4+2]
        or   r1, r2
        ld   r2, [r4+3]
        or   r1, r2
        bne  low
        addi r2, r5, 1
        st   r2, [r0+TOP]
low:    ld   r1, [r4+5]
        ld   r2, [r4+6]
        and  r1, r2
        ld   r2, [r4+7]
        and  r1, r2
        ld   r2, [r4+8]
        and  r1, r2
        addi r1, r1, 1
        beq  lines
        addi r2, r5, 1
        st   r2, [r0+BOTTOM]
lines:  ldi  r7, 0
        ld   r1, [r0+HIGH]
        sub  r1, r5
        beq  dots
        ld   r1, [r0+LOW]
        sub  r1, r5
        bne  plain
dots:   li   r7, 0x0F0F
plain:  cmpi r5, 0
        bne  draw
        ldi  r7, 0
draw:   ld   r3, [r0+PLACE]
        ldi  r4, ONCE
        ld   r1, [r0+KEEP]
        li   r2, 0x5555
        xor  r1, r2
        st   r1, [r0+KEEP]
        ld   r1, [r4+3]                 ; (nothing changes behind the last moment)
        shri r1, 15
        st   r1, [r4+4]
part:   jal  r6, feed
        ld   r1, [r4+5]                 ; inside: above the level before too, and not always above this one
        ld   r2, [r4+13]
        and  r1, r2
        xor  r1, r2
        ld   r6, [r0+KEEP]
        and  r6, r1
        xor  r6, r1
        ld   r1, [r4+9]                 ; lit: above this level, not always above the one before
        ld   r2, [r4]
        st   r2, [r4+13]
        and  r1, r2
        xor  r1, r2
        and  r6, r1                     ; of the inside only every fourth point
        xor  r1, r6
        or   r1, r7
        ld   r6, [r4+1]                 ; and lit where the curve crosses the level between two moments
        shli r6, 15
        xor  r6, r2
        shri r2, 1
        xor  r6, r2
        or   r1, r6
        st   r1, [r3]
        ld   r2, [r4+5]
        st   r2, [r4+9]
        addi r3, r3, 1
        addi r4, r4, 1
        mov  r1, r4
        cmpi r1, BEHIND
        bne  part
        st   r3, [r0+PLACE]
        addi r5, r5, 1
        cmpi r5, {steps}
        beq  whole
        jal  r7, step
whole:  in   r1, LANES2                 ; MARK: the supply's two ends are here, if they are far enough from each other to be that
        andi r1, 4
        beq  next
        ld   r3, [r0+TOP]
        ld   r4, [r0+BOTTOM]
        mov  r1, r4
        sub  r1, r3
        cmpi r1, {apart}
        bcs  next
        mov  r2, r3                     ; first they come to the middle of the picture, as far as the pulses go
        add  r2, r4
        shri r2, 1
        addi r2, r2, -{middle}
        cmpi r2, 3                      ; (one row more or less is good enough)
        bcs  put
        ld   r5, [r0+OFFSET]
        mov  r1, r5
        add  r1, r2
        add  r1, r2
        add  r1, r2
        addi r1, r1, -3
        bpl  least
        ldi  r1, 0
least:  cmpi r1, {most}
        bcs  fits
        ldi  r1, {last}
fits:   sub  r5, r1
        beq  put
        st   r1, [r0+OFFSET]
        b    next
put:    cmpi r3, 0                      ; (what is cut off has not been seen)
        beq  next
        st   r3, [r0+HIGH]
        st   r4, [r0+LOW]
next:   jal  r7, sweep
; ------------------------------------------------------------------------------- the picture wants its next word?
feed:   in   r1, STATUS0
        andi r1, 0x40
        bne  pulse
        ld   r2, [r0+SHOW]
        ld   r1, [r2]
        out  r1, TX0
        addi r2, r2, 1
        st   r2, [r0+SHOW]
        mov  r1, r2
        andi r1, 3
        bne  feed
        ld   r1, [r0+THICK]             ; each step is {thick} lines high
        addi r1, r1, -1
        bne  same2
        ldi  r1, {thick}
        st   r1, [r0+THICK]
        shri r2, 9                      ; the end of the memory is the end of the picture
        beq  feed
        li   r2, MAP
        b    back
same2:  st   r1, [r0+THICK]
        addi r2, r2, -4
back:   st   r2, [r0+SHOW]
        b    feed
pulse:  in   r1, STATUS3                ; the monitor's pulses want a word for every 15 lines
        andi r1, 0x40
        bne  done
        ld   r2, [r0+VS]
        ldi  r1, 0
        addi r1, r1, -1
        cmpi r2, 0
        bne  up
        shli r1, 2                      ; two lines low
up:     out  r1, TX3
        addi r2, r2, 1
        cmpi r2, 35
        bne  vs
        ldi  r2, 0
vs:     st   r2, [r0+VS]
done:   jr   r6
"""


def image(settle=10800, change=()):
    pulses = bitasm(PULSES).words
    text = FIRMWARE
    for old, new in change:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    text = text.format(thick=THICK, divs="".join(f"\n        .word {d}" for d in BASES), four="\n        .word 0" * 4, ldx=pulses[1], rest=pulses[4] + TURN - 12, settle=settle,
                       store=R.BANK_BASE + 2 * R.STORE_WORDS, times=TIMES, steps=STEPS, patience=13, offset=28, apart=29, most=TURN - 12 - 3 * (STEPS - 1) + 1, middle=STEPS // 2 - 1, last=TURN - 12 - 3 * (STEPS - 1))
    e = lambda n, off: R.eng(n, off) & 255
    # beam's page-0 variable block (PAST..PAST3) sits past offset 31, so those `st r0,[r0+LABEL]` stores use
    # an offset the 6-bit field sign-extends (35 -> -29): the write and the read use the same wrapped address,
    # so it round-trips. idea 138 FITS (the assembler range guard) flags this; wrap=True keeps beam building.
    code, names = byteasm(text, origin=0, wrap=True, consts=dict(MAP=MAP, UNDER=MAP + 4 * STEPS, CTRL1=e(1, 0), START1=e(1, R.E_START), DIV1=e(1, R.E_DIV_INT), STATUS1=e(1, R.E_STATUS), RX1=e(1, R.E_RXFIFO),
                                                      LANES2=e(2, R.E_LANES), STATUS0=e(0, R.E_STATUS), TX0=e(0, R.E_TXFIFO), STATUS3=e(3, R.E_STATUS), TX3=e(3, R.E_TXFIFO),
                                                      TIMER=R.glob(R.TIMER) & 255))
    assert len(code) <= MAP, len(code)
    return code, names


class Beam(Board):
    """The chip with its program. `wire`: a Wire of scope/copper.py"""

    def __init__(self, wire, chip=CHIP, settle=10800, change=(), base=2):
        self.w, self.probe, self.log = None, 0, []
        super().__init__(chip, TOP, uio_in=0, ena=1)
        self.w = wire
        s = wire.s
        s.look, s.sense, s.slow_pin = LOOK, SENSE, SLOW
        self.lib = library()
        self.code, self.names = image(settle, change)
        self.write(R.glob(R.G_CTRL), 0x210)
        self.write(0, self.code)
        self.write(self.names["WHICH"], [base])
        above = 35 + (480 - THICK * (STEPS + 1)) // 2
        half = WIDE // 2
        self.setup_engine(3, bitasm(SYNC), div=15, frac=66, shift=R.shift_cfg(tx_bits=15, tx_lsb=True), lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}))
        self.setup_engine(0, bitasm(POINTS.format(above=above - 2, left=round((229 + 114 + (1525 - 64 * WIDE) / 2) / half) - 4)), div=half,
                          shift=R.shift_cfg(tx_bits=0, tx_lsb=True), lanecfg=R.lane_cfg({0: {"oe"}}), lanein0=R.lane_in(31, R.uo(0)), lanein1=R.lane_in(R.uo(1), 31))
        self.setup_engine(1, bitasm(CURVE), div=BASES[base], shift=R.shift_cfg(rx_bits=0, rx_lsb=True), lanein0=R.lane_in(R.ui(SENSE), R.ui(LOOK)))
        self.setup_engine(2, bitasm(PULSES), div=1, lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}}), lanein1=R.lane_in(R.ui(MARK), R.ui(BASE)))
        for e, levels in ((3, 3), (0, 0), (2, 0)):
            self.write(R.eng(e, R.E_PC), [levels])
        for pin, (e, lane) in {HSYNC: (3, 0), VSYNC: (3, 1), 8: (3, 0), 9: (3, 1), 8 + TEST: (2, 0), 8 + SLOW: (2, 1), **{c: (0, 0) for c in COLOURS}}.items():
            self.write(R.glob(R.G_PINSEL + pin), [R.pinsel(e, lane)])
        self.write(R.glob(R.G_CTRL), 0x10D)

    def clock(self, n=1):
        """The wire and the monitor go on whenever the chip does, also while the host talks"""
        if self.w is None:
            return super().clock(n)
        s, room = self.sim, 200 + n
        when, what = (ctypes.c_uint32 * room)(), (ctypes.c_uint8 * room)()
        c = s._lib
        many = self.lib.show(ctypes.byref(self.w.s), self.w.at, self.w.to, ctypes.c_void_p(s._p), ctypes.c_uint32(n), ctypes.c_uint32(self.n), D(CLOCK_NS),
                             ctypes.c_uint32(self.spi | self.ui), self.probe, TEST, c.get_uio_out, c.get_uo_out, c.set_ui_in, c.clock_, when, what, ctypes.c_uint32(room))
        self.log += zip(when[:many], what[:many])
        self.n += n

    def run(self, ms):
        for _ in range(round(ms)):
            self.clock(60000)

    def film(self, ms):
        """-> [(clock, uio pins)] whenever they change"""
        self.log = [(self.n, self.sim.uio_out)]
        self.run(ms)
        return self.log


def library():
    source = os.path.join(HERE, "beam.c")
    text = b"".join(open(f, "rb").read() for f in (source, os.path.join(HERE, "../scope/copper.c")))
    name = os.path.join(tempfile.gettempdir(), f"beam-{hashlib.sha256(text).hexdigest()[:16]}.so")
    if not os.path.exists(name):
        subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", f"{name}.{os.getpid()}", source, "-lm"], check=True)
        os.replace(f"{name}.{os.getpid()}", name)
    lib = ctypes.CDLL(name)
    lib.show.restype = ctypes.c_uint32
    return lib


if __name__ == "__main__":
    print(len(image()[0]), "of", MAP)
