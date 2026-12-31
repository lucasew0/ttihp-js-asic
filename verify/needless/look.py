"""Asks of every program that a bench assembles: does each instruction do something?

  PYTHONPATH=. python -m pytest -p needless.look crowd teach ...       the list is at the end; NEEDLESS=file writes it there too

An instruction that nobody needs costs 5 clocks. More often it is a sign: whoever wrote it wanted it to do something. So does a mistake in one place often leave a trace in another: when the
jump to a check is forgotten, everything that the check works out is suddenly of no use. `has it already` is only listed as a number, it is mostly the second half of an `li` with a
small number or a variable set to 0 once more at the start."""

import atexit
import os

import lib.board  # noqa: F401  (sets the paths)
from braavos import byteasm
from needless.flow import of_text

old, seen = byteasm.assemble, {}


def finds(text, words, origin=0):
    """[(line of the text, what)], and how many registers are set to what they are already"""
    from needless.flow import places
    line_of, lines = places(text, origin)[1], text.splitlines()
    f = of_text(text, words, origin).finds()
    return [(lines[line_of[a]].strip(), what) for a, what in f if what != "has it already"], sum(what == "has it already" for _, what in f)


def assemble(text, origin=0, consts=None):
    words, labels = old(text, origin, consts)
    if len(words) > 1 and tuple(words) not in seen:
        try:
            seen[tuple(words)] = os.environ.get("PYTEST_CURRENT_TEST", "at the import").split(" ")[0], finds(text, words, origin)
        except KeyError as e:                       # a text that is only half a program
            seen[tuple(words)] = "?", ([(repr(e), "not understood")], 0)
    return words, labels


def report():
    out = [f"needless: {len(seen)} programs, {sum(bool(f[0]) for _, f in seen.values())} with something that has no use"]
    for words, (test, (found, again)) in seen.items():
        if found:
            out.append(f"  {len(words)} words, first in {test} (and {again} registers set to what they are already)")
            out += [f"      {what:24} {line}" for line, what in found]
    print("\n".join(["", *out]))
    if "NEEDLESS" in os.environ:
        open(os.environ["NEEDLESS"], "w").write("\n".join(out) + "\n")


byteasm.assemble = assemble
atexit.register(report)
