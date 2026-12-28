"""Every order of events on the wires, for the target programs. See README.md."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import i2c  # noqa: E402
import mistakes  # noqa: E402
import spi  # noqa: E402
from walk import on_the_chip  # noqa: E402

I2C = (i2c, i2c.IDLE_BUS, {"scl": 1, "sda": 0})
SPI = (spi, spi.IDLE, {"sck": 16, "mosi": 17, "cs": 18, "miso": 8})


@pytest.mark.parametrize("bus, start, pins", [I2C, SPI], ids=["i2c", "spi"])
def test_target(bus, start, pins):
    """No mistake after any sequence, and the Verilog does the same after every change."""
    p = bus.target()
    p.log = []
    situations, changes, wrong = i2c.walk(p, bus.Rules(), tuple(start), start)
    assert not wrong and changes == situations * len(start)
    assert sum(bool(words) for _, _, _, _, words, _ in p.log) >= 256          # every byte value arrived
    assert on_the_chip(p, p.log, start, pins) == changes


def test_host_that_stops():
    bus = {**i2c.IDLE_BUS, "full": 0}
    assert not i2c.walk(i2c.target(), i2c.Rules(), tuple(bus), bus)[2]


def test_another_persons_controller():
    assert not mistakes.by_core(i2c.target())


def test_the_old_programs_lose_their_place():
    old = i2c.target(i2c.OLD, True, 0xFE)
    wrong = i2c.walk(old, i2c.Rules(words=False, several=False), ("scl", "sda"), i2c.IDLE_BUS)[2]
    assert set(wrong) == {"the chip pulls SDA low outside its own acknowledge", "its address is not acknowledged"}
    assert len(spi.walk(spi.target(spi.OLD, True), spi.Rules(), tuple(spi.IDLE), spi.IDLE)[2]) == 2
    # and so they do on the Verilog
    for way in wrong.values():
        assert on_the_chip(old, i2c.path(old, way), i2c.IDLE_BUS, I2C[2]) == len(way)


def test_the_chip_can_disagree():
    """Control: the program in the chip has one more bit to a byte than the one that was walked."""
    p, q = i2c.target(), i2c.target(i2c.TARGET.replace("ld x 7", "ld x 6"))
    p.log = []
    i2c.walk(p, i2c.Rules(), tuple(i2c.IDLE_BUS), i2c.IDLE_BUS)
    with pytest.raises(AssertionError):
        on_the_chip(q, p.log, i2c.IDLE_BUS, I2C[2])
