"""The checks for a chip from the factory, tried on simulated ones: a good chip whose host keeps its own time, and broken chips."""

import os
import random
import shutil

import pytest

import world
from checks import check, run
from design import CHIP, TOP
from lib.sim import Sim

BREAKS = [("braavos_bit_engine.v", "lane_val[gi] ^ l_invo[gi]", "lane_val[gi]"), ("braavos_byte_engine.v", "alu = {1'b0, vd} - {1'b0, vs}", "alu = {1'b0, vd} + {1'b0, vs}"),
          ("project.v", "ui_s2[4:0]", "{1'b0, ui_s2[3:0]}")]


class Real(world.Board):
    """A chip on a table: the host's clock and pauses have nothing to do with the chip's clock."""

    def __init__(self, seed, files=None):
        self.r = random.Random(seed)
        super().__init__()
        if files:
            self.chip = Sim(files, TOP)
            self.chip.ena = 1
        self.half = 4

    def reset(self):
        self.clock(5 + self.r.randrange(9), rst_n=0)
        self.clock(5 + self.r.randrange(9))

    def pins(self, uio, ui):
        self.uio, self.ui = uio, ui

    def wait(self, n):
        self.clock(n + self.r.randrange(200))

    def spi_bytes(self, data):
        pause = lambda: self.clock(self.half + self.r.choice((0, 0, 1, 2, 5)))
        self.spi, out = 0, []
        pause()
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                self.spi = world.SI * (byte >> i & 1)
                pause()
                v = v << 1 | self.chip.uo_out >> 7
                self.spi |= world.SCK
                pause()
                self.spi &= ~world.SCK
            out.append(v)
        pause()
        self.spi = world.CS
        pause()
        return out

    def play(self, steps):
        return run(steps, self.reset, self.pins, self.wait, self.spi_bytes)


@pytest.mark.parametrize("kind", ["registers", "inputs", "random", "wide", "busy", "listen", "slow"])
def test_good_chip(kind):
    """The numbers do not depend on when the host asks."""
    chip = Real(kind)
    for k in range({"registers": 1, "inputs": 2, "slow": 1}.get(kind, 12)):
        assert chip.play(check(kind, "test", k)) == []


def test_the_stop_matters():
    """Control: when the host stops the engines instead of the byte-engine, the numbers of the pins are chance."""
    steps = check("random", "test", 0)
    at = max(i for i, s in enumerate(steps) if s[0] == "spi" and s[1].startswith("020000"))
    load = bytes.fromhex(steps[at][1])
    stop = load.rindex(b"\x72\x80\xf0\x01")                     # out r1, GCTRL; halt
    steps[at][1] = (load[:stop] + b"\xf0\x00\xf0\x01").hex()
    after = next(i for i, s in enumerate(steps) if s[0] == "spi" and s[2] is not None)
    steps.insert(after, ["spi", "02808000f0", None])
    seen = [Real(s).play(steps)[-2:] for s in range(3)]
    assert seen[0] != seen[1] != seen[2]


@pytest.mark.parametrize("file, old, new", BREAKS)
def test_broken_chip(tmp_path, file, old, new):
    files = [shutil.copy(f, tmp_path) for f in CHIP]
    path = os.path.join(tmp_path, file)
    text = open(path).read()
    assert old in text
    open(path, "w").write(text.replace(old, new, 1))
    chip = Real(1, files)
    assert any(chip.play(check(kind, "test", k)) for k in range(4) for kind in ("inputs", "random", "wide", "busy", "listen"))


def test_a_late_gate(tmp_path):
    """Bit 4 of the address an engine fetches from rises one clock too late. Only `wide` has programs that long."""
    files = [shutil.copy(f, tmp_path) for f in CHIP]
    path = os.path.join(tmp_path, "project.v")
    text = open(path).read()
    old = "      braavos_store u_store ("
    assert old in text and ".raddr(e_running[gs] ? e_pc[gs][4:0]" in text
    text = text.replace(old, "      reg was;\n      always @(posedge clk) was <= e_pc[gs][4];\n" + old, 1)
    open(path, "w").write(text.replace("? e_pc[gs][4:0]", "? {e_pc[gs][4] & was, e_pc[gs][3:0]}", 1))
    chip = Real(1, files)
    assert any(chip.play(check("wide", "test", k)) for k in range(2))
    assert not any(chip.play(check(kind, "test", k)) for k in range(2) for kind in ("random", "busy", "listen"))
