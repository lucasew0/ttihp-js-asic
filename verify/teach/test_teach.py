import random

import pytest

from plug import Loaded, R, Socket, talk, visit
from lesson import Lesson, pulses, seal
from made_up import FAMILIES, Protocol
from study import hostile
from teach import image


@pytest.mark.parametrize("i", range(16))
def test_a_strange_protocol(i):
    """Three messages after nothing but the lesson: every family, talking and listening"""
    p = Protocol("test", i, (100, 2000))
    b = Socket()
    assert visit(b, p, random.Random(i)) == [None] * 3
    assert not b.foul


def test_one_after_the_other():
    b = Socket()
    for i in random.Random(1).sample(range(500), 12):
        assert visit(b, Protocol("chain", i, (100, 1000)), random.Random(i), 1) == [None]


def test_without_a_lesson_nothing_is_understood():
    """The control: the chip that was taught another protocol of the same kind"""
    right = 0
    for i in range(8, 24):
        b = Socket()
        visit(b, Protocol("before", i, (100, 1000)), random.Random(i), 1)
        right += visit(b, Protocol("test", i, (100, 1000)), random.Random(i), 1, teach=False) == [None]
    assert right <= 1


def test_the_lesson_is_as_good_as_a_host():
    for i in range(16):
        assert visit(Loaded(), Protocol("test", i, (100, 2000)), random.Random(i)) == [None] * 3


def test_every_turned_bit_is_noticed():
    p, b, r = Protocol("test", 0, (100, 200)), Socket(), random.Random(3)
    words = Lesson(p).words
    for x in r.sample(range(16 * len(words)), 40):
        wrong = list(words)
        wrong[x // 16] ^= 1 << x % 16
        b.teach(wrong, p.rest)
        assert b.learned() == 0
    assert not b.sim.uo_out >> 6 & 1
    assert visit(b, p, r, 1) == [None]


def test_a_lesson_that_is_cut_off():
    p, b, r = Protocol("test", 0, (100, 200)), Socket(), random.Random(4)
    edges, end = pulses(Lesson(p).words)
    for _ in range(10):
        cut = r.uniform(0, end - 40 * 200)
        b.play([(t, (v, 0, 0)) for t, v in edges if t < cut])
        b.clock(3000)
        assert b.learned() == 0
    assert visit(b, p, r, 1) == [None]


def test_harmful_lessons():
    assert {hostile(("test", i)) for i in range(6)} == {("lessons", "harmless")}
    assert any(hostile(("test", i, True))[1] != "harmless" for i in range(6))     # the control


def test_no_number_means_another_pin():
    """Every value of the wiring words: W0 and strange pins are never driven"""
    b, p = Socket(), Protocol("test", 8, (100, 200))
    words = Lesson(p).words[:-2]
    r = random.Random(5)
    for _ in range(12):
        words[8], words[9], words[6] = r.getrandbits(16), r.getrandbits(16), 0xFFFF & (r.getrandbits(16) | 0x8888)
        b.allowed = sum(2 << i for i in range(3) if words[9] >> 4 * i & 4)
        b.teach(seal(words), (0, 0, 0))
        inputs = [b.read(R.eng(1, 8 + i)) >> 8 * j & 31 for i in (0, 1) for j in (0, 1)]
        assert inputs == [9 if words[8] >> 4 * i & 4 else words[8] >> 4 * i & 3 for i in range(4)]
        assert all(oe & ~0xE == 0 for _, oe in b.foul)
        assert [b.read(R.glob(R.G_PINSEL) + i) for i in range(14) if i not in (1, 2, 3, R.uo(1))] == [0] * 10


def test_the_judge():
    """A perfect sender is right, one with a moved edge or a wrong bit is not"""
    r = random.Random(6)
    for i in range(400):
        p = Protocol("judge", i)
        bits = p.message(r)
        p.off = p.jitter = 0
        wave = p.wave(bits, r)
        lanes = [[(0.0, p.rest[k])] for k in range(3)]
        for t, v in wave:
            for k in range(3):
                if v[k] != lanes[k][-1][1]:
                    lanes[k].append((t + 1000, v[k]))
        skip = 0 if p.lanes > 1 else 1
        waves = [lanes[0][skip:], lanes[1][1:], lanes[2]]
        assert p.judge(bits, *waves) is None, p.name
        other = list(bits)
        other[-1] ^= 1
        assert p.judge(other, *waves), p.name
        if p.lanes == 1:
            at = r.randrange(1, len(waves[0]))
            t, v = waves[0][at]
            waves[0][at] = t + 0.6 * p.pulse * r.choice((-1, 1)), v
            assert p.judge(bits, *waves), p.name


def test_every_family_is_there():
    assert {Protocol("x", i).family for i in range(16)} == set(FAMILIES) and image()[2] < 512 - 44


def test_a_reply_is_the_chips_own():
    """The answer comes from the host's word, not from an echo"""
    p, b, r = Protocol("test", 7, (100, 1000)), Socket(), random.Random(7)
    lesson = Lesson(p)
    assert visit(b, p, r, 1) == [None]
    assert talk(b, p, lesson, r) is None
