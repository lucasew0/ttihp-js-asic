import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import accident  # noqa: E402
import attacks  # noqa: E402
import format as fmt  # noqa: E402
import study  # noqa: E402
from never import image, round_keys  # noqa: E402
from link import KEYS, SLOT, Alone, split  # noqa: E402


def test_cipher():
    """The example in the paper on SPECK"""
    k = [0x1918, 0x1110, 0x0908, 0x0100]
    assert fmt.schedule(k) == round_keys(k)
    assert fmt.speck(fmt.schedule(k), 0x6574, 0x694C) == (0xA868, 0x42F2)


def test_fits():
    assert image(*KEYS, False, 0)[3] <= 512


@pytest.mark.parametrize("code", fmt.CODES)
def test_reader_reads_what_was_drawn(code):
    r = random.Random(1)
    for f in [f for f in attacks.every_format() if f.code == code]:
        words = [r.getrandbits(16) for _ in range(3)]
        assert fmt.judge(f, fmt.draw(f, words), 0, 0) == words
        late = fmt.draw(f, words)
        k = r.randrange(6, len(late) - 1)
        late[k] = late[k][0] + 1, *late[k][1:]
        assert isinstance(fmt.judge(f, sorted(late, key=lambda e: e[0]), 0, 0), str) or fmt.edges_of(f, late, 0) == fmt.edges_of(f, fmt.draw(f, words), 0)


@pytest.mark.parametrize("seed", range(4))
def test_two_chips(seed):
    *_, right, _, (slots, exact, wrong, seen) = study.one(("clean", seed, 15))
    assert right and not wrong and exact == 2 * slots and slots > 25


def test_reader_needs_the_key():
    t = study.Talk(5, 6)
    assert t.until(60)
    t.keys[0][3] ^= 1
    slots, exact, wrong, _ = study.judge(t)
    assert exact <= slots // 8


@pytest.mark.parametrize("ppm", [-200, 200])
def test_crystals(ppm):
    """Long enough that a slave that doesn't follow would be a slot's whole reserve away"""
    t = study.Talk(6, 110, ppm)
    assert t.until(260)
    marks = [m for m, _ in split(t.link.wave, t.link.begin)]
    assert len(marks) > 200 and all(abs((m - marks[0] + SLOT // 2) % SLOT - SLOT // 2) < 40 for m in marks)


def test_noise():
    assert study.one(("noise", 7, 10))[2]


@pytest.mark.parametrize("seed", [10, 11, 12])
def test_cut(seed):
    assert study.one(("cut", seed, 400))[2]


def test_cut_and_crystals_apart():
    """300 slots at 200 ppm: they are no longer in step, only waiting in the future helps"""
    assert study.one(("cut", 13, 1000), ppm=200)[2]


@pytest.mark.parametrize("seed", [20, 21])
def test_wrong_key(seed):
    assert study.one(("key", seed, 4))[2]


@pytest.mark.parametrize("kind", ["replay", "guess", "informed", "turn"])
def test_attack(kind):
    *_, out = attacks.attack((kind, 30, 40, ""))
    assert not any(believed for _, believed in out)
    assert kind == "turn" or sum(arrived for arrived, _ in out) < 8


@pytest.mark.parametrize("kind,control", [("replay", "fixed believe"), ("guess", "fixed believe"), ("turn", "believe")])
def test_control(kind, control):
    *_, out = attacks.attack((kind, 31, 20, control))
    assert all(arrived and believed for arrived, believed in out)


def test_header():
    """A header with a bit that means nothing is refused, even with the right tag: 13 more bits for a forger to guess"""
    r, x = attacks.start(32)
    for bit in range(16):
        assert x.play(x.real(1 << bit))[0] == (bit < 3), bit
        assert x.play(x.real(4))[0]


def test_slave_understands_the_reader():
    """The master is Python here, every word arrives"""
    x, r = Alone(slot=0xFFF0), random.Random(3)
    words = [r.getrandbits(16) for _ in range(40)]
    for i, w in enumerate(words):
        assert x.play(x.real(1 | (i & 1) << 1 | 4, w))[0]
    assert x.heard == words
    assert split([(0, 7)]) == []


def test_accident():
    """Every bit of the two checks, and each of their instructions left out: none lets a stranger's word through (the whole program: accident.py)"""
    at = {}
    accident.image([0] * 4, [0] * 4, True, 0, places=at)
    found = accident.every(3, [at["next"] + 5, *range(at["open"] + 11, at["open"] + 15), at["bad"] - 6])
    assert len(found) == 6 * 17 and "master" in found.values() and "stranger" not in found.values()


def test_accident_control():
    """A slave that believes everything hands the stranger's word to its host"""
    x, r = accident.begin(5, believe=True)
    assert accident.accident(x, x.b.sim.snapshot(), 0, x.code[0], r) == "stranger"
