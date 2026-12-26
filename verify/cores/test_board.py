"""The DE10-Lite design as a whole: the sensor is found, tilt moves the dot, sigrok reads the bus."""

import os

from design import SRC
from lib.board import ROOT  # noqa: F401
from lib.sim import Sim
from test_cores import decode

HERE = os.path.dirname(os.path.abspath(__file__))
FPGA = os.path.join(HERE, "..", "..", "fpga", "de10_lite")
DIGITS = {0x3F: 0, 0x06: 1, 0x5B: 2, 0x4F: 3, 0x66: 4, 0x6D: 5, 0x7D: 6, 0x07: 7, 0x7F: 8, 0x6F: 9, 0x77: 10, 0x7C: 11, 0x39: 12, 0x5E: 13, 0x79: 14, 0x71: 15}


class Wires:
    waves = {}


def test_tilt():
    files = [os.path.join(SRC, f) for f in ("project.v", "braavos_bit_engine.v", "braavos_halfedge.v", "braavos_learn.v", "braavos_fifo.v", "braavos_byte_engine.v",
                                            "braavos_crc.v", "braavos_host_spi.v")]
    files += [os.path.join(FPGA, f) for f in ("de10_lite.v", "loader.v", "fpga_cells.v")] + [os.path.join(HERE, "board.v")]
    n = len(open(os.path.join(FPGA, "boot.hex")).read().split())
    here = os.getcwd()
    os.chdir(FPGA)                                              # boot.hex is read when the model starts
    try:
        s = Sim(files, "bench_board", (f"BOOT_LENGTH={n}",))
    finally:
        os.chdir(here)
    s.key, s.sw = 3, 0
    names, last = ("clk", "mosi", "miso", "cs"), None
    b, t = Wires(), 0

    def clock(count, record=False):
        nonlocal last, t
        for _ in range(count):
            s.clock()
            t += 1
            if record:
                v = (s.wire_clk, s.wire_mosi, s.wire_miso, s.wire_cs)
                for i, name in enumerate(names):
                    if last is None or v[i] != last[i]:
                        b.waves.setdefault(name, []).append((t * 20, v[i]))
                last = v

    def digit(v):
        return DIGITS[~v & 0x7F]
    s.ax, s.ay = 0, 0
    clock(140_000)
    assert s.led == 0, "a reading during reset"
    clock(60_000, record=True)
    assert (digit(s.hex5), digit(s.hex4)) == (0xE, 5), "sensor not found"
    assert (s.power, s.format) == (8, 8)
    for x, y in ((0, 0), (256, -100), (-256, 256), (-30, 5), (0x7FF, -0x800)):
        s.ax, s.ay = x & 0xFFFF, y & 0xFFFF
        clock(280_000)
        assert digit(s.hex2) << 8 | digit(s.hex1) << 4 | digit(s.hex0) == abs(x) & 0xFFF, (x, y)
        assert s.hex3 == (0xBF if x < 0 else 0xFF)
        dot = lambda v: 1 << min(9, max(0, (v + 320) // 64))
        assert s.led == dot(x), (x, bin(s.led))
        s.key = 1
        clock(2)
        assert s.led == dot(y), (y, bin(s.led))
        s.key = 3
    seen = [int(v, 16) for v in decode(b, names, "spi:clk=clk:mosi=mosi:miso=miso:cs=cs:cpol=1:cpha=1", "spi=mosi-data:miso-data",
                                       (1, 1, 1, 1), 50e6)]
    assert 0xE5 in seen and 0x31 in seen and 0x2D in seen, seen
    rises = [a[0] for a in b.waves["clk"] if a[1]]
    assert min(q - p for p, q in zip(rises, rises[1:])) >= 200, "faster than the sensor's 5 MHz"
