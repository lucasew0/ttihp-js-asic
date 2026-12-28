"""The chip against the same counting in Python, and what it must and must not notice"""

import random

import pytest

from touch import buses, study, touch


def listen(edges, often=4, **kw):
    """Plays a bus to the chip and reads the news in one of `often` pauses"""
    b, told = touch.touch(**kw), []
    b.every_clock.append(lambda s: s.uio_oe and pytest.fail("the chip drives the bus"))
    for level, clocks in buses.levels(edges):
        b.sim.uio_in = 0xFC | (level & 1) << 1 | level >> 1
        b.clock(clocks)
        if level == 3 and clocks > 140 and b.n % often == 0:
            told += touch.news(b)
    b.clock(400)
    return b, told + touch.news(b)


@pytest.mark.parametrize("seed", range(8))
def test_same_as_python(seed, monkeypatch):
    rng = random.Random(seed)
    kept = []
    monkeypatch.setattr(buses, "levels", lambda edges, real=buses.levels: kept.append(edges) or real(edges))
    study.bus(seed, rng.choice((None, "device", "wire")), rng.choice((60, 150)), 30, 30)
    monkeypatch.undo()
    b, told = listen(kept[0])
    c = buses.count(buses.levels(kept[0]))
    assert told == c.news
    want = {a: tuple(c.known.get((a, k), 0) * touch.UNIT for k in (False, True)) for a in c.seen | {0}}
    assert touch.known(b) == want


def talk(w, delay, messages):
    for n in range(messages):
        w.message(0x40, [w.rng.getrandbits(8) for _ in range(4)], delay, n & 1)


@pytest.mark.parametrize("what, by, news", [("device", 0, []), ("device", 100, [(0x40, "pull"), (0x40, "letgo")]), ("wire", 50, [(0, "letgo"), (0x40, "letgo")])])
def test_notices(what, by, news):
    w = buses.Bus(random.Random(5), rise=buses.rising(2200, 100))
    talk(w, 300, 120)
    if what == "wire":
        w.rise = buses.rising(2200, 100 + by)
    talk(w, 300 + (by if what == "device" else 0), 120)
    told = listen(w.edges)[1]
    assert told[0] == (0x40, "new") and sorted(set(told[1:])) == sorted(news)


def test_quiet_and_small_changes():
    """300 ns in the middle of other limits: no alarm on 30 buses where nothing happens, all of 30 devices that differ by 60 ns"""
    assert not any(study.bus(s, before=100, after=0) for s in range(30))
    assert all((study.DEVICE, "pull") in study.bus(s, "device", 60) for s in range(30))


def test_room_for_62_devices():
    w = buses.Bus(random.Random(6), rise=100)
    for n in range(2):
        for a in range(8, 78):
            w.message(a, [n], 200, 0)
    b, told = listen(w.edges, often=1)            # so many at once don't fit in the mailbox
    assert sorted(touch.known(b)) == [0, *range(8, 70)]
    assert [a for a, k in told if k == "new"] == list(range(8, 70))
