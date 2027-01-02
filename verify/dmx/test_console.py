"""The chip between a lighting program and its lamps, judged by a line that knows ANSI E1.11 (line.py) and nothing of the sender."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import console
import line as E111

from console import message

BAUDS = (57600, 115200, 250000, 500000, 1000000)
PARAMETERS, NUMBER = bytes.fromhex("7e0305004401110428e7"), bytes.fromhex("7e0a040002012720e7")


def universe(rng, n):
    return [0] + [rng.choice((0, 255, 0x7E, 0xE7, rng.randrange(256))) for _ in range(n)]


def play(data, baud, rest, error=0.0, pause=lambda: 0, **how):
    c = console.Console(baud, **how)
    line, end = console.serial(data, baud * (1 + error), 2000, pause)
    c.run(line, end + rest)
    return c


def sent(c):
    """What was on the line: every frame, the last one perhaps cut."""
    return [(slots, whole) for _, slots, whole in E111.frames(c.wire, c.b.ns)]


def told(c, baud):
    return E111.answers(c.answer, c.b.ns, baud)


@pytest.mark.parametrize("seed", range(20))
def test_a_universe_goes_out_over_and_over(seed):
    rng = random.Random(f"one{seed}")
    baud, n = BAUDS[seed % 5], rng.choice((1, 8, 22, 23, 24, rng.randint(24, 100), rng.randint(24, 100)))
    u = universe(rng, n)
    c = play(message(6, u), baud, 20e6, rng.uniform(-.02, .02), lambda: rng.choice((0, 0, rng.uniform(0, 50_000))))
    got = sent(c)
    assert len(got) >= 4 and all(s == u for s, whole in got[:-1]) and u[:len(got[-1][0])] == got[-1][0]
    assert told(c, baud) == b""


def test_all_512_channels_at_44_frames_a_second():
    u = universe(random.Random("all"), 512)
    c = play(message(6, u), 1000000, 70e6)
    f = E111.frames(c.wire, c.b.ns)
    assert [x[1] for x in f[:3]] == [u] * 3
    assert 43.8 < 1e9 / (f[1][0] - f[0][0]) < 44


def in_order(film, got):
    """Every slot shows one of the films' values, never an older one after a newer one."""
    at = [0] * len(film[0])
    for slots, whole in got:
        for k, v in enumerate(slots):
            later = [i for i in range(at[k], len(film)) if film[i][k] == v]
            assert later, (k, v)
            at[k] = later[0]


@pytest.mark.parametrize("seed", range(20))
def test_a_moving_light(seed):
    """Messages as fast as the line goes: each channel has its old or its new value, and the last message stays."""
    rng = random.Random(f"film{seed}")
    baud, n = BAUDS[seed % 5] if seed < 10 else rng.randint(200_000, 320_000), 512 if seed in (4, 8) else rng.randint(24, 80)
    film = [[0] + [(k * 7 + i * 31) & 255 for k in range(n)] for i in range(8)]                 # all values of a slot differ
    c = play(b"".join(message(6, u) for u in film), baud, 50e6 if n == 512 else 9e6, rng.uniform(-.01, .01))
    got = sent(c)
    in_order(film, got)
    assert [s for s, whole in got if whole][-1] == film[-1]
    assert {len(s) for s, whole in got if whole} == {n + 1}


@pytest.mark.parametrize("seed", range(6))
def test_the_universe_changes_its_size(seed):
    rng = random.Random(f"size{seed}")
    sizes = [rng.randint(24, 90) for _ in range(4)]
    film = [universe(rng, n) for n in sizes]
    line, t = [], 2000
    for u in film:
        more, t = console.serial(message(6, u), 500000, t)
        line, t = line + more, t + 12e6
    c = console.Console(500000).run(line, t)
    whole = [s for s, w in sent(c) if w]
    assert {len(s) for s in whole} <= {n + 1 for n in sizes}
    at = [whole.index(u) for u in film]
    assert at == sorted(at) and whole[-1] == film[-1]


@pytest.mark.parametrize("seed", range(6))
def test_the_computer_asks_while_light_goes_out(seed):
    rng = random.Random(f"ask{seed}")
    baud = BAUDS[seed % 5]
    u, v = universe(rng, 40), universe(rng, 40)
    c = play(message(3) + message(6, u) + message(10) + message(3) + message(6, v), baud, 12e6)
    assert told(c, baud) in (PARAMETERS + NUMBER + PARAMETERS, PARAMETERS + PARAMETERS + NUMBER)
    assert [s for s, whole in sent(c) if whole][-1] == v


@pytest.mark.parametrize("ask", [3, 10, 5, 77])
def test_a_question_leaves_the_light_alone(ask):
    u = universe(random.Random("calm"), 30)
    c = play(message(6, u) + bytes(200) + message(ask), 500000, 12e6)
    f = E111.frames(c.wire, c.b.ns)
    assert len(f) > 8 and all(s == u for _, s, whole in f[:-1])
    assert all(b[0] - a[0] < 1.6e6 for a, b in zip(f, f[1:])) and c.b.ns - f[-1][0] < 1.6e6


