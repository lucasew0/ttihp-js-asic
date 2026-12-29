"""Does a phone understand the chip? The judge is ggwave itself, see ggdec.cpp; without it only the tests that need no judge run."""

import os
import random

import pytest
import sing
from device import talker, text, whole
from ears import GGDEC, microphone, noisy, phone, speaker
from room import np, pair
from sing import SPEEDS, Singer, edges, image, levels, redundancy

judged = pytest.mark.skipif(not os.path.exists(GGDEC), reason="needs ggwave, see ggdec.cpp")


def words(k):
    r = random.Random(f"test/{k}")
    return "".join(r.choice("0123456789ABCDEF") for _ in range(4 * r.randint(1, 8))).encode()


@judged
@pytest.mark.parametrize("speed", SPEEDS)
def test_ggwave_reads_the_calculated_sound_as_well_as_a_perfect_one(speed):
    good = [0, 0]
    for k in range(12):
        t, chip, ideal = pair(k + 5000, speed)
        for j, x in enumerate((speaker(chip), ideal)):
            good[j] += phone(noisy(x, 0, np.random.default_rng(k))) == [t]
    assert min(good) >= 10


@judged
@pytest.mark.parametrize("mistake", ["a tone too high", "no redundancy", "one bit of redundancy"])
def test_ggwave_does_not_read_a_sound_with_a_mistake(mistake, monkeypatch):
    tones, right = sing.tones, redundancy
    if mistake == "a tone too high":
        monkeypatch.setattr(sing, "tones", lambda d, s: [([b + 1 for b in x], n) for x, n in tones(d, s)])
    else:
        monkeypatch.setattr(sing, "redundancy", lambda d, n: [0] * n if mistake == "no redundancy" else [right(d, n)[0] ^ (len(d) > 1), *right(d, n)[1:]])
    good = 0
    for k in range(10):
        e = edges(levels(words(k)))
        good += phone(microphone(e, e[-1])) == [words(k)]
    assert good == (10 if mistake == "one bit of redundancy" else 0)        # (one wrong byte is what it repairs)


@pytest.mark.parametrize("i", range(14))
def test_the_chip_works_out_the_right_text_and_redundancy(i):
    p, right, what = text("t", i)
    assert right, (p.name, p.family, what)


@pytest.mark.parametrize("old, new, i", [("ldi  r2, 2\n        call mul\n        st   r3, [r0+N]", "ldi  r2, 3\n        call mul\n        st   r3, [r0+N]", 0),
                                         ("        in   r1, RX1\n" * 3, "", 1)])
def test_a_program_with_a_mistake_is_noticed(old, new, i):
    assert not all(text("t", k, [(old, new)])[1] for k in range(i, i + 28, 7))


@pytest.mark.parametrize("i", [0, 3])
def test_the_pin_does_what_was_calculated(i):
    """Clock by clock, the first 90 ms; `whole` compares everything"""
    p, lesson, r = talker("t", i)
    s = Singer(lesson, "fastest")
    plan, t = s.device([p.message(r)], r)
    s.run(t + 5400000, plan)
    m = s.read(s.names["MSG"], 50)
    want = edges(levels(bytes(m[3:3 + m[0]])))
    assert len(s.sound) > 5000 and all(a - b == s.sound[0] - want[0] for a, b in zip(s.sound, want))


@judged
def test_from_the_device_to_the_phone():
    p, right, what = whole("t", 1)
    assert right and what.endswith("as calculated"), what


def test_the_program_fits_whatever_the_device_speaks():
    assert max(len(image(talker("fit", i)[1], speed)[0]) for i in range(70) for speed in SPEEDS) <= 512


@pytest.mark.parametrize("i", range(0, 14, 2))
def test_a_burst_of_sixteen_words_is_not_lost(i):
    """While it works out a song it has to go on emptying the queue, which holds four words. Until idea 65 it lost some of every such burst"""
    p, lesson, r = talker("burst", i, (40, 1000))
    messages = [p.message(r) for _ in range(16 // p.count)]
    s = Singer(lesson, "fastest")
    plan, t = s.device(messages, r)
    s.run(t + 400000, plan)
    ring = s.read(s.names["RING"], 16)
    assert [lesson.got(ring[k:k + p.count]) for k in range(0, len(messages) * p.count, p.count)] == messages
