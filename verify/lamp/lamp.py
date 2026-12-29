"""Any screen programs the chip: two light-emitting diodes at two pins read a flashing phone.

In `teach/` (idea 58) a device brings its own driver over a wire. Here the driver for a device comes from a web page: hold the chip against the phone,
two squares on the page flash, and some seconds later the chip speaks the device's protocol. No cable, no radio, no app, and on the board nothing but
two ordinary light-emitting diodes, the wrong way round, each from the supply to a pin.

  the eye   A diode also makes a little current when light falls on it. Engine 2 pulls both pins low for a moment and lets go. In the light the current
            fills the pin's own capacitance and the pin is high when the engine looks again, in the dark it stays low. How long the engine waits is how
            sensitive it is. What it has seen, light or dark, it puts out on uo2 and uo3
  the ear   One bit changes exactly one of the two squares: afterwards the first square is the bit. So it doesn't matter how long the page takes for a
            bit, or whether it leaves a picture out. Engine 0 reads the squares from uo2 and uo3. No change for a while is the mark before a lesson
  the rest  is the program of `teach/`, not a word changed: the lesson with its checksum, and engine 1 that plays it. Engine 3 is free

Clocks here are clocks of the chip; `slow` stretches the times of eye and ear, 1000 for a real screen (a picture in 16.7 ms), 1 for simulations."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "teach"), os.path.join(HERE, "..")]

import teach  # noqa: E402  (first: it sets the paths)
from teach import R, assemble  # noqa: E402

PICTURE = 1000                          # clocks of a picture on the screen (60 a second) when `slow` is 1
LOOK = 26                               # clocks to a tick of the eye, `slow` 1. It waits 40 ticks, and once around is about 48
POLL = 40                               # and of the ear. Half a second or more without a change (250 rounds of 3 or 4 ticks): a new lesson

EYE = """
.wrap_target
        set  l0=0 l1=0 [1]              ; fill both diodes
        set  l0=1 l1=1 [7]              ; and let go
        nop  [7]
        nop  [7]
        nop  [7]
        nop  [6]
        jmp  !pin l0 dark
        set  l2=1
        jmp  other
dark:   set  l2=0 [1]
other:  jmp  !pin l1 dark2
        set  l3=1
        jmp  again
dark2:  set  l3=0
again:  nop
.wrap
"""

EAR = """
idle:   clr  rx
        crcinit rx
        irq
even:   ld   x 250                      ; both squares the same: until one of them changes
a:      jmp  !pin l0 a0
        jmp  !pin l1 one
        jmp  a1
a0:     jmp  pin l1 one
a1:     jmp  x-- a
        jmp  idle
one:    in   l0 crc
        ld   x 250                      ; different: until they are the same
b:      jmp  !pin l0 b0
        jmp  pin l1 two
        jmp  b1
b0:     jmp  !pin l1 two
b1:     jmp  x-- b
        jmp  idle
two:    in   l0 crc
        jmp  even
"""

DIODES = R.uio(4), R.uio(5)
SEEN = R.uo(2), R.uo(3)


def start(b, slow=1, look=LOOK, first=teach.start):
    """Everything that a host does, once after power-up. `first`: loads the program that takes the lessons; `lock/` has one that only believes a maker it knows"""
    names = first(b)
    b.write(R.glob(R.G_CTRL), [0])
    b.write(R.eng(0, 0), [0])
    ear, eye = assemble(EAR), assemble(EYE)
    b.setup_engine(0, ear, div=POLL * slow, shift=R.shift_cfg(tx_bits=16, rx_bits=16, tx_lsb=False, rx_lsb=False),
                   lanein0=R.lane_in(*SEEN))
    b.setup_engine(2, eye, div=look * slow, lanecfg=R.lane_cfg({0: {"od", "oe"}, 1: {"od", "oe"}, 2: {"oe"}, 3: {"oe"}}), lanein0=R.lane_in(*DIODES))
    for lane, pin in enumerate(DIODES + SEEN):
        b.write(R.glob(R.G_PINSEL) + pin, [R.pinsel(2, lane)])
    b.write(R.glob(R.G_CTRL), 0x505)
    return names


def squares(words, state=(0, 0)):
    """The lesson as the two squares, one picture for a bit, and what they showed before"""
    a, b = state
    assert a == b
    out = []
    for w in words:
        for i in range(15, -1, -1):
            odd = 1 - (a ^ b)
            a = w >> i & 1
            b = a ^ odd
            out.append((a, b))
    return out


if __name__ == "__main__":
    print(len(assemble(EYE).words), len(assemble(EAR).words), "of 32 words of an engine")
