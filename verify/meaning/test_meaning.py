"""Idea 124: is every field's Meaning in docs/registers.md true on the chip? (extends 122)

Batches so far: the bit-engine run/restart/PC/wrap fields, the four LANECFG bit meanings, and the
divider. The remaining fields are in check.TODO and check.unaccounted() for later fires; this reports
how many are left but does not yet require zero."""

import pytest

import check


@pytest.mark.parametrize("name", sorted(check.CHECKS))
def test_the_field_behaves_as_its_meaning_says(name):
    assert check.CHECKS[name]() is True


@pytest.mark.parametrize("bit", sorted(check.LANECFG_BITS))
def test_each_lanecfg_bit_means_what_it_says(bit):
    assert check.LANECFG_BITS[bit]() is True


def test_a_false_meaning_would_be_caught():
    assert check.control_a_false_meaning_is_caught() is True


def test_progress_is_recorded():
    left = check.unaccounted()
    print("meaning checks done: %d (+%d LANECFG bits); still to write: %d"
          % (len(check.CHECKS), len(check.LANECFG_BITS), len(left)))
    assert len(check.CHECKS) >= 7
