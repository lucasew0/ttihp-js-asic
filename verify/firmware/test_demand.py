"""The demanding tests of demand.py on the programs as they are, and a few planted mistakes that they have to notice."""

import pytest

import breakit
import demand


@pytest.mark.parametrize("name", demand.TESTS)
def test_program(name):
    demand.TESTS[name]()


@pytest.mark.parametrize("name", demand.TESTS)
def test_notices(name):
    """Ten mistakes in the bit-engine programs, drawn at random: the demanding test alone notices at least four."""
    import random
    jobs = [j for j in breakit.jobs(name) if j[1][0] == "bit"]
    seen = 0
    for _, breakit.wanted[0], _ in random.Random(3).sample(jobs, 10):
        try:
            demand.TESTS[name]()
        except Exception:
            seen += 1
    breakit.wanted[0] = None
    assert seen >= 4
