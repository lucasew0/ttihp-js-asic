"""A TI-83 Plus on the calculator link (TASK.md). Everything runs in the byte-engine (calc.byte); no bit-engine is started.
Engine 0 lends its two open-drain lanes, the guards of engines 2 and 3 serve as inputs that the byte-engine can read."""
import os

from braavos import regs as R
from braavos.byteasm import assemble as byte_assemble

PINS = {"TIP": "uio0", "RING": "uio1"}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "calc.byte")) as f:
    WORDS, SYM = byte_assemble(f.read())

GUARD_ON, GUARD_LANES = 1 << 6, 1 << 12         # level 0 (bit 5 clear): ACTIVE while the wire is low


def load(host):
    host.write(R.SRAM_BASE, WORDS)
    host.write(R.eng(0, R.E_LANECFG), R.lane_cfg({0: {"od"}, 1: {"od"}}))
    host.write(R.eng(0, R.E_PC), 3)                                 # both lanes let go
    host.write(R.glob(R.GUARD) + 2, [R.uio(0) | GUARD_ON | GUARD_LANES, R.uio(1) | GUARD_ON | GUARD_LANES])
    host.write(R.glob(R.G_PINSEL) + R.uio(0), [R.pinsel(0, 0), R.pinsel(0, 1)])
    host.write(R.glob(R.G_CTRL), 1 << 8 | 1 << 10)                  # start the byte-engine at address 0


def do(host, command, *args):
    if command != "set_version":
        raise ValueError(command)
    data = [int(b) for b in (args[0] if len(args) == 1 else args)]
    total = sum(data) & 0xFFFF
    host.write(R.SRAM_BASE + SYM["VER"], data + [total & 0xFF, total >> 8])
