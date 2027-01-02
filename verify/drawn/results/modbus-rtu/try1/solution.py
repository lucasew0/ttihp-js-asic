"""Modbus RTU server with 16 holding registers on the chip. BUS is on uio0.

engine 0   receives characters (8 data bits and parity: 9 bits to a word)
engine 1   says when a frame is over: BUS has been high for about 1.75 ms
engine 2   sends: 11 bits to a word, the byte-engine puts start, parity and stop bit into it
byte-engine  frames, CRC (by a checksum unit), registers, answers. The host only reads and writes its memory."""
import os

from braavos import regs as R
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byte_assemble

PINS = {"BUS": "uio0"}
HERE = os.path.dirname(os.path.abspath(__file__))

RECEIVE = """
.wrap_target                    ; a tick is half a bit
        wait fall l0 resync     ; the start bit begins
        ld x 8                  ; 0.5 bits later
        nop                     ; 1.0
bit:    in l0                   ; 1.5, 2.5, ... 9.5: the middle of 8 data bits and the parity bit
        jmp x-- bit             ; after the last one, at 10.0, back to the wait: the next start comes at 10.78 at the earliest
.wrap
"""

# Longest high time inside a frame: 10 bits + 2 % + 0.86 ms = 1.39 ms. Shortest one between two frames: 1 bit - 2 % + 2.05 ms = 2.10 ms.
SILENCE = """
.wrap_target                    ; a tick is 3.4 us
        wait low l0
again:  ld x 255
high:   jmp !pin l0 again
        jmp x-- high            ; 256 rounds of 2 ticks: 1.74 ms
        push                    ; an empty word: the frame is over
.wrap
"""

SEND = """
.wrap_target                    ; a tick is a bit
        out l0 tsr              ; autopull: waits, with the stop bit on the wire, until there is a word
.wrap
"""

with open(os.path.join(HERE, "server.byte")) as f:
    WORDS, SYMBOLS = byte_assemble(f.read())
MYADDR, REGS = 1, 16            # as in server.byte


def load(host):
    bus = R.uio(0)
    host.write(R.SRAM_BASE, WORDS)
    host.setup_engine(0, assemble(RECEIVE), div=1562, frac=128, lanein0=R.lane_in(bus),
                      shift=R.shift_cfg(rx_bits=9, rx_lsb=True, autopull=False, autopush=True))
    host.setup_engine(1, assemble(SILENCE), div=204, lanein0=R.lane_in(bus), shift=R.shift_cfg(autopull=False, autopush=False))
    host.setup_engine(2, assemble(SEND), div=3125, lanein0=R.lane_in(bus), lanecfg=R.lane_cfg({0: {"od"}}),
                      shift=R.shift_cfg(tx_bits=11, tx_lsb=True, autopull=True, autopush=False))
    # CRC-16 of bytes that the byte-engine feeds: 16 bits, reflected, lowest bit first, no tap
    host.write(R.glob(R.CRC0), [15 | 1 << 5 | 1 << 10, 0xA001, 0, 0xFFFF, 0, 0xFFFF, 0])
    host.write(R.glob(R.G_PINSEL) + bus, R.pinsel(2, 0))
    host.write(R.glob(R.G_CTRL), 0x0107)


def do(host, command, *args):
    if command == "set_address":
        host.write(R.SRAM_BASE + MYADDR, args[0])
    elif command == "set_register":
        host.write(R.SRAM_BASE + REGS + args[0], args[1])
    elif command == "get_register":
        return host.read(R.SRAM_BASE + REGS + args[0])
    else:
        raise ValueError(command)
