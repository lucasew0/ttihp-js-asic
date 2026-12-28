"""The timing checker against the chip, its control, and the programs that must keep their protocol's times."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import against_chip  # noqa: E402
import rules  # noqa: E402


@pytest.mark.parametrize("first", range(0, 100, 20))
def test_the_chip_never_does_what_was_ruled_out(first):
    rows = [against_chip.one((s, 0)) for s in range(first, first + 20)]
    assert sum(r[1] == "ok" for r in rows) > 10
    assert not [r for r in rows if r[1] == "bad"]


def test_a_wrong_divider_is_noticed():
    assert sum(against_chip.one((s, 1))[1] == "bad" for s in range(20)) > 3


@pytest.mark.parametrize("name", rules.RULES)
def test_rules_are_kept_unless_the_host_is_late(name):
    for what, verdict, *_ in rules.verdicts(name, rules.program(name)):
        # the sensor cannot know that a host asks for 0.8 ms at least, so its rest may look too short
        assert verdict in ("kept", "host") or (name, verdict) == ("am230x sensor", "other"), what
