"""Eight devices on one wire that can't hear each other"""

import random

import party
import pytest
from party import COPIES, PPM, ROUNDS, mean, shout, talker, wire
from periods import ROOM, find, holds, worst
from shout import Collector, Sender, packet, pause


def test_the_rounds_are_proved_and_the_chip_can_pause_so_long():
    assert ROUNDS == [pause(t)[1] for t in find(8, PPM)] and holds(ROUNDS, COPIES, PPM) is None
    assert holds([ROUNDS[0], ROUNDS[0] + ROOM], COPIES, PPM) is not None and holds(ROUNDS, COPIES + 5, 10 * PPM) is not None


@pytest.mark.parametrize("seed", range(3))
def test_the_proof_by_trying(seed):
    """Two devices whose clocks wander within the limit, any moment: never two shouts of eight spoilt. The control are rounds that `holds` refuses"""
    r = random.Random(seed)

    def spoilt(a, b):
        e = PPM * 1e-6
        mine, other, t = [0.0], [], -r.uniform(0, 2) * b
        for _ in range(COPIES - 1):
            mine.append(mine[-1] + a * (1 + r.choice((-e, e, r.uniform(-e, e)))))
        while t < mine[-1] + ROOM:
            other.append(t)
            t += b * (1 + r.choice((-e, e, r.uniform(-e, e))))
        return sum(any(abs(x - y) < ROOM for y in other) for x in mine)
    assert max(spoilt(*r.sample(ROUNDS, 2)) for _ in range(20000)) == 1
    assert max(spoilt(ROUNDS[0], ROUNDS[0] + ROOM // 2) for _ in range(20000)) > 1


@pytest.mark.parametrize("i", range(3))
def test_a_sender(i):
    """What the device says goes out eight times, one round apart to the clock, just as the formula has it"""
    p, lesson = talker("sender", i)
    r = random.Random(i)
    s, m = Sender(i, ROUNDS[i], lesson), p.message(r)
    waves = [(50 + max(0, t) * 0.06, v) for t, v in p.wave(m, r)]
    edges = s.run(waves, int(waves[-1][0]) + 9 * ROUNDS[i])
    held = [(a, b) for (a, down), (b, _) in zip(edges, edges[1:]) if down]
    ws = [s.read(s.names["PACK"] + k) for k in range(6)]
    assert ws == packet(i, 1, ws[1:5]) and lesson.got(ws[1:1 + p.count]) == m
    assert held[:96 * COPIES] == [x for k in range(COPIES) for x in shout(ws, held[0][0] + k * ROUNDS[i])]


def close(gap, slow, r, pairs=5):
    """Pairs of packets whose beginnings are `gap` clocks apart -> how many arrived of each"""
    c, held, t = Collector(), [], 500.0
    for k in range(pairs):
        for who in (1, 2):
            held += shout(packet(who, k + 1, [r.choice((0, 0xFFFF, r.getrandbits(16))) for _ in range(4)]), t + r.random(), 1 + r.uniform(-1e-3, 1e-3), slow)
            t += gap
        t += 3000
    c.play([(at + c.n, v) for at, v in wire(held)], int(t) + c.n + 3000)
    return c.read(c.names["HEARD"], 16)[1:3]


def test_how_close():
    """With edges up to 80 ns slow and any words the collector needs no more than ROOM, and 3,900 are too few"""
    r = random.Random(1)
    assert all(close(ROOM - 4, slow, r) == [5, 5] for slow in (0, 1.5, party.SLOW, 5) for _ in range(3))
    assert close(3900, 0, r) != [5, 5] and close(ROOM, 7, r) != [5, 5]


@pytest.mark.parametrize("i", range(4))
def test_the_meanest_moments(i):
    assert mean("test", i) == (True, 1)                      # seven of eight spoilt, as planned, and one is enough


def test_controls():
    assert mean("test", 0, copies=COPIES - 1) == (False, 0)
    assert mean("test", 0, rounds=[ROUNDS[3]] * 8) == (False, 0)


def test_worst_is_what_it_says():
    r = random.Random(3)
    begins = worst(ROUNDS, 2, COPIES, r)
    hit = [a for a in range(COPIES) if any(abs((a * ROUNDS[2] - x) % t) < ROOM or abs((x - a * ROUNDS[2]) % t) < ROOM
                                           for k, (x, t) in enumerate(zip(begins, ROUNDS)) if k != 2)]
    assert len(hit) == COPIES - 1


def test_a_device_that_talks_faster_than_the_wire():
    """Whatever is shouted is a whole message, shouted eight times, and the last one always gets its turn"""
    p, lesson = talker("sender", 1)
    r, at, plan, ms = random.Random(9), 100, [], []
    s = Sender(5, ROUNDS[0], lesson)
    for _ in range(9):
        ms.append(p.message(r))
        wave = [(at + max(0, t) * 0.06, v) for t, v in p.wave(ms[-1], r)]
        plan += wave
        at = wave[-1][0] + 0.18 * p.period + r.uniform(2000, 3 * ROUNDS[0])
    edges = s.run(plan, int(at) + 18 * ROUNDS[0])
    c = Collector()
    held, got = [(a, b) for (a, down), (b, _) in zip(edges, edges[1:]) if down], []
    waves = [(t + c.n + 300, v) for t, v in wire(held)]
    c.play(waves)
    while c.n < waves[-1][0] + 5000:
        c.clock(ROUNDS[0] // 2)
        got += [(n, lesson.got(ws[:p.count])) for _, n, ws in c.news()]
    assert [n for n, _ in got] == list(range(1, len(got) + 1)) and 2 <= len(got) < 9
    where = [ms.index(m) for _, m in got]
    assert where == sorted(where) and where[-1] == 8
