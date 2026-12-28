"""python -m pytest sensor: see sensor.py"""

import random

import pytest

import sensor as S
import test_cores as cores
from lib.board import R

WRITABLE = [*range(0x1D, 0x2B), 0x2C, 0x2D, 0x2E, 0x2F, 0x31, 0x38]        # ADXL345 data sheet, table 19
RESET = {0x00: 0xE5, 0x2C: 0x0A, 0x30: 0x02}


def traffic(seed, period, mode=3, n=60, duty=.5):
    """Made-up registers and reads, runs, writes and transactions that end in the middle. Returns the number of wrong reads."""
    rng = random.Random(seed)
    now = [rng.getrandbits(8) for _ in range(64)]
    writable = {a for a in range(64) if rng.random() < .6}
    b, wrong = S.sensor(now, writable, mode), 0
    how = dict(mode=mode, duty=duty)
    for _ in range(n):
        kind, count = rng.random(), rng.choice((1, 1, 2, 3, 6))
        a = rng.randrange(65 - count)
        if kind < .6:
            wrong += S.read(b, a, count, period, rng, **how) != now[a:a + count]
        elif kind < .8:
            values = [rng.getrandbits(8) for _ in range(min(count, 3))]
            S.write(b, a, values, period, rng, pause=20000, **how)
            for i, v in enumerate(values):
                if a + i in writable:
                    now[a + i] = v
        else:                                                              # cut short, before anything is written
            S.transfer(b, [rng.getrandbits(8), rng.getrandbits(8)], period, rng, bits=rng.randrange(16), pause=2000, **how)
    whole = [S.read(b, a, 8, period, rng, **how) for a in range(0, 64, 8)]
    return wrong + (sum(whole, []) != now)


@pytest.mark.parametrize("mode", range(4))
def test_made_up_sensors(mode):
    for seed in range(3):
        assert traffic(f"{mode}{seed}", 200, mode) == 0
    assert traffic(f"{mode}slow", 1370, mode) == 0
    assert traffic(f"{mode}uneven", 200, mode, duty=.4) == traffic(f"{mode}uneven", 200, mode, duty=.6) == 0


def test_limit():
    """Control: the test notices when it gets too fast."""
    assert traffic("limit", 180) > 5


def test_adxl345():
    """The steps of Analog Devices' quick start guide (AN-1077) from another person's SPI controller at the sensor's full speed of 5 MHz."""
    b = cores.bench("bench_spi_fast", ["spi-master/Verilog/source/SPI_Master_With_Single_CS.v", "spi-master/Verilog/source/SPI_Master.v"])
    now = [RESET.get(a, 0) for a in range(64)]
    S.setup(b, now, WRITABLE)
    got, asked, answers = cores.collect(b, "rx_valid", "rx_data"), [], []
    b.clock(200)
    b.record(clk=lambda s: s.wire_clk, mosi=lambda s: s.wire_mosi, miso=lambda s: s.wire_miso, cs=lambda s: s.wire_cs)

    def talk(*sent, pause=60):
        got.clear()
        b.sim.tx_count = len(sent)
        for v in sent:
            b.until(lambda s: s.tx_ready, 1000)
            b.sim.tx_data, b.sim.tx_valid = v, 1
            b.clock()
            b.sim.tx_valid = 0
            b.clock()
        b.until(lambda s: s.wire_cs, 1000)
        b.clock(pause)
        asked.extend(sent)
        answers.extend(got)
        return got[1:]
    assert talk(0x80, 0) == [0xE5]                                          # who are you
    for register, value in ((0x31, 0x0B), (0x2D, 0x08), (0x2E, 0x80)):      # 16 g in full resolution, measure, interrupt when there is data
        talk(register, value, pause=600)
        now[register] = value
    talk(0x00, 0x12, pause=600)                                             # the name can't be written
    assert talk(0xC0 | 0x2C, 0, 0, 0, 0, 0, 0) == now[0x2C:0x32]
    rng = random.Random(1)
    for _ in range(10):
        sample = [rng.getrandbits(8) for _ in range(6)]                     # x, y, z
        S.update(b, now, 0x32, sample)
        assert talk(0xC0 | 0x32, *[0] * 6) == sample
        assert talk(0x80 | 0x34, 0) == sample[2:3]
    assert talk(0x80, 0) == [0xE5]
    edges = [t for t, v in b.waves["clk"] if v]
    assert min(c - a for a, c in zip(edges, edges[1:])) == pytest.approx(200, abs=.1)
    for wire, seen in (("mosi", asked), ("miso", answers)):
        text = cores.decode(b, ("clk", "miso", "mosi", "cs"), "spi:clk=clk:miso=miso:mosi=mosi:cs=cs:cpol=1:cpha=1", f"spi={wire}-data",
                            (1, 0, 0, 1), 240e6)
        assert [int(x, 16) for x in text] == seen


def test_too_little_rest():
    """A controller that comes back too soon gets a wrong answer, but the next one is right again."""
    rng = random.Random(2)
    now = [rng.getrandbits(8) for _ in range(64)]
    b = S.sensor(now)
    wrong = 0
    for k in range(40):
        S.read(b, 5, 1, 200, rng, pause=rng.choice((100, 300, 500)))
        wrong += S.read(b, 9, 2, 200, rng, pause=5000) != now[9:11]
        a = rng.randrange(60)
        assert S.read(b, a, 3, 200, rng, pause=1000) == now[a:a + 3], k
    assert wrong > 10                                                       # control: it was too soon
    assert b.read(R.SRAM_BASE + S.HIGH, 100) == S.image(now, ())[:100]
