"""FORGET=n python -m pytest -p powerup.forget DIRECTORY: the tests run with programs from which the n-th `st` (counted from 0) is missing. A program with fewer stays as it is"""

import os

from lib import board  # noqa: F401  (sets the paths)
from braavos import byteasm
from needless.flow import places

old, n = byteasm.assemble, int(os.environ["FORGET"])
NOTHING = old("mov r0, r0")[0][0]


def assemble(text, origin=0, consts=None):
    words, labels = old(text, origin, consts)
    line_of, lines = places(text, origin)[1], [x.split(";")[0].split(":")[-1].split() for x in text.splitlines()]
    stores = [a for a, k in sorted(line_of.items()) if lines[k][:1] == ["st"]]
    if n < len(stores):
        words = list(words)
        words[stores[n] - origin] = NOTHING
    return words, labels


byteasm.assemble = assemble
