import random
import re

import pytest

from crowd.bus import FAST, Master, draw, scaled, wave
from crowd.crowd import crowd
from crowd.study import mistake, places_to_spoil, run
from protocols import sigrok

decoder = pytest.mark.skipif(not sigrok.available(), reason="apt install sigrok-cli")


@pytest.mark.parametrize("times", (FAST, scaled(1)), ids=("400 kHz", "1 MHz"))
@pytest.mark.parametrize("devices", (1, 20, 112))
def test_random_bus(times, devices):
    for seed in range(4):
        assert run(seed, times, how_many=devices) is None


def test_early_loading_is_needed():
    """With fetch ahead it is needed from 1.5 MHz on, not from 1 MHz"""
    assert run(1, scaled(1), early=False) is None
    assert run(1, scaled(0.65), early=False) is not None
    assert run(1, scaled(0.65)) is None


def test_a_missing_instruction_is_noticed():
    every = places_to_spoil()
    assert sum(mistake(p)[1] is not None for p in every[10::9]) >= 10


@pytest.mark.parametrize("value", [1 << n for n in range(8)])
def test_controller_gives_up(value):
    """A START in the only bit of a byte in which the data line is high; then the device is spoken to again"""
    for seed in range(6):
        m = Master(crowd({0x31: [(value, 0), (0x5A, 0)]}), scaled(1), random.Random(seed))
        m.begin()
        assert m.byte(0x63)
        m.snatch()
        assert m.byte(0x62) and m.byte(1)
        m.begin()
        assert m.byte(0x63) and m.take(True) == 0x5A and m.take(False) == value
        m.end()


def test_byte_broken_off_in_its_last_bit():
    """The START then has the ninth clock, where an acknowledge would be"""
    for seed in range(20):
        m = Master(crowd({0x31: [(0x11, 0xFF), (0x5A, 0xFF)]}), scaled(1), random.Random(seed))
        m.begin()
        assert m.byte(0x62) and m.byte(0) and m.byte(0x22)
        for bit in (0, 1, 0, 1, 1, 0, 1):
            m.bit(bit)
        m.begin()
        assert m.byte(0x62) and m.byte(0)
        m.begin()
        assert m.byte(0x63) and m.take(True) == 0x22 and m.take(False) == 0x5A
        m.end()


@decoder
def test_sigrok_reads_the_same():
    rng = random.Random(3)
    devices = draw(rng, 60)
    m, said = Master(crowd(devices), scaled(1), rng), []
    for a in list(devices)[:25]:
        number = rng.randrange(256)
        m.begin()
        m.byte(a << 1)
        m.byte(number)
        m.begin()
        m.byte(a << 1 | 1)
        n = len(devices[a])
        got = [m.take(i < 2) for i in range(3)]
        assert got == [devices[a][(number + i) % n][0] for i in range(3)]
        m.end()
        said += [("Address write", a), ("Data write", number), ("Address read", a)] + [("Data read", v) for v in got]
    text = sigrok._run(wave(m), ["scl", "sda"], "i2c:scl=scl:sda=sda", "i2c", (1, 1), 20e6)
    seen = [(k.group(1), int(k.group(2), 16)) for k in (re.fullmatch(r"((?:Address|Data) (?:write|read)): (\w\w)", x) for x in text) if k]
    assert seen == said


@decoder
def test_sigrok_takes_one_for_a_clock():
    """An RTC-8564 among others: sigrok's decoder for that part reads the date"""
    clock = [0, 0, 0x30, 0x59, 0x23, 0x31, 0x04, 0x12, 0x26] + [0] * 7
    rng = random.Random(4)
    devices = {**draw(rng, 50, room=200), 0x51: [(v, 0xFF) for v in clock]}
    m = Master(crowd(devices), scaled(1), rng)
    m.begin()
    assert m.byte(0xA2) and m.byte(2)
    m.begin()
    assert m.byte(0xA3)
    assert [m.take(i < 6) for i in range(7)] == clock[2:9]
    m.end()
    text = sigrok._run(wave(m), ["scl", "sda"], "i2c:scl=scl:sda=sda,rtc8564", "rtc8564", (1, 1), 20e6)
    assert "Read date/time: 31.12.26 23:59:30" in text
