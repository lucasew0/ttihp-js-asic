"""The DE10-Lite design as a whole: the sensor is found, tilt moves the dot, sigrok reads the bus; and the counting demo counts."""

import importlib.util
import os

import pytest

from design import SRC
from lib.board import ROOT  # noqa: F401
from lib.sim import Sim
from test_cores import decode

HERE = os.path.dirname(os.path.abspath(__file__))
FPGA = os.path.join(HERE, "..", "..", "fpga", "de10_lite")
DIGITS = {0x3F: 0, 0x06: 1, 0x5B: 2, 0x4F: 3, 0x66: 4, 0x6D: 5, 0x7D: 6, 0x07: 7, 0x7F: 8, 0x6F: 9, 0x77: 10, 0x7C: 11, 0x39: 12, 0x5E: 13, 0x79: 14, 0x71: 15}


spec = importlib.util.spec_from_file_location("board_build", os.path.join(FPGA, "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
FIRST = len(build.bytes_of(build.transfers()))


def board(folder):
    """The design with the boot.hex of this folder"""
    files = [os.path.join(SRC, f) for f in ("project.v", "braavos_bit_engine.v", "braavos_halfedge.v", "braavos_fifo.v", "braavos_byte_engine.v",
                                            "braavos_crc.v", "braavos_host_spi.v", "braavos_feeder.v")]
    files += [os.path.join(FPGA, f) for f in ("de10_lite.v", "loader.v", "loft_judge.v", "fpga_cells.v")] + [os.path.join(HERE, "board.v")]
    n = len(open(os.path.join(folder, "boot.hex")).read().split())
    here = os.getcwd()
    os.chdir(folder)                                            # boot.hex is read when the model starts
    try:
        return Sim(files, "bench_board", (f"BOOT_LENGTH={n}", f"BOOT_SECOND={FIRST}"))
    finally:
        os.chdir(here)


class Wires:
    waves = {}


def test_tilt():
    s = board(FPGA)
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


def shown(s, wrong):
    """What the six digits say: thousands of right exchanges, or the wrong ones"""
    s.sw = 0x100 | wrong
    s.settle()
    return int("".join(str(DIGITS[~h & 0x7F]) for h in (s.hex5, s.hex4, s.hex3, s.hex2, s.hex1, s.hex0)))


def test_counting():
    s = board(FPGA)
    s.key, s.sw, s.ax, s.ay = 3, 0x100, 0, 0
    clocks = 100
    s.clocks(clocks)                                            # until the switch is seen
    while shown(s, 0) < 1 and clocks < 12_000_000:              # 50 clocks are 1 us
        s.clocks(100_000)
        clocks += 100_000
        assert shown(s, 1) == 0, f"a wrong exchange in the first {clocks} clocks"
    assert shown(s, 0) == 1 and s.led >> 9 == 1                 # a thousand, all of them right
    s.key = 1                                                   # KEY1 cuts the wire
    s.clocks(200_000)
    assert shown(s, 1) > 5 and s.led >> 9 == 0
    s.key = 3
    s.clocks(20_000)
    before = shown(s, 1)
    s.sw = 0                                                    # moving SW8 starts everything anew
    s.clocks(100)
    s.sw = 0x100
    s.clocks(1_000_000)
    assert before and shown(s, 1) == 0 and s.led >> 9 == 1


def mistakes():
    loft = importlib.util.spec_from_file_location("loft_demo", os.path.join(FPGA, "../../demos/1-spec-to-wire/run.py"))
    module = importlib.util.module_from_spec(loft)
    loft.loader.exec_module(module)
    return {k: v for k, v in module.MISTAKES.items() if "ldi  r1, 25" in v.get("code", "ldi  r1, 25") and not {"tick", "lane"} & set(v)}


@pytest.mark.parametrize("name", mistakes())
def test_counting_notices(name, tmp_path):
    (tmp_path / "boot.hex").write_text("".join(f"{b:03x}\n" for b in build.bytes_of(build.transfers()) + build.bytes_of(build.counting(**mistakes()[name]))))
    s = board(tmp_path)
    s.key, s.sw, s.ax, s.ay = 3, 0x100, 0, 0
    s.clocks(2_000_000)
    assert shown(s, 1) > 0, "nothing noticed"
