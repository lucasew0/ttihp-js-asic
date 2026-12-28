"""python -m pytest bet: see bet.py"""

import random

import pytest

from bet import Device, answer, device, read
import test_cores as cores

DEVICES = [Device(), Device(mode=1), Device(1, 6, 16, 2), Device(3, 7, 8, 3)]


@pytest.mark.parametrize("d", DEVICES, ids=str)
def test_every_register(d):
    """Every register in random order at 210 ns a bit (4.8 MHz), any phase of the clock, with two bits of the address still to come."""
    rng = random.Random(str(d))
    registers = [rng.getrandbits(d.data) for _ in range(1 << d.address)]
    b = device(d, 2, registers)
    order = list(range(1 << d.address)) * 2
    rng.shuffle(order)
    for a in order:
        assert read(b, d, a, 210, rng) == registers[a], a
    for period in (300, 1000, 5000):
        for a in order[:20]:
            assert read(b, d, a, period, rng) == registers[a], (a, period)


def test_without_the_bet():
    """Control: the usual way, which waits for the whole address, is wrong at that speed and right at 550 ns."""
    d, rng = Device(), random.Random(1)
    registers = [rng.getrandbits(8) for _ in range(256)]
    b = device(d, 0, registers)
    assert sum(read(b, d, a, 210, rng) == registers[a] for a in range(0, 256, 5)) < 5
    b = device(d, 0, registers)
    assert all(read(b, d, a, 550, rng) == registers[a] for a in range(0, 256, 5))


def test_sigrok_reads_the_same():
    d, rng = Device(), random.Random(2)
    registers = [rng.getrandbits(8) for _ in range(256)]
    b = device(d, 2, registers)
    b.record(clk=lambda s: s.ui_in & 1, mosi=lambda s: s.ui_in >> 1 & 1, cs=lambda s: s.ui_in >> 2 & 1, miso=lambda s: s.uo_out & 1)
    asked = [rng.randrange(256) for _ in range(20)]
    for a in asked:
        read(b, d, a, 210, rng)
    def bytes_on(wire):
        text = cores.decode(b, ("clk", "miso", "mosi", "cs"), "spi:clk=clk:miso=miso:mosi=mosi:cs=cs", f"spi={wire}-data", (0, 0, 0, 1), 240e6)
        return [int(x, 16) for x in text]
    assert bytes_on("mosi")[::2] == asked                       # two bytes to a transaction: the address, then the answer
    assert bytes_on("miso")[1::2] == [registers[a] for a in asked]


def test_three_bits_do_not_fit():
    with pytest.raises(Exception, match="store holds"):
        answer(Device(), 3)
