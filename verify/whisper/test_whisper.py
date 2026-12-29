import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import whisper  # noqa: E402  (first: it sets the paths)
import lock  # noqa: E402
import signed  # noqa: E402


def refusals(by, change=()):
    t = whisper.times(by, 1, 4, change)
    return t, {c for w in whisper.WAYS for c in t[w]}


def test_the_simple_lock_tells_nothing():
    """68 refuses every wrong signature at the same clock"""
    _, clocks = refusals(signed)
    assert len(clocks) == 1


def test_the_first_lock_told_which_half_was_right():
    """69 as it was at first: a signature with the right second half was refused later (the control; HALVES puts that version back)"""
    t, clocks = refusals(lock, whisper.HALVES)
    assert len(clocks) > 1 and max(t["second half right"]) > max(t["wrong"])


def test_the_repaired_lock_tells_nothing():
    """69 now: both halves are compared in one step, so the clock is the same for every wrong signature"""
    _, clocks = refusals(lock)
    assert len(clocks) == 1
