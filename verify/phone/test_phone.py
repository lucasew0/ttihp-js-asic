"""Does the chip understand the phone? The phone is ggwave itself, see ggtell.cpp; without it only the tests that need no phone run."""

import os
import random

import pytest
from answer import SPEEDS, Chip, image
from air import GGTELL, comparator, ggwave, message, np, phone, room, some_text, windows
from typed import listener, say, whole

sings = pytest.mark.skipif(not os.path.exists(GGTELL), reason="needs ggwave, see ggtell.cpp")


@sings
@pytest.mark.parametrize("speed, noise", [("normal", 15), ("fast", 12), ("fastest", 9)])
def test_in_noise_much_louder_than_the_phone(speed, noise):
    good = [0, 0]
    for k in range(10):
        text = some_text(random.Random(f"t{k}"))
        x = room(phone(text, speed), np.random.default_rng(k), noise)
        good[0] += message(windows(comparator(x), speed), len(text)) == [text]
        good[1] += text in ggwave(x, len(text))
    assert good[0] >= 9 and good[1] >= 9


def test_random_sounds_are_no_message():
    r = np.random.default_rng(1)
    for x in (r.normal(size=2_000_000), np.sin(np.cumsum(np.repeat(r.uniform(0.147, 0.24, 500), 4000)))):
        assert not any(message(windows((x > 0).astype(int), "fastest"), n) for n in (4, 8, 16))


def test_the_chip_finds_the_same_tones_as_the_numbers():
    p, lesson, _, _ = listener("t", 0)
    c, r = Chip(lesson, "fastest"), np.random.default_rng(2)
    level = np.concatenate([(np.sin(2 * np.pi * (24 + k) * 46.875 * np.arange(1024) / 48000 + r.uniform(0, 6)) + r.normal(0, 3, 1024) > 0) for k in r.integers(0, 16, 24)])
    c.listen(np.concatenate([level.astype(int), np.zeros(200, int)]))
    last = c.names["TONES"] + 6 * (c.names["BYTES_END"] - c.names["BYTES"]) - 2
    want = windows(np.concatenate([[0], level.astype(int), [0] * 200]), "fastest").tolist()        # (the engine's first look is before the sound)
    assert len(want) == 24 and c.read(last - 24, 24) == want


@pytest.mark.parametrize("i", range(14))
def test_the_chip_says_it_as_the_device_wants(i):
    assert say("t", i)[1]


@pytest.mark.parametrize("i", range(4))
def test_one_wrong_byte_is_repaired_and_two_are_refused(i):
    r = random.Random(i)
    a, b = r.sample(range(8), 2)
    assert say("t", 0, spoil=[(a, r.randrange(1, 256))])[1]
    assert "0 edges" in say("t", 0, spoil=[(a, r.randrange(1, 256)), (b, r.randrange(1, 256))])[2]


def test_a_program_with_a_mistake_is_noticed():
    assert not all(say("t", i, [("addi r1, r1, 9", "addi r1, r1, 8")])[1] for i in range(4))
    assert not say("t", 0, [("ldi  r2, 2\n        call mul", "ldi  r2, 3\n        call mul")], [(1, 5)])[1]


@sings
def test_from_the_phone_to_the_device():
    p, right, what = whole("t", 6)
    assert right and what.endswith("the same"), what


def test_the_program_fits_whatever_the_device_speaks():
    assert max(len(image(listener("fit", i)[1], speed)[0]) for i in range(70) for speed in SPEEDS) <= 512