@pytest.mark.parametrize("before", [
    b"\0\xff\xe7", b"\x7e", message(5, b"\0\1\2"), message(4, bytes(range(200)) + b"\x7e\6\1\0\1\xe7"), message(9), message(6, bytes(514)), message(6, bytes(600)),
    b"\x7e\6\xff\xff", b"\x7e\6\x59\2", message(77), message(6, b""), b"\x7e\x0a\0\0\0", message(99, b"\x7e" * 30)], ids=range(13))
def test_what_is_no_message_for_the_chip(before):
    u = universe(random.Random("other"), 30)
    c = play(before + (bytes(4) + b"\xe7" if before == b"\x7e" else b"") + message(6, u), 500000, 6e6)
    assert {tuple(s) for s, whole in sent(c) if whole} == {tuple(u)}
    assert told(c, 500000) == b""


def test_nothing_goes_out_before_the_first_universe():
    c = play(message(10), 250000, 5e6)
    assert [v for _, v in c.wire if v is not None] == [1] and told(c, 250000) == NUMBER


# ---- the line that judges --------------------------------------------------------------------------------------------------------------------

def wave(slots, bit=4000.0, low=92_000, mark=12_000, pad=1_300_000, stop=2, again=2):
    """A frame made here, `again` times, `pad` from break to break at least -> wire, end"""
    wire, t = [(0.0, 1)], 50_000.0
    for _ in range(again):
        begin = t
        wire += [(t, 0), (t + low, 1)]
        t += low + mark
        for b in slots:
            for k, v in enumerate([0] + [b >> i & 1 for i in range(8)] + [1] * stop):
                if wire[-1][1] != v:
                    wire.append((t + k * bit, v))
            t += (9 + stop) * bit
        t = max(t, begin + pad)
    return wire, t


def test_the_line_takes_what_the_standard_allows():
    for how in ({}, {"bit": 3921}, {"bit": 4079}, {"low": 900_000}, {"mark": 400_000, "low": 176_000}, {"pad": 1_204_000}, {"pad": 900_000_000}):
        got = E111.frames(*wave([0, 1, 128, 255, 0, 85], **how))
        assert [f[1] for f in got] == [[0, 1, 128, 255, 0, 85]] * 2, how


@pytest.mark.parametrize("how", [{"bit": 3900}, {"bit": 4100}, {"bit": 2000}, {"bit": 8000}, {"low": 88_000}, {"low": 60_000}, {"mark": 8_000}, {"pad": 0},
                                 {"pad": 1_196_000}, {"pad": 1_100_000_000}, {"stop": 1}, {"low": 1_000_000_000}], ids=str)
def test_the_line_refuses(how):
    with pytest.raises(E111.Refused):
        E111.frames(*wave([0, 1, 128, 255, 0, 85], **how))


def test_the_line_refuses_513_channels_and_a_loose_wire():
    with pytest.raises(E111.Refused, match="512"):
        E111.frames(*wave([0] * 514))
    wire, end = wave([0, 1, 2])
    for t in (10_000, 100_000, 160_000):
        with pytest.raises(E111.Refused, match="nobody"):
            E111.frames(sorted(wire + [(t, None), (t + 1000, 0)], key=lambda x: x[0]), end)


def test_a_recording_may_stop_anywhere():
    rng = random.Random("cut")
    u = universe(rng, 30)
    wire, end = wave(u, again=3, pad=1_500_000)
    for _ in range(300):
        stop = rng.uniform(60_000, end)
        got = E111.frames([x for x in wire if x[0] <= stop], stop)
        assert all(u[:len(s)] == s and (s == u or not whole) for _, s, whole in got)


# ---- mistakes in the program ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("old, new", [
    ("cmpi r4, 28 ", "cmpi r4, 9 "),                            # breaks too close
    ("andi r7, 255\n        shli r1, 8", "ldi r7, 0\n        shli r1, 8"),                       # the other half of the word lost
    ("lowhalf: shri r7, 8", "lowhalf: shri r7, 9"),
    ("bcs short", "bcs even"), ("addi r1, r1, -5", "addi r1, r1, -6"), ("cmpi r4, 4\n", "cmpi r4, 2\n")], ids=range(6))
def test_mistakes_are_found(old, new):
    assert console.PROGRAM.count(old) == 1
    n, baud = (8, 115200) if "r4" in old or "bcs" in old else (60, 270000)         # at 270,000 baud the message and the frame run side by side
    film = [[0] + [(k * 7 + i * 31) & 255 for k in range(n)] for i in range(12)]
    with pytest.raises((E111.Refused, AssertionError, IndexError)):
        got = sent(play(b"".join(message(6, u) for u in film), baud, 9e6, text=console.PROGRAM.replace(old, new)))
        in_order(film, got)
        assert {len(s) for s, whole in got if whole} == {n + 1} and [s for s, whole in got if whole][-1] == film[-1]


def test_a_wrong_clock_is_found():
    with pytest.raises(E111.Refused):
        sent(play(message(6, bytes(30)), 500000, 6e6, div=50))
