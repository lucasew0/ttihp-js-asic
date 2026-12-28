"""python lookup/boot.py [--mhz F]: a RISC-V processor whose flash memory is this chip.

PicoRV32 with its own flash controller (other people's work, unchanged) starts up, reads every instruction over SPI out of the chip under
test, and prints on its serial line. A second engine of the chip listens to that line."""

import argparse
import glob
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import flash  # noqa: E402
from device import CHIP, TOP, Board, R, assemble  # noqa: E402
from lib.board import CLOCK_NS  # noqa: E402
from lib.sim import Sim  # noqa: E402

SOC = os.path.join(HERE, "ip", "pythondata_cpu_picorv32", "verilog")
FILES = [os.path.join(SOC, f) for f in ("picosoc/picosoc.v", "picosoc/spimemio.v", "picosoc/simpleuart.v", "picorv32.v")] + [os.path.join(HERE, "computer.v")]


def compiled():
    """program.c as 1024 bytes"""
    with tempfile.TemporaryDirectory() as d:
        elf, bin_ = os.path.join(d, "p.elf"), os.path.join(d, "p.bin")
        subprocess.run(["riscv64-unknown-elf-gcc", "-march=rv32im", "-mabi=ilp32", "-Os", "-nostdlib", "-ffreestanding", "-fno-builtin", "-fno-toplevel-reorder",
                        "-Wl,-Ttext=0x100000", "-Wl,--build-id=none", "-o", elf, os.path.join(HERE, "program.c")], check=True)
        subprocess.run(["riscv64-unknown-elf-objcopy", "-O", "binary", elf, bin_], check=True)
        code = open(bin_, "rb").read()
    assert len(code) <= 1024, len(code)
    return code.ljust(1024, b"\xff")


def words(code):
    return [code[i] << 8 | code[i + 1] for i in range(0, len(code), 2)]


def expected(code):
    primes = [n for n in range(2, 100) if all(n % k for k in range(2, n))]
    total = 0
    for x in code:
        total = (total << 5 & 0xFFFFFFFF | total >> 27) ^ x
    return "Primes from a borrowed flash:" + "".join(f" {n}" for n in primes) + f"\n{total}\n"


def boot(code, mhz, limit_ms=200):
    """`mhz`: the SPI clock; the processor's own is twice that. Returns what it printed and the chip's clocks."""
    b, cpu = Board(CHIP, TOP, uio_in=0xFF, ena=1), Sim(FILES, "computer")
    b.ui = 1 << 2 | 1 << 3
    flash.setup(b, words(code))
    bit = 10 / (2 * mhz) * 60                               # clocks of the chip to a bit: simpleuart's DIV + 2, at the processor's clock
    b.setup_engine(1, assemble(".wrap_target\nwait fall l0 resync\nld x 7\nnop [7]\nnop [2]\nb: in l0 [6]\njmp x-- b\npush\nwait high l0\n.wrap"), div=int(bit / 8), frac=int(bit / 8 % 1 * 256),
                   shift=R.shift_cfg(rx_bits=8, rx_lsb=True, autopull=False, autopush=False), lanein0=R.lane_in(R.ui(3), 31))
    b.write(R.glob(R.G_CTRL), 3)
    b.clock(20)
    step, start = 1000 / (2 * mhz), b.n
    at = dict(due=b.ns, clocks=0)
    cpu.resetn, cpu.miso = 0, 1

    def computer(chip):
        while at["due"] <= b.ns:
            cpu.resetn, cpu.miso = int(at["clocks"] > 10), chip.uo_out & 1
            cpu.clock()
            at["due"] += step
            at["clocks"] += 1
            b.ui = cpu.sck | cpu.mosi << 1 | cpu.csn << 2 | cpu.tx << 3
    b.every_clock.append(computer)
    text = ""
    while (b.n - start) * CLOCK_NS < limit_ms * 1e6 and text.count("\n") < 2:
        b.clock(500)
        while b.read(R.eng(1, R.E_STATUS)) >> 5 & 1:
            text += chr(b.read(R.eng(1, R.E_RXFIFO)) & 255)
    return text, b.n - start


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--mhz", type=float, default=6)
    a = a.parse_args()
    code = compiled()
    text, clocks = boot(code, a.mhz)
    print(text, end="")
    print("right" if text == expected(code) else f"WRONG, wanted {expected(code)!r}", f"after {clocks * CLOCK_NS / 1e6:.1f} ms")
