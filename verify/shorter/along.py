"""PYTHONPATH=. python -m pytest -p shorter.along full: every byte-engine program that a bench assembles gets the shorter ways that shorter.py finds, and a `nop` for every instruction that
this saves. So it is as long and as slow as before: whatever a bench measures has to be the same on every clock. MEMORY=file keeps what has been found; the list comes at the end."""

import atexit
import os

import lib.board  # noqa: F401  (sets the paths)
from braavos import byteasm
from needless.flow import of_text
from shorter.shorter import Search, shorten, show

old, seen = byteasm.assemble, {}
search = Search(os.environ.get("MEMORY"))


def assemble(text, origin=0, consts=None):
    words, labels = old(text, origin, consts)
    key = tuple(words), origin, tuple(sorted(labels.items()))
    if key not in seen:
        try:
            seen[key] = shorten(words, origin, lambda w: of_text(text, w, origin), search, promise=True)          # the benches themselves show whether it is kept
        except KeyError:                                # a text that is only a piece of a program
            seen[key] = [], words
    return list(seen[key][1]), labels


def report():
    print(f"\nshorter: {len(seen)} programs, {sum(sum(len(a) - len(b) for _, a, b in done) for done, _ in seen.values())} instructions less")
    for (words, *_), (done, _) in seen.items():
        for a, way, new in done:
            print(f"   {len(words)} words, {a:3}: {'; '.join(map(show, way))}  ->  {'; '.join(map(show, new)) or 'nothing'}")


byteasm.assemble = assemble
atexit.register(report)
