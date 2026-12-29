"""One chip teaches another: a chip that learned a device (idea 58) hands the driver to a blank chip over one wire, no computer. See pass.py, relay.py."""

import random

import pytest

import pass_fw as P
import reference as REF
import relay
from made_up import Protocol
from lesson import Lesson
from plug import Socket, talk


def test_the_firmware_fits():
    assert P.image()[2] <= 512


def test_the_emitter_rule_is_idea_58s_lesson():
    r = random.Random(1)
    for n in (1, 2, 17, 33):
        assert REF.same_as_pulses([r.getrandbits(16) for _ in range(n)])


@pytest.mark.parametrize("seed", (3, 6, 9, 14))
def test_the_chip_emits_exactly_the_lesson(seed):
    p, les, wave = relay.teacher_wave(seed)
    assert relay.matches_lesson(les, wave)


@pytest.mark.parametrize("seed", (3, 7, 9, 12))
def test_a_blank_chip_learns_from_the_teacher_and_speaks(seed):
    p, les, wave = relay.teacher_wave(seed)
    b = relay.blank_learns(p, wave)
    assert b.learned() >= 1
    assert [talk(b, p, les, random.Random(seed * 7 + i)) for i in range(3)] == [None] * 3


def test_a_row_of_five_chips():
    """Each chip learns from the one before it and teaches the next; the fifth speaks the device."""
    p, les, wave = relay.teacher_wave(50)
    for _ in range(3):
        wave = relay.next_in_row(p, wave)
        assert relay.matches_lesson(les, wave)
    b = relay.blank_learns(p, wave)
    assert [talk(b, p, les, random.Random(i)) for i in range(3)] == [None] * 3


def test_without_the_wire_a_blank_chip_stays_deaf():
    """The control: a chip that is handed nothing learns nothing and speaks nothing."""
    p = Protocol("hand", 3, (100, 1000))
    les = Lesson(p)
    b = Socket()
    b.allowed = 0xE
    assert b.learned() == 0
    assert talk(b, p, les, random.Random(99)) is not None
