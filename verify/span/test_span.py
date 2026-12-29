import random

import pytest
from cut import far, near, one, say  # isort: skip  (first: it sets the paths)
from cut import Lesson, Protocol
import span
from span import FIRMWARE, NONE, Cable, Speaker, image
from harmless_span import walk


def speaker(i, metres, **k):
    p = Protocol("steady", 8 + i, (1000, 2000))
    lesson = Lesson(p)
    b = Speaker(lesson, Cable(metres, **k))
    b.allowed = 0xE
    b.teach(lesson.words, p.rest)
    return b, random.Random(i)


def words(b, r, n):
    out = []
    for _ in range(n):
        bad, ws = say(b, r)
        assert bad is None
        out += ws
    return out


@pytest.mark.parametrize("i", [0, 1, 2, 3, 4, 5, 6, 11])
def test_length_and_cut(i):
    p, best, metres, cut, said, then, how = one("t", i)
    assert how["message"] and not how["early"]
    assert not best or how["length"] and how["cut"]


def test_the_cable_does_what_a_wire_does():
    """A third, then the echo of the open end on top; and the other end rises after the way there"""
    c = Cable(50, loss=1.0)
    c.edge(1000.0, 1)
    seen = [(t, c.at(t), round(c.level, 3)) for t in (999, 1001, 1499, 1501)]
    assert seen == [(999, 0, 0.0), (1001, 0, 0.333), (1499, 0, 0.333), (1501, 1, 0.778)]
    assert far(Cable(50), 0, [(1000.0, 1)]) == [(1250.0, 1)]


def test_a_steady_cable_says_nothing_more_and_a_repaired_one_is_noticed():
    b, r = speaker(1, 60)
    first = words(b, r, 20)
    assert len(first) == 1 and near(first[0], 60)
    b.cable.metres = 20
    cut = words(b, r, 2)
    assert len(cut) == 1 and near(cut[0], 20)
    b.cable.metres = 60
    again = words(b, r, 17)
    assert len(again) == 1 and near(again[0], 60)


def test_a_short_has_no_echo():
    b, r = speaker(0, 40)
    b.cable.end = -1.0
    said = [w for _ in range(9) for w in say(b, r)[1]]          # (the device gets nothing, so nobody asks whether the message is right)
    assert said == [NONE]


@pytest.mark.parametrize("i", [0, 3])
def test_noise(i):
    b, r = speaker(i, 45, noise=0.05, seed=i)
    said = [w for _ in range(12) for w in say(b, r)[1]]
    assert len(said) == 1 and near(said[0], 45)


@pytest.mark.parametrize("wrong", [("addi r5, r5, 16", "addi r5, r5, 15"), ("ldi  r3, 0\nis:", "ldi  r3, 1\nis:")])
def test_a_program_with_a_mistake_is_noticed(wrong, monkeypatch):
    assert FIRMWARE.count(wrong[0]) == 1
    monkeypatch.setattr(span, "FIRMWARE", FIRMWARE.replace(*wrong))
    b, r = speaker(1, 80)
    said = words(b, r, 4)
    b.cable.metres = 50
    said += words(b, r, 4)
    assert not (len(said) == 2 and near(said[0], 80) and near(said[1], 50))


def test_no_echo_can_break_the_program():
    w = walk()
    w.all()
    assert w.instructions == set(range(len(image()[0]))) - set(w.rules.data)
