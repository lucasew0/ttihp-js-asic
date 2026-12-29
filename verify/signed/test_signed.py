import random

import pytest
from maker import Signed, devices, forge  # isort: skip  (first: it sets the paths)
from lesson import Lesson, seal
from made_up import Protocol
from plug import visit
from signed import CHIP_KEY, HEAD, image, round_keys, sign, signature, speck
from unbroken import walk

STRANGER = [1, 2, 3, 4]


def test_the_cipher():
    """The example in the paper on SPECK"""
    assert speck(round_keys(CHIP_KEY), 0x6574, 0x694C) == (0xA868, 0x42F2)


@pytest.mark.parametrize("i", range(0, 16))
def test_only_the_known_maker(i):
    assert devices("t", i, (100, 4000)) == {"protocols": 1, "signed": 1, "without signatures": 1, "a stranger's": 0, "a stranger moved a wire": 0}


def test_forged_lessons():
    got = sum((forge("t", i) for i in range(6)), start=forge("t", 6))
    assert not any("taken" in k or "wrong" in k for k in got) and sum(v for k, v in got.items() if "refused" in k) > 20


def test_after_a_wrong_signature_it_is_deaf_for_a_while():
    """Even to the right one; and then it is not"""
    b, p, r = Signed(), Protocol("deaf", 0, (300, 400)), random.Random(1)
    words, wrong = Lesson(p).words, sign(STRANGER, Lesson(p).words)
    b.raw(wrong, p.rest)
    b.teach(words, p.rest)
    assert b.learned() == 0
    assert b.patient() > 0.09 * 60e6
    assert visit(b, p, r, 2) == [None, None]


def test_a_program_that_does_not_look_is_noticed():
    b = Signed(STRANGER, change=(("        beq  known\n", "        b    known\n"),))
    assert visit(b, Protocol("t", 1, (300, 400)), random.Random(1), 1) == [None]


def test_the_length_is_part_of_the_signature():
    """A lesson that begins like another one has a signature of its own"""
    a = [0xB702] + list(range(HEAD + 1))
    b = [0xB704] + list(range(HEAD + 3))
    assert signature(CHIP_KEY, a) != signature(CHIP_KEY, b[:len(a)]) and seal(a) != seal(b)


def test_nothing_on_the_wire_can_break_it():
    w = walk()
    w.all()
    assert w.instructions == set(range(image(CHIP_KEY)[2])) - set(w.rules.data)
