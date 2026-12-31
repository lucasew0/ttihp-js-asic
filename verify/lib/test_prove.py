"""python -m pytest lib: a proof that fails says whether it found a real difference or could not decide."""

import z3
import pytest

from lib import prove
from lib.prove import Counterexample, Undecided, check_paths, refuted, run_jobs, valid
from lib.sym import Sym

x = z3.BitVec("x", 8)


def right(): valid(x ^ x == 0)
def wrong(): valid(x != 7)
def never(): valid(x == x, [x == 1, x == 2])
def cut(): check_paths(lambda: [("half", Sym(x) & 15, x)])


def hole():
    """A path that the explorer leaves out, with a model that is right on the others."""
    class Lazy(prove.Explorer):
        def run(self, fn):
            yield [x != 9], fn()
    keep, prove.Explorer = prove.Explorer, Lazy
    try:
        check_paths(lambda: [("same", Sym(x), x)])
    finally:
        prove.Explorer = keep


def gives_up():
    a, b, c = z3.BitVecs("a b c", 64)
    s = z3.SolverFor("QF_BV")
    s.set("timeout", 50)
    s.add(a * b == 0xFFFFFFFFFFFFFFC5 * c + 1, a > 1, b > 1, c > 1, z3.URem(a * a + b, c) == 12345)
    s.add(z3.UDiv(a * c, b) == z3.URem(b * b, a) + 7)
    refuted(s)


@pytest.mark.parametrize("claim, word", [(right, "proved"), (wrong, "FAILED"), (cut, "FAILED"), (never, "UNDECIDED"),
                                         (hole, "UNDECIDED"), (gives_up, "UNDECIDED")])
def test_words(claim, word, capsys):
    assert run_jobs([("claim", claim, ())], 1) == (word == "proved")
    assert capsys.readouterr().out.startswith(word + "  claim")
