"""A device is pulled out in the middle of a message. Is it understood again when it comes back?"""

import broken
import pytest
from broken import BEFORE, HASTY, Bench, cut, whole
from lesson import Lesson
from made_up import Protocol
from party import talker

KINDS = "nfc", "shout", "sing"


@pytest.mark.parametrize("kind", KINDS)
def test_after_the_accident_every_message_is_right_again(kind):
    for i in range(7):                                          # (every family once)
        p, right = cut(kind, "back", i)
        assert all(right), (p.name, p.family, right)


def test_also_while_the_chip_sings():
    """The device is back after 3 ms, in the middle of the song. The control asks only between two songs"""
    assert all(all(cut("sing", "song", i, song=0.1)[1]) for i in range(3, 7))
    seldom = dict(sing=[("spare:  jal  r6, ear ", "spare:  jal  r6, poll ")])
    assert sum(not all(cut("sing", "song", i, seldom, song=0.1)[1]) for i in range(3, 7)) >= 2


@pytest.mark.parametrize("kind", KINDS)
def test_without_the_repair_some_are_never_understood_again(kind):
    assert sum(not any(cut(kind, "back", i, BEFORE)[1]) for i in range(7)) >= 2


@pytest.mark.parametrize("kind", KINDS)
def test_a_device_that_nobody_pulls_out_is_not_disturbed(kind):
    assert not sum(whole(kind, "calm", i) for i in range(5))


@pytest.mark.parametrize("kind", ["nfc", "shout"])
def test_the_wrong_order_of_the_two_questions_spoils_good_messages(kind):
    assert any(whole(kind, "calm", i, HASTY) for i in range(10))


def slow(seed, n):
    """Devices whose listener counts the bits of a whole message, and waits for the end of the last mark by the clock"""
    i = -1
    while n:
        i += 1
        p, lesson = talker(seed, i, (40, 4000))
        if p.family == "ppm" and not lesson.listen and lesson.lines[-2].startswith("nop"):
            n -= 1
            yield i


def just_before_the_end(i, kind="nfc"):
    """Everything but the last pulse"""
    t = Bench(kind, "last", i)
    assert t.message()
    w = t.p.wave(t.p.message(t.r), t.r)
    t.play(w[:-2])
    t.idle(180000)
    return [t.message() for _ in range(3)]


def test_pulled_out_just_before_the_last_pulse(monkeypatch):
    """Nothing is unfinished then, but the listener used to wait for the end of that pulse, and shifted every message from then on"""
    todo = list(slow("last", 3))
    assert all(all(just_before_the_end(i)) for i in todo)
    devices, recipe = {i: talker("last", i, (40, 4000))[0] for i in todo}, Lesson.rx_ppm

    def old(self):
        lines, tick = recipe(self)
        if not self.listen:
            k = next(k for k, x in enumerate(lines) if x.startswith("jmp x--")) + 1
            lines = lines[:k] + [lines[2].removeprefix("b: ").removesuffix(" resync"), ".wrap"]
        return lines, tick
    monkeypatch.setattr(Lesson, "rx_ppm", old)
    monkeypatch.setattr(broken, "talker", lambda seed, i, span: (devices[i], Lesson(devices[i])))
    assert not any(any(just_before_the_end(i)) for i in todo)


def test_nearly_every_slow_one_can_wait_by_the_clock():
    ways = [Lesson(p).lines[-2] for p in (Protocol("ways", i, (300, 4000)) for i in range(4, 6000, 16)) if p.family == "ppm" and p.dir == "rx"]
    by_edge = sum(x.startswith("wait") for x in ways)
    assert len(ways) > 100 and by_edge < 0.1 * len(ways)
