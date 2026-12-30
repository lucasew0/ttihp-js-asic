"""Does a listener hear every message that a device may send?"""

import random

import pytest
from hear import Lesson, certain, check, replay
from made_up import Protocol
from survey import chip, refused


def device(i, seed="q1", span=(40, 150)):
    return Protocol(seed, i, span)


@pytest.mark.parametrize("i", [0, 2, 3, 4, 5, 6, 17])
def test_the_search_runs_the_same_engine_as_the_golden_model(i):
    """Clock by clock on the way to some situations, for every kind of protocol"""
    p = device(i)
    lesson = Lesson(p)
    for probe in range(1, 6):
        v = check(p, lesson, 1, probe=probe)
        assert v.word == "proved" and len(v.path) > 1
        replay(p, lesson, v)


def changed(p, old, new):
    lesson = Lesson(p)
    assert old in lesson.lines
    lesson.lines = [new if x == old else x for x in lesson.lines]
    return lesson


def test_programs_with_a_mistake_are_refused():
    for i, old, new in ((0, "nop", "nop [1]"), (2, "wait rise l0 resync", "wait rise l0"), (3, "wait rise l0 resync", "wait rise l0"), (6, "wait rise l1", "wait fall l1")):
        p = device(i)
        flipped = old if old in Lesson(p).lines else old.replace("rise", "FALL").replace("fall", "rise").replace("FALL", "fall")
        other = new if flipped == old else new.replace("rise", "FALL").replace("fall", "rise").replace("FALL", "fall")
        assert check(p, Lesson(p)).word == "proved" and check(p, changed(p, flipped, other)).word == "refuted", i


def test_a_wrong_speed_is_refused():
    p = device(0)
    lesson = Lesson(p)
    lesson.tick *= 1.08
    assert check(p, lesson).word == "refuted"


@pytest.mark.parametrize("i", [1, 18, 144, 256])
def test_the_chip_hears_a_refused_message_wrongly_and_random_ones_do_not_show_it(i):
    p = device(i)
    lesson = Lesson(p)
    v = check(p, lesson)
    golden = replay(p, lesson, v)[-1]
    n, should = len(golden), int(v.why.split(" is ")[1][0])
    assert golden[-1] != should and refused(p, lesson, v)[:n] == golden
    assert chip(p, lesson, random.Random(i), 5) == 0


@pytest.mark.parametrize("i", [161, 240])
def test_another_setting_hears_that_message_and_all_others(i):
    p = device(i)
    lesson = Lesson(p)
    v = check(p, lesson)
    better, _ = certain(p)
    n, should = v.path[-1][2] + 1, int(v.why.split(" is ")[1][0])
    was, now = (refused(p, x, v, should ^ x.flip)[:n] for x in (lesson, better))
    assert was[:-1] == now[:-1] and was[-1] != now[-1] == should


def test_a_slow_listener_that_was_not_back_in_time():
    """Found by accident in idea 60, where some messages were missed. With the device 3 % too fast the next mark ended before the program waited for it"""
    p = device(244, "ppm", (300, 1000))
    old, new = Lesson(p), Lesson(p)                             # (the recipe used to be a tick of a fifth, now it is one of 5.5)
    old.tick *= 5.5 / 5
    old.words = old.pack()
    assert check(p, old).word == "refuted" and check(p, new).word == "proved"
    p.off, p.jitter = 0.03, 0.05 * p.pulse
    assert chip(p, old, random.Random(244), 6) and not chip(p, new, random.Random(244), 20)


@pytest.mark.parametrize("i", range(12))
def test_two_data_wires_fast(i):
    """Below about 55 ns the second data wire was looked at too late. Now both are taken early, except where the first bits are out before the first
    edge: those must be refused"""
    p = Protocol("two wires", 16 * i + 6, (40, 46))
    lesson = Lesson(p)
    assert check(p, lesson).word == ("refuted" if p.first else "proved")
    edge = f"wait {'rise' if p.take else 'fall'} l1"
    assert (edge in lesson.lines) == bool(p.first)
    lesson.lines = [edge if x.startswith("wait") else x for x in lesson.lines]
    assert check(p, lesson).word == "refuted"                      # as it was before
