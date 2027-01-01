"""A FIRST, OFF-SPEC DShot transmitter: the byte-engine alone drives one wire with a DShot frame.

Superseded by quad.py. A review showed this sender's bit is 488 clocks, no DShot speed (22% longer
than the slowest, DShot150's 400), so a receiver with the data-sheet's fixed windows -- motor.py --
refuses every frame (test_quad.py::test_the_strict_esc_refuses_the_slow_frame). It is kept only as
that control. The real transmitter is quad.py, on the bit-engine, cycle-exact at DShot150 to 1200.


The byte-engine reads a throttle from memory, works out the 12-bit value and its 4-bit CRC, and
shifts the 16-bit frame out most significant bit first. Each bit is a pulse: the wire goes high, a
timer (CSR 0xB8) holds it high for the data-sheet time of a 0 or a 1, then it goes low for the rest
of the period. No bit-engine program, no queue -- a write to a bit-engine's lane register (0x0F) sets
the wire, exactly as idea 125's display does.

DShot150 (400 clocks a bit at 60 MHz) is used: the byte-engine reads the timer about every fifteen
clocks, too coarse for DShot600's 37/75-clock high times but comfortable against DShot150's 150/300.
A faster DShot would want the cycle-exact bit-engine, but the bit-engine can't branch on the bit it
is sending, so the width encoding lives in the byte-engine. esc.py tells the golden model the period
it actually achieved; the model's windows judge the rest.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../meaning"), os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import dshot                                                    # noqa: E402
from check import board, route                                 # noqa: E402
from braavos import byteasm                                    # noqa: E402
from braavos import regs as R                                  # noqa: E402
from braavos.bitasm import assemble as basm                    # noqa: E402

PIN = 0                                                         # the DShot wire: uio0 = engine 0, lane 0

# DShot150 at 60 MHz.
PERIOD, T0H, T1H = 400, 150, 300

PROGRAM = """
        b start
THR:    .word 0
TEL:    .word 0
start:  out  r0, PINS           ; the wire rests low (reset leaves the lanes high)
        ld   r6, [r0+THR]       ; value = (throttle << 1) | telemetry
        shli r6, 1
        ld   r4, [r0+TEL]
        or   r6, r4
        mov  r7, r6             ; crc = value ^ (value>>4) ^ (value>>8), four bits
        shri r7, 4
        xor  r7, r6
        mov  r4, r6
        shri r4, 8
        xor  r7, r4
        andi r7, 0x0F
        ldi  r4, BIDIR          ; bidirectional DShot inverts the crc
        xor  r7, r4
        shli r6, 4              ; frame = (value << 4) | crc
        or   r6, r7
        mov  r1, r6
        ldi  r2, 16             ; sixteen bits, most significant first
emit:   mov  r3, r1
        shri r3, 15
        cmpi r3, 0
        beq  zero
        li   r5, T1H
        b    hi
zero:   li   r5, T0H
hi:     ldi  r3, 1
        out  r3, PINS           ; the wire goes high
        out  r0, TIMER          ; the timer starts at the rising edge
        call wait               ; ... for the high time of the bit
        ldi  r3, 0
        out  r3, PINS           ; the wire goes low
        li   r5, PERIOD
        call wait               ; ... to the end of the period
        shli r1, 1
        addi r2, r2, -1
        bne  emit
        out  r0, PINS           ; rest low
        halt
wait:   in   r4, TIMER          ; spin until the timer reaches r5
        sub  r4, r5
        bcs  wait
        ret
"""

CONSTS = dict(TIMER=0xB8, PINS=R.eng(0, R.E_PC), PERIOD=PERIOD, T0H=T0H, T1H=T1H, BIDIR=0)


def _run(throttle, telemetry, bidir, program, clocks):
    b = board()
    lanes = R.lane_cfg({PIN: {"oe"}})
    # engine 0 holds the wire; it runs a one-instruction idle so its lane follows only the byte-engine's pokes
    b.setup_engine(0, basm("halt\n"), div=1, lanecfg=lanes)
    route(b, PIN, 0, PIN)
    words, labels = byteasm.assemble(program, consts={**CONSTS, "BIDIR": 0xF if bidir else 0})
    b.write(0, words)
    b.write(labels["THR"], [throttle])
    b.write(labels["TEL"], [telemetry])
    b.write(R.glob(R.G_CTRL), [0x101])                         # byte-engine + engine 0
    trace = []
    b.every_clock.append(lambda s: trace.append(s.uio_out >> PIN & 1))
    b.clock(clocks)
    return trace


def send(throttle, telemetry=0, bidir=False, program=PROGRAM, period=PERIOD):
    """Drive one DShot frame and return the wire level at each clock, from the first rising edge,
    16 whole bit-periods long (the period is measured from the trace, so the caller need not know it)."""
    trace = _run(throttle, telemetry, bidir, program, 18 * period + 16 * period + 4000)
    # strip the reset-high at the very start (lanes power up high); the frame begins at the next low
    i = 0
    while i < len(trace) and trace[i] == 1:
        i += 1
    return trace[i:]


def judge(throttle, telemetry=0, bidir=False, program=PROGRAM):
    """Send a frame and read it back with the golden model (which takes the bit period from the wire)."""
    return dshot.read(send(throttle, telemetry, bidir, program), bidir=bidir)


# A transmitter whose CRC drops the top nibble of the value: the golden judge must reject it.
BROKEN_CRC = PROGRAM.replace("        mov  r4, r6\n        shri r4, 8\n        xor  r7, r4\n", "")

# A transmitter that holds a 1-bit high no longer than a 0-bit: the two can no longer be told apart,
# so the decoded throttle comes out wrong -- the control that the width encoding is what's tested.
BROKEN_TIMING = PROGRAM.replace("        li   r5, T1H\n", "        li   r5, T0H\n")
