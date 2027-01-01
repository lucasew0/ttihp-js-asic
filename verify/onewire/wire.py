"""The on-chip 1-Wire master PHY: one bit-engine drives an open-drain lane and reads it back, doing the
reset, the presence sample and the read/write time slots itself. Driven against the reactive DS18B20
slave in ow.py over one shared wire, exactly as a real 1-Wire master talks to a sensor.

Lane 0 is the wire, open drain (`od`+`oe`): `set l0=0` pulls it low, `set l0=1` releases it to the
pull-up (the bench holds it high unless the chip or the slave pulls). `lin[0]` reads the resolved wire,
so the one engine both drives and senses. The program is straight-line and needs no host timing: it
resets, samples presence eight times into one byte (0x00 = a device answered), shifts out the command
byte the host pre-loaded (eight write slots), then runs sixty-four read slots whose samples auto-push
eight bytes. The host pre-loads the command, starts the engine, and drains the nine result bytes
(presence, then the eight ROM bytes) from the four-deep RX queue as they arrive.

Standard speed, one microsecond a tick (divider 60 at 60 MHz). Timing is deliberately inside the
data-sheet windows; ow.judge checks the waveform, ow.Slave + the CRC-8 check the bytes read back.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz")]

from lib.board import Board, R                 # noqa: E402
from braavos.bitasm import assemble as bits    # noqa: E402
from design import CHIP, TOP                   # noqa: E402

WIRE = 0        # uio0 is the 1-Wire bus
DIV = 60        # 60 clocks = 1 us a tick
RX_READY = 0x20

# one microsecond a tick; delays and counted loops give the data-sheet slot times.
PHY = """
; --- reset + presence ---
        set l0=0                ; pull the bus low for the reset
        ld   y, 8
rlo:    ld   x, 59
rl:     jmp  x-- rl
        jmp  y-- rlo            ; ~488 us low (8 * 61 ticks)
        set  l0=1 [7]           ; release
        ld   x, 55
pw:     jmp  x-- pw             ; wait ~55 us into the presence window
        ld   x, 8
ps:     in   l0 [6]             ; sample the line 8 times -> one byte auto-pushed (0x00 if a device pulls low)
        jmp  x-- ps
        ld   x, 60
pr:     jmp  x-- pr             ; let the presence pulse finish
; --- write the command byte (pre-loaded in TX): 8 write slots ---
        pull                    ; load the command byte into the output shift register (no auto-pull)
        ld   y, 8
wr:     set  l0=0 [6]           ; ~6 us leading low
        out  l0 tsr [3]         ; drive the bit: 1 releases, 0 stays low
        ld   x, 55
wh:     jmp  x-- wh             ; hold ~55 us (a 0 keeps the bus low to ~64 us, inside the write-0 window; a 1 stays released)
        set  l0=1 [2]           ; release + recovery
        jmp  y-- wr
; --- read 64 bits -> 8 bytes ---
        ld   y, 64
rd:     set  l0=0 [6]           ; start the read slot
        set  l0=1 [3]           ; release, then sample at ~9 us
        in   l0
        ld   x, 50
rh:     jmp  x-- rh             ; hold the slot to ~60 us
        jmp  y-- rd
        halt
"""


class Line:
    """Resolve the open-drain wire each clock and feed it back to the chip's input, advancing the
    microsecond-based slave once every 60 clocks (the chip samples it as uio0's input)."""

    def __init__(self, slave, pin=WIRE, clocks_per_us=DIV):
        self.slave, self.pin, self.cpu = slave, pin, clocks_per_us
        self.c = 0
        self.slave_low = False

    def __call__(self, s):
        n = self.pin
        chip_low = bool((s.uio_oe >> n & 1) and not (s.uio_out >> n & 1))
        if self.c % self.cpu == 0:
            self.slave_low = bool(self.slave.step(chip_low))
        self.c += 1
        wire = 0 if (chip_low or self.slave_low) else 1
        s.uio_in = (s.uio_in & ~(1 << n)) | (wire << n)


def _rd(b, a):
    v = b.read(a)
    return v[0] if isinstance(v, (list, tuple)) else v


def read_rom(slave, command=0x33, program=PHY, div=DIV, trace=False):
    """Run the chip's 1-Wire master against `slave`. Returns (presence_byte, rom_bytes, waveform)."""
    b = Board(CHIP, TOP, uio_in=0, ena=1)
    line = Line(slave)
    wave = []
    if trace:
        b.every_clock.append(lambda s: wave.append((b.n // div, bool((s.uio_oe >> WIRE & 1) and not (s.uio_out >> WIRE & 1)))))
    b.every_clock.append(line)
    b.setup_engine(0, bits(program), div, R.shift_cfg(autopull=False), 0,
                   R.lane_cfg({0: {"od", "oe"}}), lanein0=R.lane_in(R.uio(WIRE)))
    b.write(R.glob(R.G_PINSEL) + WIRE, [R.pinsel(0, 0)])   # uio0 is driven by engine 0 lane 0
    b.write(R.eng(0, R.E_TXFIFO), [command])               # the byte the master will shift out
    b.write(R.glob(R.G_CTRL), 1)                            # start engine 0
    got = []
    status = R.eng(0, R.E_STATUS)
    rxfifo = R.eng(0, R.E_RXFIFO)
    for _ in range(700):                                   # drain the 9 result bytes as they arrive
        b.clock(500)
        while _rd(b, status) & RX_READY:
            got.append(_rd(b, rxfifo) & 0xFF)
        if len(got) >= 9:
            break
    presence = got[0] if got else 0xFF
    rom = got[1:9]
    return presence, rom, wave
