"""python -m pytest forum: what strangers recorded on the wires of ten odd devices, played to the chip and by it."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recordings  # noqa: E402
import play  # noqa: E402


def test_the_checksums_fit():
    for name, messages in recordings.MESSAGES.items():
        assert all(map(recordings.GOOD[name], messages)), name
    assert recordings.find(recordings.BIKE) == [(0xA1, 0x07, True)]


@pytest.mark.parametrize("name", play.HAVE)
def test_recordings(name):
    bad = play.one((name, 1, False))[3]
    assert not bad, bad[:3]


@pytest.mark.parametrize("name", ("washer", "bike", "midea", "printer", "steps"))
def test_damage_is_noticed(name):
    _, _, items, bad, *_ = play.one((name, 1, True))
    assert len(bad) == items
