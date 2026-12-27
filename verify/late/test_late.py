"""LATE is raised for every frame that a pausing host stretches, and for no other."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import race  # noqa: E402


@pytest.mark.parametrize("first", [1, 21, 41])
def test_late_is_the_truth(first):
    seen = [s for seed in range(first, first + 20) for s in race.one(seed)[2]]
    assert all(stretched == flag for stretched, flag, _ in seen)
    assert {stretched for stretched, *_ in seen} == {True, False}
