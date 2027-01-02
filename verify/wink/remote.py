"""The chip as an NEC infrared remote, by program alone: a gated 38 kHz carrier on one pin.

THE FIRST SKETCH, superseded by handset.py. It shows the mechanics -- one bit-engine free-runs the carrier
on lane 0 and the byte-engine GATES it onto the pin by the multiplexer (PINSEL = 0x10 a mark, PINSEL = 0 a
space) -- but at an UNREAL clock: US_TICK is worked out from the carrier (HALF_CLK = 7 clocks = half a
period), which only holds if a chip clock is ~1.88 us, i.e. a 532 kHz part. At the real 60 MHz the carrier
would be ~4.3 MHz and the whole frame ~0.6 ms, so this never produced a 38 kHz remote signal -- the same
trap as idea 129's first sender. handset.py makes the carrier the honest way (one bit of a queue word = one carrier
period, fractional divider at 60 MHz) and is judged in nanoseconds. Kept only as the mechanics sketch."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

from lib.board import Board                                     # noqa: E402
from design import CHIP, TOP                                    # noqa: E402

from braavos import byteasm                                     # noqa: E402
from braavos import regs as R                                   # noqa: E402
from braavos.bitasm import assemble as basm                     # noqa: E402

import nec                                                      # noqa: E402

HALF_DELAY = 6                     # a carrier half period is 1 + HALF_DELAY = 7 ticks, at DIV_INT = 1 = 7 clocks
HALF_CLK = 1 + HALF_DELAY
US_TICK = 1e6 / nec.FC / 2 / HALF_CLK                           # microseconds per chip clock, so 7 clocks == half a carrier period
PIN = 0                                                         # the IR LED is on uio0


def carrier_prog(half_delay=HALF_DELAY):
    return f"""
.wrap_target
    set l0=1 [{half_delay}]
    set l0=0 [{half_delay}]
.wrap
"""


def clocks(us):
    return round(us / US_TICK)


def firmware(fault=None):
    """The byte-engine: build the 32-bit frame, then mark/space it, gating the carrier through PINSEL.

    fault (for the controls): "flat_one" sends a 1 with a 0's short gap (the bits can't be told apart);
    "short_leader" cuts the 9 ms leader to 2 ms (no receiver will frame it)."""
    # the mark-entry and space-entry code paths differ in length, which shifts ~SHIFT clocks from each mark
    # into the following space; add it back so both centre on their nominal width, clear of the +-25% windows.
    SHIFT = 26
    one = clocks(nec.ZERO_SPACE) if fault == "flat_one" else clocks(nec.ONE_SPACE)
    lead = clocks(2000.0) if fault == "short_leader" else clocks(nec.LEAD_MARK)
    consts = dict(PINSEL=R.G_PINSEL + PIN,                     # byte-engine addresses ports bare (no CSR_BASE)
                  TIMER=R.TIMER, CARR=R.pinsel(0, PIN),
                  LEADM=lead, LEADS=clocks(nec.LEAD_SPACE),
                  MARK=clocks(nec.BURST) + SHIFT, ZERO=clocks(nec.ZERO_SPACE) - SHIFT, ONE=one - SHIFT)
    # r2 is a running target time; each edge adds its span and waits for the free-running timer to reach it,
    # so the per-edge instruction overhead does not pile up into the span lengths (like the DShot sender).
    text = """
        b go
A:      .word 0
C:      .word 0
F0:     .word 0
F1:     .word 0
F2:     .word 0
F3:     .word 0
waitr:  in r1, TIMER            ; wait until the timer reaches the running target r2
        sub r1, r2
        bcs waitr
        ret                      ; NB: call = jal r7, so r7 is the link -- keep no live value there
go:     li r6, A
        ld r1, [r6+0]
        st r1, [r6+2]           ; F0 = address
        li r3, 255
        ld r1, [r6+0]
        xor r1, r3
        st r1, [r6+3]           ; F1 = ~address
        ld r1, [r6+1]
        st r1, [r6+4]           ; F2 = command
        ld r1, [r6+1]
        xor r1, r3
        st r1, [r6+5]           ; F3 = ~command
        out r0, TIMER           ; start the frame clock at zero
        ldi r2, 0               ; the running target
        ; leader: 9 ms mark, 4.5 ms space
        ldi r1, CARR
        out r1, PINSEL
        li r1, LEADM
        add r2, r1
        call waitr
        out r0, PINSEL
        li r1, LEADS
        add r2, r1
        call waitr
        ; the 32 bits, four bytes, LSB first
        ldi r5, 0               ; byte index 0..3
byte:   mov r1, r6
        add r1, r5
        ld r4, [r1+2]           ; the current byte, F0..F3, kept in r4 (survives a call)
        ldi r3, 0               ; bit counter 0..7
bit:    ldi r1, CARR            ; mark
        out r1, PINSEL
        li r1, MARK
        add r2, r1
        call waitr
        out r0, PINSEL          ; space
        mov r1, r4
        andi r1, 1             ; andi sets the flags, so beq works straight off (the cmpi below is redundant)
        cmpi r1, 0
        beq zero
        li r1, ONE
        b addsp
zero:   li r1, ZERO
addsp:  add r2, r1
        call waitr
        shri r4, 1
        addi r3, r3, 1
        cmpi r3, 8
        bne bit
        addi r5, r5, 1
        cmpi r5, 4
        bne byte
        ; the closing mark, then leave the line off
        ldi r1, CARR
        out r1, PINSEL
        li r1, MARK
        add r2, r1
        call waitr
        out r0, PINSEL
        halt
"""
    return byteasm.assemble(text, consts=consts)


class Remote:
    """The chip on a bench with its IR LED on uio0. Drives one NEC frame and records the pin each clock."""

    def __init__(self, half_delay=HALF_DELAY, fault=None):
        self.b = b = Board(CHIP, TOP, ena=1)
        b.setup_engine(0, basm(carrier_prog(half_delay)), div=1, lanecfg=R.lane_cfg({0: {"oe"}}))
        b.write(R.glob(R.G_PINSEL) + PIN, [0])                  # start unrouted: the pin is off
        words, self.at = firmware(fault)
        b.write(0, words)
        self.wave = []
        b.every_clock.append(self._sample)

    def _sample(self, sim):
        driven_high = (sim.uio_out >> PIN & 1) and (sim.uio_oe >> PIN & 1)
        self.wave.append(1 if driven_high else 0)

    def send(self, address, command, limit=60000):
        """Run until the byte-engine halts (or `limit` clocks), return the recorded 0/1 waveform."""
        self.b.write(self.at["A"], [address])
        self.b.write(self.at["C"], [command])
        self.b.write(R.glob(R.G_CTRL), [0x101])                 # engine 0 (carrier) + the byte-engine
        self.b.clock(limit)
        return self.wave


def receive(address, command, half_delay=HALF_DELAY, fault=None, **k):
    """Drive a frame and demodulate it with the independent NEC receiver."""
    wave = Remote(half_delay, fault).send(address, command, **k)
    return nec.Receiver(US_TICK).receive(wave), wave
