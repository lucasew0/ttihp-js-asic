"""Is every sentence of our manual true?"""

import glob
import os
import re
import subprocess

import part1  # noqa: F401
import part2  # noqa: F401
import part3  # noqa: F401
import part4  # noqa: F401
import pytest
import quotes

TOP = os.path.join(quotes.DOCS, "..")


@pytest.mark.parametrize("f, said", quotes.tests(), ids=lambda x: getattr(x, "__name__", ""))
def test_statement(f, said):
    if "MANUAL" in os.environ:                                      # another version: the sentences that it shares with ours
        try:
            [quotes.find(quotes.read(d), q) for d, q in said]
        except AssertionError as e:
            pytest.skip(str(e))
    quotes.run(f, said)


@pytest.mark.skipif("MANUAL" in os.environ, reason="another version of the manual")
@pytest.mark.parametrize("doc", ("architecture", "info"))
def test_no_sentence_without_a_test(doc):
    assert quotes.left_over(doc) == []


@pytest.mark.skipif("MANUAL" in os.environ, reason="another version of the manual")
@pytest.mark.parametrize("patch", sorted(glob.glob(os.path.join(quotes.HERE, "../*/*.patch"))), ids=os.path.basename)
def test_the_chip_changes_still_fit(patch):
    """Each of them changes the manual, too. Whoever corrects it has to bring them along, or their own tests can't even begin"""
    for f in re.findall(r"^diff --git a/(\S+)", open(patch).read(), re.M):          # only what they need: a copy of the chip and its documents
        assert f.startswith(("docs/", "src/", "sw/", "test/")), f
    subprocess.run(["git", "apply", "--check", os.path.abspath(patch)], cwd=os.path.abspath(TOP), check=True)


@pytest.mark.parametrize("doc", ("architecture", "info"))
def test_pointers(doc):
    """Files that the text names are there"""
    names = re.findall(r"`((?:docs|test|verify|sw|src)/[\w./-]*)`", quotes.read(doc))
    assert names and all(os.path.exists(os.path.join(TOP, n)) for n in names), names
